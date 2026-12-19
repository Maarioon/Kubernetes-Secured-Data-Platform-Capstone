# Hands-on walkthrough: a secured Kubernetes platform, layer by layer

You will build the Kubernetes side of a data platform so that a **bad deployment is rejected by the cluster itself**. Rather than trusting everyone to write safe YAML, you add guard-rails at five levels: namespace (Pod Security), pod spec (security context), network (default-deny), access (RBAC) and admission (Kyverno policies, including signed-image checks). Then you try to break each layer and watch it hold.

Time: about 2 hours. You need Docker Desktop, `kubectl`, `kind` (local Kubernetes in Docker), Python 3.11+ with PyYAML, and about 6 GB of free RAM. Everything is local.

> What has been verified: the static manifest checker and its tests pass. The Kubernetes commands below have not been recorded against a live cluster by the author, so treat the first `kind` run as part of the exercise. The image names in the manifests (`ghcr.io/maarioon/lakehouse-*`) are placeholders: publish your own images (or use any small pinned image to practise) before relying on them.

---

## Step 0. The mental model

A request to run a pod passes through gates, in this order:

```
kubectl apply --> authentication/RBAC (may you?) --> admission: Pod Security + Kyverno (is it allowed?) --> scheduled --> NetworkPolicy (who may it talk to?)
```

Each layer assumes the one before it can fail. That is *defence in depth*.

---

## Step 1. Run the static checker first (no cluster needed)

```powershell
git clone https://github.com/Maarioon/Kubernetes-Secured-Data-Platform-Capstone.git
cd Kubernetes-Secured-Data-Platform-Capstone
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python tools/check_manifests.py base overlays
pytest -q
```

Expected: `manifest check: ok` and the tests pass. `tools/check_manifests.py` loads every YAML document and checks, for every pod template: containers do not run as root, no `:latest` or untagged image, CPU and memory limits are present, and the namespace has a default-deny network policy. It is the same policy the cluster enforces, applied **earlier and cheaper** in CI, so developers get feedback in seconds instead of at deploy time.

**Break it on purpose.** In `base/api-deployment.yaml` change the image to `nginx:latest`, rerun the checker, and read the message; then remove the `limits:` block and rerun. Undo with `git checkout base/api-deployment.yaml`.

---

## Step 2. Read the workload the way a security reviewer does

`base/api-deployment.yaml` demonstrates every container-level control:

| Setting | What it prevents |
|---|---|
| `runAsNonRoot: true`, `runAsUser: 10001` | Container root becoming host-level risk |
| `allowPrivilegeEscalation: false` | `setuid` binaries gaining more rights |
| `readOnlyRootFilesystem: true` | Malware or an attacker writing to the image filesystem |
| `capabilities: drop: [ALL]` | Raw network, mount and similar Linux capabilities |
| `seccompProfile: RuntimeDefault` | Dangerous system calls filtered |
| `resources.requests/limits` | One pod starving the node; also required by policy |
| readiness and liveness probes on `/healthz` | Traffic only to ready pods; stuck pods restarted |
| `serviceAccountName: api` with `automountServiceAccountToken: false` (in `rbac.yaml`) | The pod does not even receive an API token |
| `PodDisruptionBudget minAvailable: 1` | Node drains cannot take both replicas down |

---

## Step 3. Namespace: Pod Security Admission

`base/namespace.yaml` creates `data-platform` with labels `pod-security.kubernetes.io/enforce: restricted` (plus `audit` and `warn`). **Restricted** is the strictest built-in profile: root, host paths, privileged mode and most capabilities are rejected by the API server itself, with no extra software. The three modes are worth knowing: `enforce` rejects, `audit` records in the audit log, `warn` prints a warning to the user.

---

## Step 4. Network: deny everything, then allow only what is needed

`base/networkpolicies.yaml` has four policies:

1. `default-deny-all`: empty `podSelector` selects every pod, no allow rules, both Ingress and Egress. Now nothing can talk to anything.
2. `allow-dns-and-otlp-egress`: all pods may reach DNS in `kube-system` (UDP and TCP 53) and the OpenTelemetry collector in the `observability` namespace (TCP 4317). Without the DNS rule even names would not resolve.
3. `ingest-egress-https`: only pods labelled `app.kubernetes.io/name: ingest` may go out, and only to port 443 on public addresses (the private ranges and link-local `169.254.0.0/16`, the cloud metadata address, are excluded).
4. `api-ingress-from-ingress-controller`: only the `ingress-nginx` namespace may reach the API pods, on port 8080.

