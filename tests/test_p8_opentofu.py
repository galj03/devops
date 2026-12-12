import copy
import json
import re
from pathlib import Path

import pytest
import yaml

from scripts import p8_opentofu as p8

ROOT = Path(__file__).resolve().parents[1]
POLICY = json.loads((ROOT / "infra" / "opentofu" / "policy.json").read_text(encoding="utf-8"))
NAME = "pycinwa"
ADDRESS = "kind_cluster.pycinwa"


def values(**overrides):
    base = {
        "name": NAME,
        "node_image": POLICY["node_image"],
        "wait_for_ready": True,
        "kubeconfig_path": "/state/kubeconfig",
        "kind_config": [{"node": [{"role": "control-plane", "labels": None}], "networking": []}],
    }
    base.update(overrides)
    return base


def plan_with(actions=("create",), drift=None, **overrides):
    plan = {
        "planned_values": {"root_module": {"resources": [{"address": ADDRESS, "values": values(**overrides)}]}},
        "resource_changes": [{"address": ADDRESS, "change": {"actions": list(actions)}}],
    }
    if drift is not None:
        plan["resource_drift"] = drift
    return plan


def test_pins_in_hcl_policy_lock_and_kind_config_agree():
    infra = ROOT / "infra" / "opentofu"
    versions = (infra / "versions.tf").read_text(encoding="utf-8")
    variables = (infra / "variables.tf").read_text(encoding="utf-8")
    lock = (infra / ".terraform.lock.hcl").read_text(encoding="utf-8")
    kind_image = yaml.safe_load((ROOT / "deploy" / "kind.yaml").read_text(encoding="utf-8"))["nodes"][0]["image"]
    assert f'required_version = "= {POLICY["opentofu_version"]}"' in versions
    assert f'version = "= {POLICY["provider"]["version"]}"' in versions
    assert POLICY["provider"]["source"] in versions
    assert f'default     = "{POLICY["node_image"]}"' in variables
    assert f'default     = "{POLICY["default_cluster_name"]}"' in variables
    assert POLICY["node_image"] == kind_image
    assert f'provider "registry.opentofu.org/{POLICY["provider"]["source"]}"' in lock
    assert f'version     = "{POLICY["provider"]["version"]}"' in lock
    assert len(re.findall(r'"h1:', lock)) >= len(POLICY["lock_platforms"])
    assert re.search(r"@sha256:[0-9a-f]{64}$", POLICY["node_image"])


@pytest.mark.parametrize("actions", [("create",), ("no-op",)])
def test_accepts_create_and_noop(actions):
    assert p8.evaluate_plan(plan_with(actions), POLICY, NAME) == []


def test_ignores_provider_null_to_empty_normalization():
    drift = [{"address": ADDRESS, "change": {"actions": ["update"], "before": {"labels": None, "kind_config": [{"x": None}]}, "after": {"labels": {}, "kind_config": [{"x": []}]}}}]
    assert p8.evaluate_plan(plan_with(("no-op",), drift=drift), POLICY, NAME) == []


@pytest.mark.parametrize(
    "plan, expected",
    [
        (plan_with(("delete", "create")), "unsafe action"),
        (plan_with(("create", "delete")), "unsafe action"),
        (plan_with(("update",)), "unsafe action"),
        (plan_with(node_image="kindest/node:latest"), "node image"),
        (plan_with(name="other"), "cluster name"),
        (plan_with(wait_for_ready=False), "wait_for_ready"),
        (plan_with(kind_config=[{"node": [{"role": "control-plane"}, {"role": "worker"}]}]), "control-plane"),
        (plan_with(("no-op",), drift=[{"address": ADDRESS, "change": {"actions": ["delete"], "before": {"name": NAME}, "after": None}}]), "drift"),
    ],
)
def test_rejects_unsafe_plans(plan, expected):
    problems = p8.evaluate_plan(plan, POLICY, NAME)
    assert problems and any(expected in problem for problem in problems)


