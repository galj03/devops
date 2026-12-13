import hashlib
import json
import shutil
import subprocess
from unittest.mock import Mock
from xml.etree import ElementTree

import pytest
import yaml

from scripts import p7_release
from scripts.check_p6_release import EVIDENCE, release_manifest, schema_contract, write_json
from tests.test_p6_release import COMMIT, IMAGE, REPOSITORY, ROOT, RUN_URL, evidence as p6_evidence, published_evidence

evidence = p6_evidence


@pytest.fixture
def artifact(evidence):
    published_evidence(evidence)
    write_json(evidence / "release.json", release_manifest(evidence, COMMIT, IMAGE, RUN_URL, REPOSITORY))
    return evidence


@pytest.fixture
def gitops(tmp_path):
    root = tmp_path / "gitops"
    shutil.copytree(ROOT / "deploy", root / "deploy")
    for environment in p7_release.ENVIRONMENTS:
        directory = p7_release.environment_path(root, environment)
        (directory / "kustomization.yaml").write_text(
            yaml.safe_dump(p7_release.kustomization(environment, active=False), sort_keys=False),
            encoding="utf-8",
        )
        for name in ("desired.json", "workloads.yaml"):
            (directory / name).unlink(missing_ok=True)
    return root


def second_release(artifact, tmp_path):
    directory = tmp_path / "second"
    shutil.copytree(artifact, directory)
    commit = "d" * 40
    for path in directory.rglob("*"):
        if path.is_file():
            path.write_bytes(path.read_bytes().replace(COMMIT.encode(), commit.encode()))
    # A different valid registry manifest has a different immutable digest.
    manifest_path = directory / "registry-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["annotations"] = {"release": "second"}
    write_json(manifest_path, manifest)
    digest = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    write_json(directory / "published-digests.json", [REPOSITORY + "@sha256:" + digest])
    write_json(directory / "release.json", release_manifest(directory, commit, IMAGE, RUN_URL, REPOSITORY))
    return directory


def test_initial_state_has_no_fabricated_release(gitops):
    for environment in p7_release.ENVIRONMENTS:
        assert p7_release.check_environment(gitops, environment) is None


def test_schema_contract_matches_migrations():
    contract = schema_contract()
    assert contract["revision"] == "0003"
    assert set(contract["migrations_sha256"]) == {
        "0001_initial_schema.py", "0002_auth_rate_limits.py", "0003_refresh_jobs.py",
    }
    for name, digest in contract["migrations_sha256"].items():
        raw = (ROOT / "migrations" / "versions" / name).read_bytes().replace(b"\r\n", b"\n")
        assert digest == hashlib.sha256(raw).hexdigest()


def test_promote_then_production_then_rollback_persists_git_state(gitops, artifact, tmp_path):
    first = p7_release.promote(gitops, "staging", artifact)
    assert first["previous"] is None
    assert p7_release.check_environment(gitops, "staging") == first
    production = p7_release.promote(gitops, "production", artifact, confirm_production=True)
    assert production == first
    other = second_release(artifact, tmp_path)
    second = p7_release.promote(gitops, "staging", other)
    assert second["previous"] == first["release"]
    p7_release.promote(gitops, "production", other, confirm_production=True)
    restored = p7_release.promote(gitops, "production", artifact, rollback=True, confirm_production=True)
    assert restored["release"] == first["release"]
    assert restored["previous"] == second["release"]
    assert p7_release.check_environment(gitops, "production") == restored


def test_production_requires_confirmation_and_exact_staging(gitops, artifact):
    with pytest.raises(ValueError, match="confirm-production"):
        p7_release.promote(gitops, "production", artifact)
    with pytest.raises(ValueError, match="exact staging"):
        p7_release.promote(gitops, "production", artifact, confirm_production=True)
    assert p7_release.check_environment(gitops, "production") is None


def test_duplicate_and_wrong_rollback_do_not_write(gitops, artifact):
    p7_release.promote(gitops, "staging", artifact)
    before = {p.name: p.read_bytes() for p in (gitops / "deploy/environments/staging").iterdir()}
    with pytest.raises(ValueError, match="already desired"):
        p7_release.promote(gitops, "staging", artifact)
    with pytest.raises(ValueError, match="previous"):
        p7_release.promote(gitops, "production", artifact, rollback=True, confirm_production=True)
    assert before == {p.name: p.read_bytes() for p in (gitops / "deploy/environments/staging").iterdir()}


@pytest.mark.parametrize("relative", EVIDENCE + ("registry-manifest.json", "published-digests.json"))
def test_every_original_evidence_is_revalidated(artifact, relative):
    path = artifact / relative
    path.write_bytes(path.read_bytes() + b"tampered")
    with pytest.raises((ValueError, KeyError, TypeError, ElementTree.ParseError)):
        p7_release.load_artifact(artifact)


