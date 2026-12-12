"""P8: OpenTofu manages the local kind cluster from a pinned toolbox container.

Usage: python -m scripts.p8_opentofu {build,check,lock,plan,apply,destroy} ...

Only the kind cluster is managed. The Kubernetes bootstrap, Argo CD and the
applications stay in the P7 flow. OpenTofu never runs on the host: every command
uses a locally built, checksum-verified toolbox image, and only cluster
commands receive the Docker socket.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INFRA = ROOT / "infra" / "opentofu"
STATE = ROOT / ".local" / "opentofu"
POLICY_FILE = INFRA / "policy.json"
CONTAINER_INFRA = "/workspace/infra"
CONTAINER_STATE = "/state"
SOCKET = "/var/run/docker.sock"
CLUSTER_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,30}$")
PLAN_FILE = "cluster.tfplan"
DESTROY_FILE = "destroy.tfplan"
RECORD_FILE = "plan-source.json"
# Runs tofu, then hands files written as root back to the invoking user (POSIX only).
RUN_SCRIPT = (
    'tofu "$@"; rc=$?; '
    'if [ -n "$LOCAL_UID" ]; then chown -R "$LOCAL_UID:$LOCAL_GID" /state /workspace/infra 2>/dev/null || true; fi; '
    "exit $rc"
)


class OpenTofuError(Exception):
    pass


def load_policy():
    return json.loads(POLICY_FILE.read_text(encoding="utf-8"))


def cluster_name_type(value):
    if not CLUSTER_NAME.fullmatch(value):
        raise argparse.ArgumentTypeError("use 1-31 lowercase letters, digits or hyphens")
    return value


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def source_hash():
    digest = hashlib.sha256()
    for path in sorted(INFRA.rglob("*")):
        relative = path.relative_to(INFRA)
        if path.is_file() and ".terraform" not in relative.parts:
            digest.update(relative.as_posix().encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def canonical(value):
    """Treat null, "", [] and {} alike: the provider's refresh normalizes null to empty values."""
    if isinstance(value, dict):
        value = {key: canonical(item) for key, item in value.items()}
        value = {key: item for key, item in value.items() if item is not None}
    elif isinstance(value, list):
        value = [canonical(item) for item in value]
    return None if value in (None, "", [], {}) else value


def substantive_drift(plan):
    return [
        drift["address"]
        for drift in plan.get("resource_drift") or []
        if canonical(drift["change"].get("before")) != canonical(drift["change"].get("after"))
    ]


def check_cluster_values(values, policy, cluster_name):
    problems = []
    if values.get("name") != cluster_name:
        problems.append(f"cluster name must be {cluster_name!r}, got {values.get('name')!r}")
    if values.get("node_image") != policy["node_image"]:
        problems.append("node image differs from the pinned policy image")
    if values.get("wait_for_ready") is not True:
        problems.append("wait_for_ready must be true")
    nodes = [node for config in values.get("kind_config") or [] for node in config.get("node") or []]
    if [node.get("role") for node in nodes] != ["control-plane"]:
        problems.append("exactly one control-plane node is required")
    return problems


def evaluate_plan(plan, policy, cluster_name, destroy=False):
    """Return the reasons a saved plan must not be applied (empty means safe)."""
    changes = plan.get("resource_changes") or []
    addresses = {change["address"] for change in changes}
    expected = set(policy["addresses"])
    problems = []
    if not addresses <= expected or (not destroy and addresses != expected):
        problems.append(f"planned addresses {sorted(addresses)} differ from {sorted(expected)}")
    allowed = [["delete"]] if destroy else [["no-op"], ["create"]]
    for change in changes:
        actions = change["change"]["actions"]
        if actions not in allowed:
            problems.append(f"unsafe action {actions} at {change['address']}")
    if not destroy:
        drifted = substantive_drift(plan)
        if drifted:
            problems.append(f"infrastructure drift at {drifted}; review before planning again")
        resources = plan.get("planned_values", {}).get("root_module", {}).get("resources", [])
        for resource in resources:
            problems += check_cluster_values(resource.get("values", {}), policy, cluster_name)
    return problems


def require_safe(plan, policy, cluster_name, destroy=False):
    problems = evaluate_plan(plan, policy, cluster_name, destroy)
    if problems:
        raise OpenTofuError("Plan rejected:\n- " + "\n- ".join(problems))