def test_rejects_unexpected_resource_address():
    plan = plan_with()
    plan["resource_changes"].append({"address": "kind_cluster.extra", "change": {"actions": ["create"]}})
    assert any("addresses" in problem for problem in p8.evaluate_plan(plan, POLICY, NAME))


def test_destroy_accepts_only_deleting_the_cluster():
    assert p8.evaluate_plan(plan_with(("delete",)), POLICY, NAME, destroy=True) == []
    assert p8.evaluate_plan({"resource_changes": []}, POLICY, NAME, destroy=True) == []
    assert p8.evaluate_plan(plan_with(("create",)), POLICY, NAME, destroy=True)
    with pytest.raises(p8.OpenTofuError):
        p8.require_safe(plan_with(("create",)), POLICY, NAME, destroy=True)


def test_docker_socket_is_given_only_to_cluster_commands(monkeypatch):
    monkeypatch.setattr(p8, "INFRA", Path("/repo/infra"))
    monkeypatch.setattr(p8, "STATE", Path("/repo/.local"))
    safe = p8.toolbox_argv(POLICY, ["validate"])
    cluster = p8.toolbox_argv(POLICY, ["plan"], cluster=True, cluster_name="demo")
    assert "/var/run/docker.sock:/var/run/docker.sock" not in " ".join(safe)
    assert "/var/run/docker.sock:/var/run/docker.sock" in " ".join(cluster)
    assert any(item.endswith(",readonly") for item in safe)
    assert "TF_VAR_cluster_name=demo" in cluster and "TF_VAR_cluster_name=demo" not in safe
    assert p8.toolbox_argv(POLICY, ["providers", "lock"], writable=True).count("--mount") == 2
    assert not any(item.endswith(",readonly") for item in p8.toolbox_argv(POLICY, ["x"], writable=True))
    assert safe[-1] == "validate" and POLICY["toolbox_image"] in safe


@pytest.mark.parametrize("value", ["Bad", "-x", "a" * 32, "a_b", ""])
def test_cluster_name_validation_rejects_bad_names(value):
    with pytest.raises(Exception):
        p8.cluster_name_type(value)


def test_source_hash_ignores_the_provider_cache(monkeypatch, tmp_path):
    infra = tmp_path / "infra"
    (infra / ".terraform").mkdir(parents=True)
    (infra / "main.tf").write_text("a", encoding="utf-8")
    monkeypatch.setattr(p8, "INFRA", infra)
    before = p8.source_hash()
    (infra / ".terraform" / "provider").write_text("cache", encoding="utf-8")
    assert p8.source_hash() == before
    (infra / "main.tf").write_text("b", encoding="utf-8")
    assert p8.source_hash() != before


@pytest.fixture
def lab(monkeypatch, tmp_path):
    infra, state = tmp_path / "infra", tmp_path / "state"
    infra.mkdir()
    state.mkdir()
    (infra / "main.tf").write_text("resource", encoding="utf-8")
    (state / p8.PLAN_FILE).write_bytes(b"binary plan")
    monkeypatch.setattr(p8, "INFRA", infra)
    monkeypatch.setattr(p8, "STATE", state)
    calls = []
    monkeypatch.setattr(p8, "ensure_toolbox", lambda policy, rebuild=False: None)
    monkeypatch.setattr(p8, "init_backend", lambda policy, name: calls.append("init"))
    monkeypatch.setattr(p8, "show_plan", lambda policy, plan_file, name: plan_with())
    monkeypatch.setattr(p8, "tofu", lambda policy, args, **options: calls.append(args[0]))
    record = {"cluster_name": NAME, "source": p8.source_hash(), "binary": p8.sha256_file(state / p8.PLAN_FILE)}
    (state / p8.RECORD_FILE).write_text(json.dumps(record), encoding="utf-8")
    return infra, state, calls


class Args:
    allow_cluster_operations = True
    cluster_name = NAME
    confirm_destroy = NAME


def test_apply_requires_explicit_opt_in(lab):
    args = Args()
    args.allow_cluster_operations = False
    with pytest.raises(p8.OpenTofuError, match="disabled"):
        p8.cmd_apply(args, POLICY)
    assert "apply" not in lab[2]


