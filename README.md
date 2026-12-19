# Kubernetes-Secured-Data-Platform-Capstone

> **New here? Start with the [step-by-step guide](docs/STEP-BY-STEP.md)** and the **[hands-on walkthrough](docs/WALKTHROUGH.md).** The guide walks through prerequisites, setup, building each component, deploying, verifying, troubleshooting and adapting the project to your own.

The Kubernetes layer of a secured data platform: namespaces with Pod Security Admission, least-privilege RBAC, default-deny network policies, admission policies (Kyverno) that reject unsigned or root containers, and an OpenTelemetry-based logs/metrics path into Loki and Prometheus. The workload is the ingestion service from [`Data-Ingestion-Lakehouse-Architecture`](https://github.com/Maarioon/Data-Ingestion-Lakehouse-Architecture), run as a `CronJob` plus a small API `Deployment`.

![Architecture](docs/architecture.svg)

This repo is the **platform manifests and guard-rails**. The infrastructure beneath it (VPC, cluster) is Terraform in [`Foundations-Infrastructure-as-Code`](https://github.com/Maarioon/Foundations-Infrastructure-as-Code) and the CI gates are in [`DevSecOps-Shift-Left-Security`](https://github.com/Maarioon/DevSecOps-Shift-Left-Security); together they form the end-to-end flow:

```
Terraform -> security gates (IaC + code + image) -> signed image -> Argo CD / kubectl -> this cluster config
                                                                          |
                                         Airflow + dbt jobs (lakehouse repo) <- observability (OTel -> Loki + Prometheus -> Grafana)
```

> The image names `ghcr.io/maarioon/lakehouse-ingest` and `lakehouse-api` are placeholders: publish your own images (the lakehouse repo has a `Dockerfile`) and adjust the references before applying. The Kyverno signature policy will reject anything not signed by your workflow.

## What is enforced

| Control | Where | Effect |
|---|---|---|
| Pod Security Admission `restricted` | `base/namespace.yaml` | Pods that run as root, add capabilities or mount host paths are rejected |
| Default-deny NetworkPolicy | `base/networkpolicies.yaml` | Nothing talks to anything until explicitly allowed; DNS and OTLP allowed out |
| Namespaced RBAC | `base/rbac.yaml` | CI deployer can manage Deployments/CronJobs only in `data-platform`; app ServiceAccount has no API permissions at all |
| Kyverno: no `latest`, require limits | `policies/` | Mutable tags and unbounded containers rejected |
| Kyverno: signed images only | `policies/verify-images.yaml` | Image must carry a Cosign keyless signature from this org's workflow |
| Secrets | `base/secret.example.yaml` | Template only; real values come from Vault / External Secrets, never git |
| Static policy check | `tools/check_manifests.py` | Same rules checked in CI before anything reaches a cluster |

## Try it on a local cluster

```bash
kind create cluster --config kind/cluster.yaml
kubectl apply -f https://github.com/kyverno/kyverno/releases/download/v1.12.5/install.yaml
kubectl apply -k policies/
kubectl apply -k overlays/dev
kubectl -n data-platform get pods,networkpolicy,cronjob
```

Prove the guard-rails by trying to break them:

```bash
kubectl -n data-platform run bad --image=nginx:latest             # rejected: latest tag, no limits, runs as root
kubectl -n data-platform auth can-i create secrets --as=system:serviceaccount:data-platform:ingest   # no
```

## Observability

`observability/otel-collector.yaml` receives OTLP from workloads, adds Kubernetes metadata, exports logs to Loki and metrics to Prometheus remote-write. Grafana reads both. Traces are accepted and forwarded to the debug exporter by default; point `otlp/tempo` at a Tempo instance when you add one.

## CI

`tools/check_manifests.py` renders every manifest and fails on policy violations (root containers, `latest` tags, missing limits, missing default-deny); `kubeconform` validates schemas; `kustomize build` must succeed for every overlay.

```bash
python tools/check_manifests.py base overlays      # needs PyYAML
python -m pytest
```

## Layout

```
base/                 namespace, RBAC, network policies, workloads, config
overlays/dev|prod/    image tags, replicas, schedule
policies/             Kyverno cluster policies
observability/        OTel collector
kind/                 local cluster config
tools/                static manifest checker
tests/                tests for the checker
```

## License

MIT