def toolbox_argv(policy, tofu_args, *, cluster=False, writable=False, data_dir="data", cluster_name=None):
    argv = ["docker", "run", "--rm"]
    if cluster:
        argv += ["-v", f"{SOCKET}:{SOCKET}"]
    infra_mount = f"type=bind,source={INFRA},target={CONTAINER_INFRA}" + ("" if writable else ",readonly")
    argv += ["--mount", infra_mount, "--mount", f"type=bind,source={STATE},target={CONTAINER_STATE}"]
    argv += ["-e", "TF_IN_AUTOMATION=1", "-e", f"TF_DATA_DIR={CONTAINER_STATE}/{data_dir}"]
    if cluster_name:
        argv += ["-e", f"TF_VAR_cluster_name={cluster_name}"]
    if os.name == "posix":
        argv += ["-e", f"LOCAL_UID={os.getuid()}", "-e", f"LOCAL_GID={os.getgid()}"]
    return argv + ["-w", CONTAINER_INFRA, policy["toolbox_image"], "sh", "-c", RUN_SCRIPT, "sh", *tofu_args]


def execute(argv, capture=False, ok=(0,)):
    print("+ " + " ".join(argv), file=sys.stderr, flush=True)
    result = subprocess.run(argv, text=True, stdout=subprocess.PIPE if capture else None, stderr=subprocess.STDOUT if capture else None)
    if result.returncode not in ok:
        raise OpenTofuError(f"Command failed with exit code {result.returncode}:\n{result.stdout or ''}"[-12000:])
    return result


def prepare_state():
    STATE.mkdir(parents=True, exist_ok=True)
    if os.name == "posix":
        STATE.chmod(0o700)


