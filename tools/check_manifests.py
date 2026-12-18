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