@pytest.mark.parametrize("change", [
    {"status": "tested-not-published"}, {"schema": {"revision": "0003"}},
    {"image_reference": "ghcr.io/galj03/devops:latest"},
    {"image_reference": "ghcr.io/other/project@sha256:" + "a" * 64},
    {"commit": "short"}, {"acceptance": {"unit": 0}},
    {"evidence_sha256": {}}, {"policy": {"exceptions": ["unsafe"]}},
])
def test_tampered_release_rejected(artifact, change):
    release = json.loads((artifact / "release.json").read_text(encoding="utf-8"))
    release.update(change)
    write_json(artifact / "release.json", release)
    with pytest.raises(ValueError):
        p7_release.load_artifact(artifact)


def test_old_p6_without_schema_cannot_silently_deploy(artifact):
    release = json.loads((artifact / "release.json").read_text(encoding="utf-8"))
    del release["schema"]
    write_json(artifact / "release.json", release)
    with pytest.raises(ValueError, match="migration contract"):
        p7_release.load_artifact(artifact)


@pytest.mark.parametrize("relative", ["workloads.yaml", "kustomization.yaml", "desired.json"])
def test_manual_desired_state_drift_blocks_next_release(gitops, artifact, relative):
    p7_release.promote(gitops, "staging", artifact)
    path = gitops / "deploy/environments/staging" / relative
    path.write_text("{}\n", encoding="utf-8")
    with pytest.raises(ValueError):
        p7_release.check_environment(gitops, "staging")


def test_untracked_workload_is_not_inactive_success(gitops):
    (gitops / "deploy/environments/staging/workloads.yaml").write_text("{}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Untracked"):
        p7_release.check_environment(gitops, "staging")


def test_unknown_environment_cannot_escape_directory(gitops):
    with pytest.raises(ValueError, match="Unknown"):
        p7_release.environment_path(gitops, "..")


def test_workloads_use_same_immutable_image_and_ordered_fail_closed_hooks(artifact):
    release = p7_release.load_artifact(artifact)
    migration, service, deployment, worker_deployment, smoke = p7_release.workloads(release)
    assert migration["metadata"]["annotations"]["argocd.argoproj.io/hook"] == "Sync"
    assert migration["metadata"]["annotations"]["argocd.argoproj.io/sync-wave"] == "0"
    assert deployment["metadata"]["annotations"]["argocd.argoproj.io/sync-wave"] == "1"
    assert smoke["metadata"]["annotations"]["argocd.argoproj.io/hook"] == "PostSync"
    for resource in (migration, deployment, worker_deployment, smoke):
        spec = resource["spec"]["template"]["spec"]
        assert spec["automountServiceAccountToken"] is False
        assert spec["securityContext"]["runAsNonRoot"] is True
        assert spec["containers"][0]["image"] == release["image_reference"]
        assert spec["containers"][0]["securityContext"]["readOnlyRootFilesystem"] is True
    assert service["spec"].get("type", "ClusterIP") == "ClusterIP"
    app = deployment["spec"]["template"]["spec"]["containers"][0]
    worker = worker_deployment["spec"]["template"]["spec"]["containers"][0]
    assert app["readinessProbe"]["httpGet"]["path"] == "/health/ready"
    assert app["livenessProbe"]["httpGet"]["path"] == "/health/live"
    assert worker["command"] == ["python", "-m", "pycinwa.worker"]
    assert worker["env"][0]["name"] == "DATABASE_URL"
    assert "envFrom" not in worker
    assert worker_deployment["spec"]["replicas"] == 1
    assert migration["spec"]["backoffLimit"] == 0
    assert migration["spec"]["activeDeadlineSeconds"] == 180
    assert "ttlSecondsAfterFinished" not in smoke["spec"]


@pytest.mark.parametrize("revision", [None, "0001", "0002", "0003", "0004"])
def test_migration_runtime_holds_transaction_lock_and_rejects_future_schema(monkeypatch, revision):
    import alembic.command
    import sqlalchemy

    monkeypatch.chdir(ROOT)
    monkeypatch.setenv("MIGRATION_HASHES", json.dumps(schema_contract()["migrations_sha256"]))
    monkeypatch.setenv("DATABASE_URL", "synthetic-not-used")
    connection = Mock()
    connection.scalar.side_effect = [None] if revision is None else ["alembic_version", revision]
    engine = Mock()
    engine.begin.return_value.__enter__ = Mock(return_value=connection)
    engine.begin.return_value.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(sqlalchemy, "create_engine", Mock(return_value=engine))
    upgrade = Mock()
    monkeypatch.setattr(alembic.command, "upgrade", upgrade)
    if revision == "0004":
        with pytest.raises(RuntimeError, match="downgrade is forbidden"):
            exec(p7_release.MIGRATION, {})
        upgrade.assert_not_called()
    else:
        exec(p7_release.MIGRATION, {})
        config, target = upgrade.call_args.args
        assert target == "head" and config.attributes["connection"] is connection
    sql = [str(call.args[0]) for call in connection.execute.call_args_list]
    assert sql == ["SET LOCAL lock_timeout = '60s'", "SELECT pg_advisory_xact_lock(7007)"]


