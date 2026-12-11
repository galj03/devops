"""Offline, fail-closed promotion of published P6 artifacts into GitOps desired state."""

import argparse
import json
import re
from pathlib import Path
from xml.etree import ElementTree

import yaml

from scripts.check_p6_release import object_value, read_json, release_manifest, schema_contract, write_json

ROOT = Path(__file__).resolve().parents[1]
ENVIRONMENTS = ("staging", "production")
MIGRATION = """import hashlib, json, os
from pathlib import Path
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
expected = json.loads(os.environ["MIGRATION_HASHES"])
actual = {p.name: hashlib.sha256(p.read_bytes().replace(b"\\r\\n", b"\\n")).hexdigest() for p in Path("migrations/versions").glob("*.py")}
if actual != expected:
    raise RuntimeError("Image migration files differ from the approved release")
engine = create_engine(os.environ["DATABASE_URL"], hide_parameters=True)
with engine.begin() as connection:
    connection.execute(text("SET LOCAL lock_timeout = '60s'"))
    connection.execute(text("SELECT pg_advisory_xact_lock(7007)"))
    exists = connection.scalar(text("SELECT to_regclass('alembic_version')"))
    revision = connection.scalar(text("SELECT version_num FROM alembic_version")) if exists else None
    if revision not in (None, "0001", "0002", "0003"):
        raise RuntimeError("Unsupported database schema; downgrade is forbidden")
    config = Config("alembic.ini")
    config.attributes["connection"] = connection
    command.upgrade(config, "head")
engine.dispose()
"""
SMOKE = """import json, os, urllib.request
with urllib.request.urlopen("http://pycinwa:8000/health/ready", timeout=5) as response:
    if response.headers.get("X-App-Version") != os.environ["EXPECTED_COMMIT"] or json.load(response) != {"status": "ok"}:
        raise RuntimeError("Deployed version/readiness differs from desired release")
"""


def environment_path(root: Path, environment: str) -> Path:
    if environment not in ENVIRONMENTS:
        raise ValueError("Unknown environment.")
    return root / "deploy" / "environments" / environment


def kustomization(environment: str, active: bool) -> dict:
    return {
        "apiVersion": "kustomize.config.k8s.io/v1beta1", "kind": "Kustomization",
        "namespace": f"pycinwa-{environment}",
        "resources": ["../../base"] + (["workloads.yaml"] if active else []),
    }


def container(image: str, name: str) -> dict:
    return {
        "name": name, "image": image, "imagePullPolicy": "IfNotPresent",
        "securityContext": {
            "allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
            "capabilities": {"drop": ["ALL"]},
        },
        "resources": {
            "requests": {"cpu": "100m", "memory": "128Mi"},
            "limits": {"cpu": "1", "memory": "384Mi"},
        },
        "volumeMounts": [{"name": "tmp", "mountPath": "/tmp"}],
    }


def pod_spec(containers: list[dict]) -> dict:
    return {
        "automountServiceAccountToken": False,
        "securityContext": {"runAsNonRoot": True, "runAsUser": 10001, "runAsGroup": 10001, "seccompProfile": {"type": "RuntimeDefault"}},
        "containers": containers,
        "volumes": [{"name": "tmp", "emptyDir": {"medium": "Memory", "sizeLimit": "32Mi"}}],
    }


def hook(name: str, phase: str, wave: str, spec: dict) -> dict:
    return {
        "apiVersion": "batch/v1", "kind": "Job",
        "metadata": {"name": name, "annotations": {
            "argocd.argoproj.io/hook": phase,
            "argocd.argoproj.io/sync-wave": wave,
            "argocd.argoproj.io/hook-delete-policy": "BeforeHookCreation,HookSucceeded",
        }},
        "spec": {"backoffLimit": 0, "activeDeadlineSeconds": 180, "template": {"spec": {**spec, "restartPolicy": "Never"}}},
    }