Note: NetworkPolicy needs a network plugin that enforces it. Depending on your kind version, the default network plugin may not enforce policies; if your denial test in Step 8 unexpectedly succeeds, create the cluster without the default CNI and install Calico or Cilium.

---

## Step 5. Access: RBAC with the least that works

`base/rbac.yaml`: the `ingest` and `api` ServiceAccounts have no tokens mounted and no Roles, so they can call **nothing** in the Kubernetes API. The `deployer` Role lets the `ci-deployers` group manage Deployments, CronJobs, Jobs, ConfigMaps, Services and Pods *in this namespace only*, and deliberately excludes Secrets and RBAC objects. A compromised CI pipeline therefore cannot read secrets or grant itself more power.

Test it (after Step 7) with impersonation:

```powershell
kubectl -n data-platform auth can-i create secrets --as=system:serviceaccount:data-platform:ingest
```

Expected answer: `no`.

---

## Step 6. Admission: Kyverno policies

`policies/disallow-latest-and-require-limits.yaml` is a Kyverno `ClusterPolicy` with `validationFailureAction: Enforce`:

- `no-latest-tag`: image must match `*:* ` but not `*:latest`, or be a digest (`*@sha256:*`). A tag like `1.0.0` is allowed; `latest` or no tag is rejected.
- `require-resource-limits`: every container needs memory and CPU limits.

`policies/verify-images.yaml` goes further: images must carry a **Cosign keyless signature** produced by your organisation's workflow, so an image someone built on a laptop and pushed is refused. This rule needs real, signed images and your own repository identity; read it before enabling it, and adjust the issuer and subject.

---

## Step 7. Start a local cluster and apply everything

```powershell
kind create cluster --config kind/cluster.yaml
kubectl apply -f https://github.com/kyverno/kyverno/releases/download/v1.12.5/install.yaml
kubectl -n kyverno rollout status deployment --timeout=180s     # wait until Kyverno is ready
kubectl apply -k policies/
kubectl apply -k overlays/dev
kubectl -n data-platform get pods,networkpolicy,cronjob
```

Overlays: `base/` is the same everywhere; `overlays/dev` and `overlays/prod` change only image tags or digests, replica counts and the schedule via Kustomize `images:` and `patches:`. `overlays/prod` pins the image by **digest** (`sha256:REPLACE_WITH_SIGNED_DIGEST`: replace it with the real digest from your signing job) and sets `replicas` to 3 through a JSON patch. Pods will not become ready until the image names resolve to images you can pull; for practice, point the overlay at any small public image with a `/healthz`-compatible server, or temporarily use `kubectl set image`.

---

## Step 8. Prove each guard-rail by attacking it

| Attack | Command | Which layer should stop it |
|---|---|---|
| Run a root container with `latest` and no limits | `kubectl -n data-platform run bad --image=nginx:latest` | Pod Security (root) and Kyverno (latest, limits). The error message names the rule |
| Create a secret as the ingest service account | `kubectl -n data-platform auth can-i create secrets --as=system:serviceaccount:data-platform:ingest` | RBAC: answer `no` |
| Reach the API from a random pod | Run a `curlimages/curl` pod in another namespace and curl the `api` service | NetworkPolicy (needs an enforcing plugin) |
| Deploy an unsigned image (with `verify-images` enabled) | Apply a pod with an image you did not sign | Kyverno image verification |

Every attack should fail with a clear message. If one *succeeds*, that is a finding: a control is missing or not enforced, and you have just done a security test.

---

## Step 9. Observability

`observability/otel-collector.yaml` runs an OpenTelemetry Collector that receives OTLP on port 4317 (the port the egress policy allows), adds Kubernetes metadata (namespace, pod name), exports logs to Loki and metrics to Prometheus remote-write. Install Loki, Prometheus and Grafana (for example with their Helm charts) into an `observability` namespace to see the data; the collector alone only forwards.

## Step 10. Clean up

```powershell
kind delete cluster
```

## Make it your own

1. Rename the namespace and labels (`data-platform`) with a search and replace, and run `tools/check_manifests.py` to see the checker still passes.
2. Replace the two workloads in `base/` with yours, keeping the security context block unchanged.
3. Add a NetworkPolicy for each new connection your app needs (database, queue): deny first, then allow only that.
4. Add a rule to `tools/check_manifests.py` for any new Kyverno policy so CI and the cluster stay in step, and add a test in `tests/`.