def test_apply_runs_the_reviewed_plan_once_and_consumes_it(lab):
    _, state, calls = lab
    p8.cmd_apply(Args(), POLICY)
    assert calls == ["init", "apply"]
    assert not (state / p8.PLAN_FILE).exists() and not (state / p8.RECORD_FILE).exists()


def test_apply_rejects_source_changes_after_planning(lab):
    infra, _, calls = lab
    (infra / "main.tf").write_text("changed", encoding="utf-8")
    with pytest.raises(p8.OpenTofuError, match="Source changed"):
        p8.cmd_apply(Args(), POLICY)
    assert "apply" not in calls


def test_apply_rejects_a_modified_saved_plan(lab):
    _, state, calls = lab
    (state / p8.PLAN_FILE).write_bytes(b"tampered")
    with pytest.raises(p8.OpenTofuError, match="Saved plan changed"):
        p8.cmd_apply(Args(), POLICY)
    assert "apply" not in calls


def test_apply_rereads_the_binary_plan_and_rejects_unsafe_actions(lab, monkeypatch):
    unsafe = copy.deepcopy(plan_with(("delete", "create")))
    monkeypatch.setattr(p8, "show_plan", lambda policy, plan_file, name: unsafe)
    with pytest.raises(p8.OpenTofuError, match="Plan rejected"):
        p8.cmd_apply(Args(), POLICY)
    assert "apply" not in lab[2]


def test_apply_without_a_plan_asks_for_planning_first(lab):
    (lab[1] / p8.RECORD_FILE).unlink()
    with pytest.raises(p8.OpenTofuError, match="run plan first"):
        p8.cmd_apply(Args(), POLICY)


def test_destroy_needs_matching_confirmation_before_any_command(lab):
    args = Args()
    args.confirm_destroy = "other"
    with pytest.raises(p8.OpenTofuError, match="ALL data"):
        p8.cmd_destroy(args, POLICY)
    assert lab[2] == []


def test_plan_persists_only_a_secret_free_summary(lab, monkeypatch):
    _, state, _ = lab
    secret = "-----BEGIN RSA PRIVATE KEY-----"
    plan = plan_with(("no-op",))
    plan["prior_state"] = {"values": {"client_key": secret}}
    plan["resource_changes"][0]["change"]["after"] = {"client_key": secret}
    monkeypatch.setattr(p8, "show_plan", lambda policy, plan_file, name: plan)

    def fake_tofu(policy, args, **options):
        (state / p8.PLAN_FILE).write_bytes(b"binary plan")
        return type("Result", (), {"stdout": "No changes."})()

    monkeypatch.setattr(p8, "tofu", fake_tofu)
    (state / "plan.json").write_text(secret, encoding="utf-8")
    p8.cmd_plan(Args(), POLICY)
    assert not (state / "plan.json").exists()
    assert secret not in (state / "plan-summary.json").read_text(encoding="utf-8")
    assert json.loads((state / p8.RECORD_FILE).read_text(encoding="utf-8"))["cluster_name"] == NAME


def test_rejected_plan_leaves_no_applicable_record(lab, monkeypatch):
    _, state, _ = lab
    monkeypatch.setattr(p8, "show_plan", lambda policy, plan_file, name: plan_with(("delete", "create")))
    monkeypatch.setattr(p8, "tofu", lambda policy, args, **options: type("Result", (), {"stdout": ""})())
    with pytest.raises(p8.OpenTofuError, match="Plan rejected"):
        p8.cmd_plan(Args(), POLICY)
    assert not (state / p8.RECORD_FILE).exists()
    assert json.loads((state / "plan-summary.json").read_text(encoding="utf-8"))["rejected"]


def test_local_state_and_plans_are_git_ignored():
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    for pattern in (".local/", "**/.terraform/", "*.tfstate*", "*.tfplan"):
        assert pattern in ignored
    assert ".terraform.lock.hcl" not in ignored