def workloads(release: dict) -> list[dict]:
    image = release["image_reference"]
    migrate = container(image, "migrate")
    migrate.update({
        "command": ["python", "-c", MIGRATION],
        "envFrom": [{"secretRef": {"name": "pycinwa-runtime"}}],
        "env": [{"name": "MIGRATION_HASHES", "value": json.dumps(release["schema"]["migrations_sha256"], sort_keys=True)}],
    })
    app = container(image, "app")
    app.update({
        "ports": [{"containerPort": 8000}],
        "envFrom": [{"secretRef": {"name": "pycinwa-runtime"}}],
        "env": [{"name": "SESSION_COOKIE_SECURE", "value": "false"}],
        "readinessProbe": {"httpGet": {"path": "/health/ready", "port": 8000}, "periodSeconds": 5},
        "livenessProbe": {"httpGet": {"path": "/health/live", "port": 8000}, "periodSeconds": 10},
        "startupProbe": {"httpGet": {"path": "/health/live", "port": 8000}, "periodSeconds": 3, "failureThreshold": 40},
    })
    worker = container(image, "worker")
    worker.update({
        "command": ["python", "-m", "pycinwa.worker"],
        "env": [{
            "name": "DATABASE_URL",
            "valueFrom": {
                "secretKeyRef": {"name": "pycinwa-runtime", "key": "DATABASE_URL"},
            },
        }],
    })
    smoke = container(image, "verify")
    smoke.update({"command": ["python", "-c", SMOKE], "env": [{"name": "EXPECTED_COMMIT", "value": release["commit"]}]})
    return [
        hook("pycinwa-migrate", "Sync", "0", pod_spec([migrate])),
        {
            "apiVersion": "v1", "kind": "Service",
            "metadata": {"name": "pycinwa", "annotations": {"argocd.argoproj.io/sync-wave": "1"}},
            "spec": {"selector": {"app": "pycinwa"}, "ports": [{"port": 8000, "targetPort": 8000}]},
        },
        {
            "apiVersion": "apps/v1", "kind": "Deployment",
            "metadata": {"name": "pycinwa", "annotations": {"argocd.argoproj.io/sync-wave": "1"}},
            "spec": {
                "replicas": 1, "revisionHistoryLimit": 2, "progressDeadlineSeconds": 180,
                "strategy": {"type": "RollingUpdate", "rollingUpdate": {"maxUnavailable": 0, "maxSurge": 1}},
                "selector": {"matchLabels": {"app": "pycinwa"}},
                "template": {
                    "metadata": {"labels": {"app": "pycinwa"}, "annotations": {"pycinwa/source-commit": release["commit"]}},
                    "spec": pod_spec([app]),
                },
            },
        },
        {
            "apiVersion": "apps/v1", "kind": "Deployment",
            "metadata": {"name": "pycinwa-worker", "annotations": {"argocd.argoproj.io/sync-wave": "1"}},
            "spec": {
                "replicas": 1, "revisionHistoryLimit": 2, "progressDeadlineSeconds": 180,
                "strategy": {"type": "RollingUpdate", "rollingUpdate": {"maxUnavailable": 0, "maxSurge": 1}},
                "selector": {"matchLabels": {"app": "pycinwa-worker"}},
                "template": {
                    "metadata": {"labels": {"app": "pycinwa-worker"}, "annotations": {"pycinwa/source-commit": release["commit"]}},
                    "spec": pod_spec([worker]),
                },
            },
        },
        hook("pycinwa-verify", "PostSync", "2", pod_spec([smoke])),
    ]


def validate_release(release: dict) -> None:
    if release.get("status") != "published" or release.get("schema") != schema_contract():
        raise ValueError("Published P6 release with the locally approved migration contract is required.")
    if release["schema"]["revision"] != "0003":
        raise ValueError("Only schema 0003 is currently supported by the deployment contract.")
    reference = release.get("image_reference")
    if not isinstance(reference, str) or not re.fullmatch(r"ghcr\.io/galj03/devops@sha256:[0-9a-f]{64}", reference):
        raise ValueError("Release must belong to the configured GHCR repository.")
    if release.get("schema_version") != 1 or not re.fullmatch(r"[0-9a-f]{40}", release.get("commit", "")):
        raise ValueError("A full tested commit is required.")