def test_migration_runtime_rejects_image_schema_tampering_before_database(monkeypatch):
    import sqlalchemy

    monkeypatch.chdir(ROOT)
    monkeypatch.setenv("MIGRATION_HASHES", "{}")
    create_engine = Mock()
    monkeypatch.setattr(sqlalchemy, "create_engine", create_engine)
    with pytest.raises(RuntimeError, match="migration files differ"):
        exec(p7_release.MIGRATION, {})
    create_engine.assert_not_called()


@pytest.mark.parametrize("version,status", [(COMMIT, "ok"), ("wrong", "ok"), (COMMIT, "unavailable")])
def test_postsync_runtime_checks_commit_and_readiness(monkeypatch, version, status):
    import urllib.request

    response = Mock()
    response.headers = {"X-App-Version": version}
    response.read.return_value = json.dumps({"status": status}).encode()
    context = Mock()
    context.__enter__ = Mock(return_value=response)
    context.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(urllib.request, "urlopen", Mock(return_value=context))
    monkeypatch.setenv("EXPECTED_COMMIT", COMMIT)
    if version == COMMIT and status == "ok":
        exec(p7_release.SMOKE, {})
    else:
        with pytest.raises(RuntimeError, match="version/readiness"):
            exec(p7_release.SMOKE, {})


def test_argocd_scope_storage_and_explicit_bootstrap():
    project, *applications = yaml.safe_load_all((ROOT / "deploy/argocd.yaml").read_text(encoding="utf-8"))
    assert project["spec"]["clusterResourceWhitelist"] == []
    assert {d["namespace"] for d in project["spec"]["destinations"]} == {"pycinwa-staging", "pycinwa-production"}
    assert all(a["spec"]["syncPolicy"]["automated"] == {"prune": True, "selfHeal": True} for a in applications)
    assert {a["spec"]["source"]["path"] for a in applications} == {"deploy/environments/" + e for e in p7_release.ENVIRONMENTS}
    bootstrap = list(yaml.safe_load_all((ROOT / "deploy/bootstrap.yaml").read_text(encoding="utf-8")))
    assert bootstrap[-1]["reclaimPolicy"] == "Retain"
    database = list(yaml.safe_load_all((ROOT / "deploy/base/database.yaml").read_text(encoding="utf-8")))
    assert database[1]["metadata"]["annotations"]["argocd.argoproj.io/sync-options"] == "Prune=false,Delete=false"
    assert database[1]["metadata"]["annotations"]["argocd.argoproj.io/sync-wave"] == database[2]["metadata"]["annotations"]["argocd.argoproj.io/sync-wave"]
    assert database[2]["spec"]["template"]["spec"]["containers"][0]["volumeMounts"][0]["mountPath"] == "/var/lib/postgresql"


@pytest.mark.parametrize("environment", p7_release.ENVIRONMENTS)
def test_actual_offline_kustomize_render_is_namespaced_and_digest_pinned(gitops, artifact, environment):
    kubectl = shutil.which("kubectl")
    if not kubectl:
        pytest.skip("kubectl is unavailable; offline Kustomize rendering was not verified.")
    p7_release.promote(gitops, "staging", artifact)
    if environment == "production":
        p7_release.promote(gitops, "production", artifact, confirm_production=True)
    result = subprocess.run(
        [kubectl, "kustomize", str(p7_release.environment_path(gitops, environment))],
        capture_output=True, text=True, check=True, timeout=30,
    )
    resources = list(yaml.safe_load_all(result.stdout))
    assert len(resources) == 8
    assert all(r["metadata"]["namespace"] == f"pycinwa-{environment}" for r in resources)
    for resource in resources:
        if resource["kind"] in {"Job", "Deployment"}:
            assert resource["spec"]["template"]["spec"]["containers"][0]["image"] == p7_release.load_artifact(artifact)["image_reference"]


def test_cli_checks_inactive_state_and_rejects_invalid_artifact(gitops, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(p7_release, "ROOT", gitops)
    monkeypatch.setattr("sys.argv", ["p7_release", "check"])
    p7_release.main()
    assert "inactive; no release fabricated" in capsys.readouterr().out
    monkeypatch.setattr("sys.argv", ["p7_release", "promote", "staging", str(tmp_path / "missing")])
    with pytest.raises(SystemExit) as exc:
        p7_release.main()
    assert exc.value.code == 1
    assert "P7 rejected:" in capsys.readouterr().err
