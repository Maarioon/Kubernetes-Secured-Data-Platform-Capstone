import copy
import pathlib

import check_manifests as cm

ROOT = pathlib.Path(__file__).resolve().parent.parent


def test_repository_base_manifests_pass():
    assert cm.check_docs(cm.load([str(ROOT / "base")])) == []


def _deployment(**container):
    c = {
        "name": "app", "image": "ghcr.io/x/app:1.2.3",
        "resources": {"limits": {"cpu": "1", "memory": "1Gi"}},
        "securityContext": {"runAsNonRoot": True, "allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]}},
    }
    c.update(container)
    return {"kind": "Deployment", "metadata": {"name": "d"}, "spec": {"template": {"spec": {"containers": [c]}}}}


def test_good_workload_has_no_container_problems():
    assert cm.check_docs([_deployment()], require_default_deny=False) == []


def test_latest_and_untagged_rejected():
    for image in ("nginx:latest", "nginx"):
        probs = cm.check_docs([_deployment(image=image)], require_default_deny=False)
        assert any("pinned" in p for p in probs), image


def test_digest_is_accepted():
    assert cm.check_docs([_deployment(image="ghcr.io/x/app@sha256:" + "a" * 64)], require_default_deny=False) == []


def test_root_and_privesc_and_caps_rejected():
    bad = _deployment(securityContext={"runAsUser": 0})
    probs = cm.check_docs([bad], require_default_deny=False)
    assert any("non-root" in p for p in probs)
    assert any("allowPrivilegeEscalation" in p for p in probs)
    assert any("capabilities" in p for p in probs)


def test_missing_limits_rejected():
    d = _deployment()
    del d["spec"]["template"]["spec"]["containers"][0]["resources"]
    assert any("limits" in p for p in cm.check_docs([d], require_default_deny=False))


def test_cronjob_is_inspected():
    cj = {"kind": "CronJob", "metadata": {"name": "j"},
          "spec": {"jobTemplate": {"spec": {"template": {"spec": {"containers": [{"name": "c", "image": "x:latest"}]}}}}}}
    assert cm.check_docs([cj], require_default_deny=False)


def test_default_deny_required():
    assert any("default-deny" in p for p in cm.check_docs([_deployment()]))
    deny = {"kind": "NetworkPolicy", "spec": {"podSelector": {}, "policyTypes": ["Ingress", "Egress"]}}
    assert cm.check_docs([_deployment(), deny]) == []


def test_allow_policy_is_not_default_deny():
    allow = {"kind": "NetworkPolicy", "spec": {"podSelector": {}, "policyTypes": ["Ingress", "Egress"], "egress": [{}]}}
    assert any("default-deny" in p for p in cm.check_docs([_deployment(), allow]))


def test_real_secret_data_rejected():
    s = {"kind": "Secret", "metadata": {"name": "s"}, "stringData": {"password": "hunter2"}}
    assert any("non-placeholder" in p for p in cm.check_docs([s], require_default_deny=False))
    ok = copy.deepcopy(s)
    ok["stringData"]["password"] = "REPLACE_ME"
    assert cm.check_docs([ok], require_default_deny=False) == []