def ensure_toolbox(policy, rebuild=False):
    tag = policy["toolbox_image"]
    exists = subprocess.run(["docker", "image", "inspect", tag], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    if rebuild or not exists:
        toolbox = INFRA / "toolbox"
        execute(["docker", "build", "--build-arg", f"TOFU_VERSION={policy['opentofu_version']}", "-t", tag, "-f", str(toolbox / "Dockerfile"), str(toolbox)])


def tofu(policy, tofu_args, capture=False, ok=(0,), **options):
    return execute(toolbox_argv(policy, tofu_args, **options), capture=capture, ok=ok)


def init_backend(policy, cluster_name):
    tofu(policy, ["init", "-input=false", "-lockfile=readonly", f"-backend-config=path={CONTAINER_STATE}/terraform.tfstate"], cluster_name=cluster_name)


def show_plan(policy, plan_file, cluster_name):
    result = tofu(policy, ["show", "-json", f"{CONTAINER_STATE}/{plan_file}"], capture=True, cluster_name=cluster_name)
    return json.loads(result.stdout)


def cmd_build(args, policy):
    ensure_toolbox(policy, rebuild=True)
    prepare_state()
    tofu(policy, ["version"])


def cmd_check(args, policy):
    ensure_toolbox(policy)
    prepare_state()
    tofu(policy, ["fmt", "-check", "-recursive", "-diff"], data_dir="data-check")
    tofu(policy, ["init", "-backend=false", "-input=false", "-lockfile=readonly"], data_dir="data-check")
    tofu(policy, ["validate"], data_dir="data-check")
    print("OpenTofu check passed: fmt, locked init and validate (no cluster contacted).")


def cmd_lock(args, policy):
    ensure_toolbox(policy)
    prepare_state()
    platforms = [f"-platform={platform}" for platform in policy["lock_platforms"]]
    tofu(policy, ["providers", "lock", *platforms], writable=True, data_dir="data-check")
    print("Review and commit infra/opentofu/.terraform.lock.hcl as a separate change.")


def plan_summary(plan, cluster_name, problems):
    """Secret-free evidence: the raw plan JSON embeds the cluster's client key once it exists."""
    return {
        "cluster_name": cluster_name,
        "changes": [{"address": change["address"], "actions": change["change"]["actions"]} for change in plan.get("resource_changes") or []],
        "substantive_drift": substantive_drift(plan),
        "rejected": problems,
    }


def cmd_plan(args, policy):
    name = args.cluster_name or policy["default_cluster_name"]
    ensure_toolbox(policy)
    prepare_state()
    for stale in (STATE / RECORD_FILE, STATE / PLAN_FILE, STATE / "plan.json"):
        stale.unlink(missing_ok=True)
    init_backend(policy, name)
    tofu(policy, ["validate"], cluster_name=name)
    planned = tofu(policy, ["plan", "-input=false", "-detailed-exitcode", f"-out={CONTAINER_STATE}/{PLAN_FILE}"], capture=True, ok=(0, 2), cluster=True, cluster_name=name)
    print(planned.stdout)
    (STATE / "plan.txt").write_text(planned.stdout, encoding="utf-8")
    plan = show_plan(policy, PLAN_FILE, name)
    problems = evaluate_plan(plan, policy, name)
    (STATE / "plan-summary.json").write_text(json.dumps(plan_summary(plan, name, problems), indent=2) + "\n", encoding="utf-8")
    if problems:
        raise OpenTofuError("Plan rejected:\n- " + "\n- ".join(problems))
    record = {"cluster_name": name, "source": source_hash(), "binary": sha256_file(STATE / PLAN_FILE)}
    (STATE / RECORD_FILE).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(f"Plan accepted for cluster {name!r}. Review it, then run apply --allow-cluster-operations.")


def require_opt_in(args):
    if not args.allow_cluster_operations:
        raise OpenTofuError("Cluster operations are disabled. Pass --allow-cluster-operations after reviewing the plan.")


def load_record():
    try:
        return json.loads((STATE / RECORD_FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise OpenTofuError("No accepted plan found; run plan first.") from None


def verify_record(record):
    if record["source"] != source_hash():
        raise OpenTofuError("Source changed after plan; generate and review a fresh plan.")
    if record["binary"] != sha256_file(STATE / PLAN_FILE):
        raise OpenTofuError("Saved plan changed; generate and review a fresh plan.")


def cmd_apply(args, policy):
    require_opt_in(args)
    ensure_toolbox(policy)
    record = load_record()
    verify_record(record)
    name = record["cluster_name"]
    init_backend(policy, name)
    # The binary plan is re-read: edited JSON is never an authorization.
    require_safe(show_plan(policy, PLAN_FILE, name), policy, name)
    tofu(policy, ["apply", "-input=false", f"{CONTAINER_STATE}/{PLAN_FILE}"], cluster=True, cluster_name=name)
    (STATE / PLAN_FILE).unlink(missing_ok=True)
    (STATE / RECORD_FILE).unlink(missing_ok=True)
    print(f"Cluster {name!r} applied. Kubeconfig: {STATE / 'kubeconfig'} (context kind-{name}).")


def cmd_destroy(args, policy):
    require_opt_in(args)
    name = args.cluster_name or policy["default_cluster_name"]
    if args.confirm_destroy != name:
        raise OpenTofuError(f"Destroying deletes the cluster and ALL data in its PersistentVolumes. Pass --confirm-destroy {name}.")
    ensure_toolbox(policy)
    prepare_state()
    init_backend(policy, name)
    tofu(policy, ["plan", "-destroy", "-input=false", f"-out={CONTAINER_STATE}/{DESTROY_FILE}"], cluster=True, cluster_name=name)
    require_safe(show_plan(policy, DESTROY_FILE, name), policy, name, destroy=True)
    tofu(policy, ["apply", "-input=false", f"{CONTAINER_STATE}/{DESTROY_FILE}"], cluster=True, cluster_name=name)
    (STATE / DESTROY_FILE).unlink(missing_ok=True)
    print(f"Cluster {name!r} destroyed.")


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, function, help_text in (
        ("build", cmd_build, "(re)build the pinned toolbox image"),
        ("check", cmd_check, "fmt -check, locked init and validate; contacts no cluster"),
        ("lock", cmd_lock, "regenerate the dependency lock for the toolbox platforms"),
        ("plan", cmd_plan, "create and policy-check a saved plan (read-only)"),
        ("apply", cmd_apply, "apply the accepted saved plan"),
        ("destroy", cmd_destroy, "delete the cluster and its data"),
    ):
        command = commands.add_parser(name, help=help_text)
        command.set_defaults(handler=function)
        if name in ("plan", "destroy"):
            command.add_argument("--cluster-name", type=cluster_name_type, help="override the cluster name (e.g. a disposable test cluster)")
        if name in ("apply", "destroy"):
            command.add_argument("--allow-cluster-operations", action="store_true")
        if name == "destroy":
            command.add_argument("--confirm-destroy", metavar="NAME")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        args.handler(args, load_policy())
    except (OpenTofuError, OSError, ValueError, KeyError) as exc:
        print(f"P8 OpenTofu: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