def load_artifact(directory: Path) -> dict:
    release = object_value(read_json(directory / "release.json"))
    validate_release(release)
    rebuilt = release_manifest(
        directory, release["commit"], release["image_id"], release["run_url"],
        release["image_reference"].split("@", 1)[0],
    )
    if release != rebuilt:
        raise ValueError("P6 release.json differs from its fully revalidated artifact.")
    return release


def check_environment(root: Path, environment: str) -> dict | None:
    directory = environment_path(root, environment)
    state_path = directory / "desired.json"
    active = state_path.exists()
    if yaml.safe_load((directory / "kustomization.yaml").read_text(encoding="utf-8")) != kustomization(environment, active):
        raise ValueError("Kustomization differs from the declared environment state.")
    output = directory / "workloads.yaml"
    if not active:
        if output.exists():
            raise ValueError("Untracked workload without a desired release.")
        return None
    state = object_value(read_json(state_path))
    if set(state) != {"schema_version", "release", "previous"} or state["schema_version"] != 1:
        raise ValueError("Unsupported desired-state format.")
    validate_release(object_value(state["release"]))
    if state["previous"] is not None:
        validate_release(object_value(state["previous"]))
    if list(yaml.safe_load_all(output.read_text(encoding="utf-8"))) != workloads(state["release"]):
        raise ValueError("Workloads differ from the validated desired release; do not hand-edit them.")
    return state


def promote(root: Path, environment: str, artifact: Path, rollback: bool = False, confirm_production: bool = False) -> dict:
    current = check_environment(root, environment)
    release = load_artifact(artifact)
    if environment == "production" and not confirm_production:
        raise ValueError("Production requires explicit --confirm-production.")
    if current and current["release"] == release:
        raise ValueError("The release is already desired; no state transition was made.")
    if rollback:
        if not current or current["previous"] != release:
            raise ValueError("Rollback must select the recorded previous compatible release.")
    elif environment == "production":
        staging = check_environment(root, "staging")
        if not staging or staging["release"] != release:
            raise ValueError("Production can only promote the exact staging release.")
    if current and current["release"]["schema"] != release["schema"]:
        raise ValueError("Schema change requires a separately approved migration/recovery procedure.")
    state = {"schema_version": 1, "release": release, "previous": current["release"] if current else None}
    directory = environment_path(root, environment)
    (directory / "workloads.yaml").write_text(yaml.safe_dump_all(workloads(release), sort_keys=False), encoding="utf-8")
    (directory / "kustomization.yaml").write_text(yaml.safe_dump(kustomization(environment, True), sort_keys=False), encoding="utf-8")
    write_json(directory / "desired.json", state)
    return state


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check")
    promotion = commands.add_parser("promote")
    promotion.add_argument("environment", choices=ENVIRONMENTS)
    promotion.add_argument("artifact", type=Path)
    promotion.add_argument("--rollback", action="store_true")
    promotion.add_argument("--confirm-production", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "check":
            for environment in ENVIRONMENTS:
                state = check_environment(ROOT, environment)
                print(f"{environment}: " + (state["release"]["image_reference"] if state else "inactive; no release fabricated"))
        else:
            state = promote(ROOT, args.environment, args.artifact, args.rollback, args.confirm_production)
            print(f"Desired {args.environment}: {state['release']['image_reference']}. Review, commit and push all environment files; no cluster was contacted.")
    except (ValueError, KeyError, TypeError, OSError, ElementTree.ParseError, yaml.YAMLError) as exc:
        parser.exit(1, f"P7 rejected: {exc}\n")


if __name__ == "__main__":
    main()
