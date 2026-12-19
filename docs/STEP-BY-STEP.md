# Kubernetes-Secured-Data-Platform-Capstone: step-by-step guide

> Follow this document from top to bottom and you will have the whole project running on your own machine, understand every moving part, and know exactly what to change to build your own version. Commands are given for **Windows PowerShell** and for **macOS / Linux (bash)** wherever they differ.

## Contents

1. [What you are building](#what-you-are-building)
2. [Prerequisites](#prerequisites)
3. [Get the code](#get-the-code)
4. [Project map: what every file is for](#project-map-what-every-file-is-for)
5. [Set up your local environment](#set-up-your-local-environment)
6. [Build and understand it, step by step](#build-and-understand-it-step-by-step)
7. [Verify it works](#verify-it-works)
8. [How the CI pipeline protects you](#how-the-ci-pipeline-protects-you)
9. [Make it your own](#make-it-your-own)
10. [Troubleshooting](#troubleshooting)
11. [Clean up](#clean-up)
12. [Further reading](#further-reading)

## What you are building

The Kubernetes layer of a secured data platform: namespaces with Pod Security Admission, least-privilege RBAC, default-deny network policies, admission policies (Kyverno) that reject unsigned or root containers, and an OpenTelemetry-based logs/metrics path into Loki and Prometheus. The workload is the ingestion service from [`Data-Ingestion-Lakehouse-Architecture`](https://github.com/Maarioon/Data-Ingestion-Lakehouse-Architecture), run as a `CronJob` plus a small API `Deployment`.

![Architecture](architecture.svg)

*Figure 1: the architecture you will assemble. The same diagram, with a written walkthrough of every box and arrow, is in [architecture.md](architecture.md).*

| | |
|---|---|
| Difficulty | Intermediate |
| Time to reproduce | 1 to 2 hours |
| What you need | Git, Python 3.11+, kubectl, kind (local Kubernetes) |
| Cloud cost | Nothing. Everything runs locally. |

**How much has been verified.** The unit tests pass (10 tests on the last run). Anything not listed here is a design described in the documentation rather than something measured.

## Prerequisites

Install each tool below, then run its check command. Every check should print a version number rather than an error.

| Tool | Windows (PowerShell) | macOS (Homebrew) | Check |
|---|---|---|---|
| Git | `winget install --id Git.Git -e` | `brew install git` | `git --version` |
| Python 3.12+ | `winget install --id Python.Python.3.12 -e` | `brew install python@3.12` | `python --version` |
| kubectl | `winget install --id Kubernetes.kubectl -e` | `brew install kubectl` | `kubectl version --client` |
| kind (local Kubernetes) | `winget install --id Kubernetes.kind -e` | `brew install kind` | `kind version` |

On Linux use your package manager (`apt`, `dnf`, ...) or the vendor's download page for the same tools.

## Get the code

```bash
git clone https://github.com/Maarioon/Kubernetes-Secured-Data-Platform-Capstone.git
cd Kubernetes-Secured-Data-Platform-Capstone
```
Look around before you run anything:

```bash
ls            # macOS / Linux
dir           # Windows
```
## Project map: what every file is for

| Path | What it is |
|---|---|
| `.editorconfig` | Editor formatting rules |
| `.github/workflows/ci.yml` | GitHub Actions pipeline (lint, test, validate on every push and pull request) |
| `.gitignore` | Files Git must never track (virtualenvs, state, secrets) |
| `LICENSE` | MIT license |
| `README.md` | Project overview |
| `base/api-deployment.yaml` | Kubernetes/YAML manifest: Deployment, PodDisruptionBudget, Service |
| `base/configmap.yaml` | Kubernetes/YAML manifest: ConfigMap |
| `base/ingest-cronjob.yaml` | Kubernetes/YAML manifest: CronJob |
| `base/kustomization.yaml` | Kubernetes/YAML manifest: Kustomization |
| `base/namespace.yaml` | Kubernetes/YAML manifest: Namespace |
| `base/networkpolicies.yaml` | Kubernetes/YAML manifest: NetworkPolicy |
| `base/rbac.yaml` | Kubernetes/YAML manifest: Role, RoleBinding, ServiceAccount |
| `base/secret.example.yaml` | Kubernetes/YAML manifest: Secret |
| `conftest.py` | pytest configuration so tests can import the project from the repo root |
| `docs/architecture.md` | Documentation |
| `docs/architecture.svg` | Architecture diagram (vector) |
| `kind/cluster.yaml` | Kubernetes/YAML manifest: Cluster |
| `observability/otel-collector.yaml` | Kubernetes/YAML manifest: ConfigMap, Deployment, Namespace, Service |
| `overlays/dev/kustomization.yaml` | Kubernetes/YAML manifest: Kustomization |
| `overlays/prod/kustomization.yaml` | Kubernetes/YAML manifest: Kustomization |
| `policies/disallow-latest-and-require-limits.yaml` | Kubernetes/YAML manifest: ClusterPolicy |
| `policies/kustomization.yaml` | Kubernetes/YAML manifest: Kustomization |
| `policies/verify-images.yaml` | Kubernetes/YAML manifest: ClusterPolicy |
| `requirements-dev.txt` | Python dependencies |
| `tests/test_check_manifests.py` | Unit tests (10 test functions) |
| `tools/__init__.py` | Package marker |
| `tools/check_manifests.py` | Static policy check for Kubernetes manifests (no cluster needed). |

## Set up your local environment

**Step 1. Create an isolated Python environment** so this project's packages do not mix with anything else on your machine.

Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```
If PowerShell refuses to run the script, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once and retry.

macOS / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```
Your prompt now starts with `(.venv)`. Everything you install from here stays inside this folder.

**Step 2. Install the dependencies.**

```bash
pip install -r requirements-dev.txt
```
`requirements-dev.txt` lists exactly what is needed:

```text
pytest>=8
PyYAML>=6
```
**Step 3. Run the tests.** This is the quickest way to prove your environment is correct.

```bash
python -m pytest -v
```
What you should see: every test line ending in `PASSED`, and a final summary like:

```text
10 passed, 1 warning in 0.18s
```
## Build and understand it, step by step

This is the heart of the guide. Each step explains **what** you are building, **why** it is designed that way, and shows the real code from this repository so you can copy the approach for your own project.

### Step 1. Static policy check for Kubernetes manifests (no cluster needed).

**What and why.** Static policy check for Kubernetes manifests (no cluster needed).

**Files for this step:** `tools/check_manifests.py`

`tools/check_manifests.py` explained: Static policy check for Kubernetes manifests (no cluster needed). Rules (per workload in a data-platform style namespace): R1 containers run as non-root with allowPrivilegeEscalation=false and drop ALL capabilities R2 images are pinned (tag other than latest, or digest) R3 cpu+memory limits are set R4 the manifest set contains a default-deny NetworkPolicy R5 no Secret with real-looking data is committed (stringData values other than REPLACE_ME)

| Name | Kind | Signature | Notes |
|---|---|---|---|
| `pod_spec` | def | `(doc: dict) -> dict | None` | see source |
| `check_container` | def | `(owner: str, c: dict) -> list[str]` | see source |
| `check_docs` | def | `(docs: list[dict], require_default_deny: bool=True) -> list[str]` | see source |
| `load` | def | `(paths: list[str]) -> list[dict]` | see source |
| `main` | def | `(argv: list[str]) -> int` | see source |

**Reading guide.** Read the code in this order; each entry says what the function takes, what it decides, what it calls and what it gives back, so you can follow the logic before reading the lines.

- `pod_spec` (line 21)
  - **Takes** `doc` (`dict`)
  - **Decides on** `kind == 'CronJob'`; `kind in WORKLOADS`
  - **Returns** `None`; `spec.get('jobTemplate', {}).get('spec', {}).get('template', {}).get('s`; `spec.get('template', {}).get('spec')`
- `check_container` (line 31)
  - **Takes** `owner` (`str`), `c` (`dict`)
  - **Decides on** `not sc.get('runAsNonRoot') and (not (isinstance(sc.get('runAsUser'), int) and sc`; `sc.get('allowPrivilegeEscalation') is not False`; `'ALL' not in [str(x).upper() for x in sc.get('capabilities', {}).get('drop', [])`; `'@sha256:' not in image`
  - **Calls** `rsplit`
  - **Returns** `out`
- `check_docs` (line 52)
  - **Takes** `docs` (`list[dict]`), `require_default_deny` (`bool`)
  - **Decides on** `require_default_deny`; `not isinstance(d, dict)`; `spec is not None`; `d.get('kind') == 'Secret'`
  - **Calls** `pod_spec`, `any`, `check_container`
  - **Returns** `problems`
- `load` (line 80)
  - **Takes** `paths` (`list[str]`)
  - **Decides on** `f.name == 'kustomization.yaml'`
  - **Calls** `Path`, `is_file`, `open`, `rglob`, `safe_load_all`
  - **Returns** `docs`
- `main` (line 93)
  - **Takes** `argv` (`list[str]`)
  - **Decides on** `not argv`
  - **Calls** `check_docs`, `print`, `load`
  - **Returns** `1 if problems else 0`; `2`

<details>
<summary><code>tools/check_manifests.py</code> (105 lines) &mdash; click to read the full file</summary>

```python
#!/usr/bin/env python3
"""Static policy check for Kubernetes manifests (no cluster needed).

Rules (per workload in a data-platform style namespace):
  R1 containers run as non-root with allowPrivilegeEscalation=false and drop ALL capabilities
  R2 images are pinned (tag other than latest, or digest)
  R3 cpu+memory limits are set
  R4 the manifest set contains a default-deny NetworkPolicy
  R5 no Secret with real-looking data is committed (stringData values other than REPLACE_ME)
"""
from __future__ import annotations

import pathlib
import sys

import yaml

WORKLOADS = {"Deployment", "StatefulSet", "DaemonSet", "CronJob", "Job"}


def pod_spec(doc: dict) -> dict | None:
    kind = doc.get("kind")
    spec = doc.get("spec", {})
    if kind == "CronJob":
        return spec.get("jobTemplate", {}).get("spec", {}).get("template", {}).get("spec")
    if kind in WORKLOADS:
        return spec.get("template", {}).get("spec")
    return None


def check_container(owner: str, c: dict) -> list[str]:
    out = []
    name = f"{owner}/{c.get('name', '?')}"
    sc = c.get("securityContext", {})
    if not sc.get("runAsNonRoot") and not (isinstance(sc.get("runAsUser"), int) and sc["runAsUser"] > 0):
        out.append(f"{name}: must run as non-root")
    if sc.get("allowPrivilegeEscalation") is not False:
        out.append(f"{name}: allowPrivilegeEscalation must be false")
    if "ALL" not in [str(x).upper() for x in sc.get("capabilities", {}).get("drop", [])]:
        out.append(f"{name}: must drop ALL capabilities")
    image = c.get("image", "")
    if "@sha256:" not in image:
        tag = image.rsplit(":", 1)[1] if ":" in image.split("/")[-1] else ""
        if not tag or tag == "latest":
            out.append(f"{name}: image must be pinned (got '{image}')")
    limits = c.get("resources", {}).get("limits", {})
    if not limits.get("cpu") or not limits.get("memory"):
        out.append(f"{name}: cpu and memory limits are required")
    return out


def check_docs(docs: list[dict], require_default_deny: bool = True) -> list[str]:
    problems: list[str] = []
    for d in docs:
        if not isinstance(d, dict):
            continue
        spec = pod_spec(d)
        if spec is not None:
            owner = f"{d['kind']}/{d.get('metadata', {}).get('name', '?')}"
            for c in spec.get("containers", []) + spec.get("initContainers", []):
                problems += check_container(owner, c)
        if d.get("kind") == "Secret":
            vals = {**d.get("stringData", {}), **d.get("data", {})}
            if any(v != "REPLACE_ME" for v in vals.values()):
                problems.append(f"Secret/{d.get('metadata', {}).get('name', '?')}: contains non-placeholder data")
    if require_default_deny:
        has_deny = any(
            d.get("kind") == "NetworkPolicy"
            and d["spec"].get("podSelector") == {}
            and set(d["spec"].get("policyTypes", [])) >= {"Ingress", "Egress"}
            and not d["spec"].get("ingress")
            and not d["spec"].get("egress")
            for d in docs if isinstance(d, dict)
        )
        if not has_deny:
            problems.append("no default-deny NetworkPolicy (podSelector {}, Ingress+Egress, no rules)")
    return problems


def load(paths: list[str]) -> list[dict]:
    docs: list[dict] = []
    for p in paths:
        base = pathlib.Path(p)
        files = [base] if base.is_file() else sorted(list(base.rglob("*.yaml")) + list(base.rglob("*.yml")))
        for f in files:
            if f.name == "kustomization.yaml":
                continue
            with open(f, encoding="utf-8") as fh:
                docs += [d for d in yaml.safe_load_all(fh) if d]
    return docs


def main(argv: list[str]) -> int:
    if not argv:
        print("usage: check_manifests.py <dir|file> [...]", file=sys.stderr)
        return 2
    problems = check_docs(load(argv))
    for p in problems:
        print("FAIL", p)
    print("manifest check:", "FAILED" if problems else "ok")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
```

</details>

**Checkpoint 1.** Run `python -m pytest -v` again; the tests that exercise these files must still pass. If a test fails, the failure message names the exact function and the expected value.

### Running the code directly

These modules have a command-line entry point. Run each with `--help` first to see its options (modules without argparse will simply run):

```bash
python -m tools.check_manifests --help
```

### Commands and notes from the project documentation

These sections come from the project's own README and cover the project-specific commands in the order the author uses them.

**Try it on a local cluster**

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

**CI**

`tools/check_manifests.py` renders every manifest and fails on policy violations (root containers, `latest` tags, missing limits, missing default-deny); `kubeconform` validates schemas; `kustomize build` must succeed for every overlay.

```bash
python tools/check_manifests.py base overlays      # needs PyYAML
python -m pytest
```

### Kubernetes manifests

These manifests are applied with `kubectl`. To try them locally, create a throwaway cluster with kind first (`kind create cluster --name demo`), then:

- `base/api-deployment.yaml`: Kubernetes/YAML manifest: Deployment, PodDisruptionBudget, Service
- `base/configmap.yaml`: Kubernetes/YAML manifest: ConfigMap
- `base/ingest-cronjob.yaml`: Kubernetes/YAML manifest: CronJob
- `base/kustomization.yaml`: Kubernetes/YAML manifest: Kustomization
- `base/namespace.yaml`: Kubernetes/YAML manifest: Namespace
- `base/networkpolicies.yaml`: Kubernetes/YAML manifest: NetworkPolicy
- `base/rbac.yaml`: Kubernetes/YAML manifest: Role, RoleBinding, ServiceAccount
- `base/secret.example.yaml`: Kubernetes/YAML manifest: Secret
- `kind/cluster.yaml`: Kubernetes/YAML manifest: Cluster
- `observability/otel-collector.yaml`: Kubernetes/YAML manifest: ConfigMap, Deployment, Namespace, Service
- `overlays/dev/kustomization.yaml`: Kubernetes/YAML manifest: Kustomization
- `overlays/prod/kustomization.yaml`: Kubernetes/YAML manifest: Kustomization
- `policies/disallow-latest-and-require-limits.yaml`: Kubernetes/YAML manifest: ClusterPolicy
- `policies/kustomization.yaml`: Kubernetes/YAML manifest: Kustomization
- `policies/verify-images.yaml`: Kubernetes/YAML manifest: ClusterPolicy

```bash
kubectl apply --dry-run=server -f <file>   # validate against the API first
kubectl apply -f <file>
kubectl get all -A
```
## Verify it works

The tests are the executable specification of the behaviour. Run them all, then one file or one test while you work:

```bash
python -m pytest -v
python -m pytest tests/ -k <word-in-test-name> -v
```
| Test file | Test | What it proves |
|---|---|---|
| `tests/test_check_manifests.py` | `test_repository_base_manifests_pass` | Repository base manifests pass. |
| `tests/test_check_manifests.py` | `test_good_workload_has_no_container_problems` | Good workload has no container problems. |
| `tests/test_check_manifests.py` | `test_latest_and_untagged_rejected` | Latest and untagged rejected. |
| `tests/test_check_manifests.py` | `test_digest_is_accepted` | Digest is accepted. |
| `tests/test_check_manifests.py` | `test_root_and_privesc_and_caps_rejected` | Root and privesc and caps rejected. |
| `tests/test_check_manifests.py` | `test_missing_limits_rejected` | Missing limits rejected. |
| `tests/test_check_manifests.py` | `test_cronjob_is_inspected` | Cronjob is inspected. |
| `tests/test_check_manifests.py` | `test_default_deny_required` | Default deny required. |
| `tests/test_check_manifests.py` | `test_allow_policy_is_not_default_deny` | Allow policy is not default deny. |
| `tests/test_check_manifests.py` | `test_real_secret_data_rejected` | Real secret data rejected. |

To see that a test genuinely protects behaviour, break the code on purpose (for example change a threshold constant), run the tests, watch the matching test fail with a clear message, then undo the change.

## How the CI pipeline protects you

`.github/workflows/ci.yml` runs automatically on every push and pull request on GitHub, so nobody can merge code that breaks the checks. Its steps, in order:

1. **install kubeconform**: `|`
2. **kustomize build + schema validation**: `|`

Open the **Actions** tab of your fork to watch it run. A red cross means a step failed; click it to read the log, fix the cause locally with the same command, and push again.

<details>
<summary><code>.github/workflows/ci.yml</code> (34 lines) &mdash; click to read the full file</summary>

```yaml
name: ci
on:
  pull_request:
  push:
    branches: [main]

permissions:
  contents: read

jobs:
  policy-check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12", cache: pip }
      - run: pip install -r requirements-dev.txt
      - run: python -m pytest -q
      - run: python tools/check_manifests.py base

  render-and-validate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: install kubeconform
        run: |
          curl -sSL https://github.com/yannh/kubeconform/releases/download/v0.6.7/kubeconform-linux-amd64.tar.gz | tar xz
          sudo mv kubeconform /usr/local/bin/
      - name: kustomize build + schema validation
        run: |
          for d in overlays/dev overlays/prod; do
            kubectl kustomize "$d" | kubeconform -strict -summary -ignore-missing-schemas
          done
          kubectl kustomize policies | kubeconform -summary -ignore-missing-schemas
```

</details>

## Make it your own

Follow this checklist to turn the project into your own, not a copy of mine:

1. **Fork or copy.** Click *Fork* on GitHub (or `git clone` then delete `.git` and run `git init`) so history starts clean.
2. **Rename identifiers.** Search for the project's resource and package names and replace them with yours: `git grep -n "<old-name>"`.
3. **Swap the inputs.** Replace sample data and config values with your own sources, keeping the data shapes the tests expect.
4. **Change one behaviour at a time.** Write or edit a test first, watch it fail, change the code until it passes.
5. **Keep the tests green.** They are your safety net when you change thresholds, schemas or rules.
6. **Update the diagram** in `docs/architecture.svg` and the notes in `docs/architecture.md` whenever the design changes, so the documentation stays true.
7. **Never commit secrets or account IDs.** Use environment variables or a secret manager; `.gitignore` already excludes common secret files.

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `python` is not recognized | Python not on PATH | Reinstall and tick *Add python.exe to PATH*; or use `py` on Windows |
| `ModuleNotFoundError` when running tests | Virtual environment not active or dependencies not installed | Activate `.venv`, then re-run the install command |
| PowerShell: *running scripts is disabled* | Execution policy | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| `pytest` collects 0 tests | Wrong directory | Run it from the repository root, where `conftest.py` lives |
| `kubectl` talks to the wrong cluster | Wrong context | `kubectl config get-contexts` then `kubectl config use-context <name>` |

## Clean up

Leave the Python environment with `deactivate` and delete the `.venv` folder when you no longer need it.

## Further reading

- [Apache Airflow documentation](https://airflow.apache.org/docs/)
- [dbt documentation](https://docs.getdbt.com/)
- [Argo CD and Argo Rollouts docs](https://argo-rollouts.readthedocs.io/)
- [pytest documentation](https://docs.pytest.org/)
- [AWS documentation](https://docs.aws.amazon.com/)
- [Kubernetes documentation](https://kubernetes.io/docs/home/)
- [GitHub Actions documentation](https://docs.github.com/actions)

- Architecture write-up for this repo: [architecture.md](architecture.md)

