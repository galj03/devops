import hashlib
import json
from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml

from scripts.check_p6_release import (
    EVIDENCE, TRIVY_VERSION, check_image, check_source, check_vulnerabilities, main,
    registry_reference, release_manifest, write_json,
)
from tests.acceptance.system import conftest as system_fixtures
from tests.acceptance.system import test_system as system_cases

COMMIT = "a" * 40
IMAGE = "sha256:" + "b" * 64
REPOSITORY = "ghcr.io/galj03/devops"
RUN_URL = "https://github.com/galj03/devops/actions/runs/123"
ROOT = Path(__file__).resolve().parents[1]


def scan(artifact_type="repository", findings=None):
    results = [{
        "Target": "requirements.txt", "Class": "lang-pkgs",
        "Packages": [{"Name": "Flask"}, {"Name": "SQLAlchemy"}],
        "Vulnerabilities": [] if findings is None else findings,
    }]
    if artifact_type == "container_image":
        results.append({"Target": "debian", "Class": "os-pkgs", "Packages": [{"Name": "libc6"}]})
    return {
        "SchemaVersion": 2, "ArtifactType": artifact_type, "Trivy": {"Version": TRIVY_VERSION},
        "Metadata": {"ImageID": IMAGE}, "Results": results,
    }


def acceptance_xml(prefix, count, properties=""):
    return "<testsuites><testsuite><properties>" + properties + "</properties>" + "".join(
        f'<testcase name="test_{prefix}{number}_case"/>' for number in range(1, count + 1)
    ) + "</testsuite></testsuites>"


def load_summary():
    policy = json.loads((ROOT / "policy/slo.json").read_text(encoding="utf-8"))
    sli = {"requests": 100, "eligible": 100, "availability": 1.0, "p95_seconds": 0.05}
    phase = {"client": {"watchlist": sli, "search": sli}, "server": {"watchlist": sli, "search": sli},
             "external_fetches": {"success": 5.0, "error": 0.0}}
    phases = {name: json.loads(json.dumps(phase)) for name in ("baseline", "peak", "fault", "recovery")}
    phases["fault"]["external_fetches"] = {"success": 0.0, "error": 9.0}
    return {"policy": policy, "phases": phases, "firing_after_recovery": []}


@pytest.fixture
def evidence(tmp_path):
    write_json(tmp_path / "source/source-vulnerabilities.json", scan())
    write_json(tmp_path / "source/source-secrets.json", {"scanner_version": TRIVY_VERSION, "finding_count": 0})
    write_json(tmp_path / "image-vulnerabilities.json", scan("container_image"))
    write_json(tmp_path / "image-inspect.json", [{
        "Id": IMAGE, "Config": {
            "Labels": {"org.opencontainers.image.revision": COMMIT}, "Env": [f"APP_VERSION={COMMIT}"],
        },
    }])
    write_json(tmp_path / "sbom.cdx.json", {
        "bomFormat": "CycloneDX", "specVersion": "1.6",
        "metadata": {"component": {"type": "container", "properties": [
            {"name": "aquasecurity:trivy:ImageID", "value": IMAGE},
        ]}},
        "components": [{"name": "Flask"}, {"name": "sqlalchemy"}],
    })
    for relative, prefix, count in (
        ("offline/unit.xml", "u", 9), ("integration/integration.xml", "i", 8), ("system.xml", "s", 7), ("load/load.xml", "l", 10),
    ):
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        properties = f'<property name="p6_image_id" value="{IMAGE}"/><property name="p6_commit" value="{COMMIT}"/>'
        path.write_text(acceptance_xml(prefix, count, properties if prefix in "sl" else ""), encoding="utf-8")
    write_json(tmp_path / "load/summary.json", load_summary())
    return tmp_path


@pytest.mark.parametrize("severity", ["UNKNOWN", "LOW", "MEDIUM"])
def test_lower_severities_do_not_block(severity):
    check_vulnerabilities(scan(findings=[{"Severity": severity}]), "repository")


@pytest.mark.parametrize("severity", ["HIGH", "CRITICAL"])
@pytest.mark.parametrize("fixed_version", ["", "2.0"])
def test_high_critical_block_even_without_a_fix(severity, fixed_version):
    with pytest.raises(ValueError, match="even without a fix"):
        check_vulnerabilities(scan(findings=[{"Severity": severity, "FixedVersion": fixed_version}]), "repository")


@pytest.mark.parametrize("change", [
    {"SchemaVersion": 1}, {"Trivy": {}}, {"ArtifactType": "filesystem"}, {"ArtifactType": "container_image"}, {"Results": []},
    {"Results": None}, {"Results": [{}]}, {"Results": [{"Packages": "invalid"}]},
])
def test_invalid_or_empty_scan_is_not_a_success(change):
    report = scan()
    report.update(change)
    with pytest.raises(ValueError):
        check_vulnerabilities(report, "repository")


def test_missing_severity_and_suppressed_findings_fail():
    for report in (scan(findings=[{}]), scan(findings=[{"Severity": "invalid"}])):
        with pytest.raises(ValueError, match="severity"):
            check_vulnerabilities(report, "repository")
    report = scan()
    report["Results"][0]["ExperimentalModifiedFindings"] = [{"Status": "ignored"}]
    with pytest.raises(ValueError, match="Suppressed"):
        check_vulnerabilities(report, "repository")


@pytest.mark.parametrize("has_secret", [False, True])
def test_secret_gate_publishes_only_count(tmp_path, has_secret):
    vulnerabilities, secrets, summary = [tmp_path / name for name in ("vulns.json", "raw.json", "safe.json")]
    write_json(vulnerabilities, scan())
    report = scan()
    report["Results"][0].pop("Vulnerabilities")
    if has_secret:
        report["Results"].append({"Class": "secret", "Secrets": [{"Severity": "LOW", "Match": "private-synthetic-value", "Code": "never-upload"}]})
    write_json(secrets, report)
    if has_secret:
        with pytest.raises(ValueError, match="1 finding"):
            check_source(vulnerabilities, secrets, summary)
    else:
        check_source(vulnerabilities, secrets, summary)
    assert json.loads(summary.read_text()) == {"scanner_version": TRIVY_VERSION, "finding_count": int(has_secret)}
    assert "private-synthetic-value" not in summary.read_text() and "never-upload" not in summary.read_text()


def test_vulnerability_report_cannot_substitute_for_secret_scan(tmp_path):
    report = tmp_path / "report.json"
    write_json(report, scan())
    with pytest.raises(ValueError, match="different scanner"):
        check_source(report, report, tmp_path / "summary.json")


def test_complete_candidate_is_not_mislabeled_as_published(evidence):
    result = release_manifest(evidence, COMMIT, IMAGE, RUN_URL)
    assert result["status"] == "tested-not-published" and result["image_reference"] is None
    assert result["commit"] == COMMIT and result["image_id"] == IMAGE
    assert result["acceptance"] == {"unit": 9, "integration": 8, "system": 7, "load": 10}
    assert result["policy"] == {"blocking_severities": ["CRITICAL", "HIGH"], "ignore_unfixed": False, "exceptions": []}
    assert set(result["evidence_sha256"]) == set(EVIDENCE)
    for name in EVIDENCE:
        assert result["evidence_sha256"][name] == hashlib.sha256((evidence / name).read_bytes()).hexdigest()


@pytest.mark.parametrize("missing", EVIDENCE)
def test_every_required_evidence_file_is_mandatory(evidence, missing):
    (evidence / missing).unlink()
    with pytest.raises((ValueError, OSError)):
        release_manifest(evidence, COMMIT, IMAGE, RUN_URL)


@pytest.mark.parametrize("relative,old,new", [
    ("image-inspect.json", COMMIT, "c" * 40),
    ("image-inspect.json", IMAGE, "sha256:" + "c" * 64),
    ("image-inspect.json", "APP_VERSION=", "WRONG_VERSION="),
    ("image-vulnerabilities.json", IMAGE, "sha256:" + "c" * 64),
    ("sbom.cdx.json", IMAGE, "sha256:" + "c" * 64),
    ("sbom.cdx.json", "Flask", "unknown"),
    ("sbom.cdx.json", "CycloneDX", "unknown"),
    ("source/source-secrets.json", '"finding_count": 0', '"finding_count": 1'),
    ("system.xml", IMAGE, "sha256:" + "c" * 64),
    ("system.xml", COMMIT, "c" * 40),
    ("system.xml", "p6_image_id", "missing"),
    ("system.xml", 'name="test_s7_case"', 'name="test_s6_case"'),
    ("load/load.xml", "p6_commit", "missing"),
    ("load/load.xml", 'name="test_l10_case"', 'name="test_l9_case"'),
    ("load/summary.json", '"availability": 1.0', '"availability": 0.5'),
    ("load/summary.json", '"p95_seconds": 0.05', '"p95_seconds": 1.5'),
    ("load/summary.json", '"error": 9.0', '"error": 0.0'),
    ("load/summary.json", '"firing_after_recovery": []', '"firing_after_recovery": ["TelemetryMissing"]'),
    ("load/summary.json", '"availability_objective": 0.99', '"availability_objective": 0.5'),
    ("integration/integration.xml", "/>", "><skipped/></testcase>"),
])
def test_wrong_or_unsuccessful_evidence_blocks_release(evidence, relative, old, new):
    path = evidence / relative
    path.write_text(path.read_text().replace(old, new), encoding="utf-8")
    with pytest.raises(ValueError):
        release_manifest(evidence, COMMIT, IMAGE, RUN_URL)


def published_evidence(directory, image=IMAGE):
    raw = json.dumps({"schemaVersion": 2, "config": {"digest": image}}, separators=(",", ":")).encode()
    digest = "sha256:" + hashlib.sha256(raw).hexdigest()
    (directory / "registry-manifest.json").write_bytes(raw + b"\n")
    write_json(directory / "published-digests.json", [REPOSITORY + "@" + digest])
    return REPOSITORY + "@" + digest


def test_published_manifest_binds_registry_digest_to_tested_config(evidence):
    reference = published_evidence(evidence)
    result = release_manifest(evidence, COMMIT, IMAGE, RUN_URL, REPOSITORY)
    assert result["status"] == "published" and result["image_reference"] == reference
    assert {"published-digests.json", "registry-manifest.json"}.issubset(result["evidence_sha256"])


def test_registry_rejects_rebuilt_or_different_image(evidence):
    published_evidence(evidence, "sha256:" + "c" * 64)
    with pytest.raises(ValueError, match="tested image"):
        registry_reference(evidence, REPOSITORY, IMAGE)


def test_registry_rejects_wrong_repository_duplicate_digest_and_tampered_bytes(evidence):
    reference = published_evidence(evidence)
    for references in ([], [reference, reference], [reference.replace(REPOSITORY, "ghcr.io/other/project")]):
        write_json(evidence / "published-digests.json", references)
        with pytest.raises(ValueError, match="exactly one"):
            registry_reference(evidence, REPOSITORY, IMAGE)
    published_evidence(evidence)
    path = evidence / "registry-manifest.json"
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="bytes"):
        registry_reference(evidence, REPOSITORY, IMAGE)


@pytest.mark.parametrize("commit,image,url", [
    ("short", IMAGE, RUN_URL), (COMMIT, "mutable:tag", RUN_URL), (COMMIT, IMAGE, "https://example.invalid/run"),
])
def test_manifest_requires_exact_commit_image_and_run(evidence, commit, image, url):
    with pytest.raises(ValueError):
        release_manifest(evidence, commit, image, url)


def test_image_gate_rejects_os_vulnerability(evidence):
    path = evidence / "image-vulnerabilities.json"
    report = scan("container_image")
    report["Results"][1]["Vulnerabilities"] = [{"Severity": "CRITICAL"}]
    write_json(path, report)
    with pytest.raises(ValueError, match="CRITICAL"):
        check_image(path, evidence / "sbom.cdx.json", IMAGE)


def test_cli_writes_manifest_and_returns_failure_on_invalid_evidence(evidence, monkeypatch, capsys):
    output = evidence / "candidate.json"
    arguments = ["check_p6_release", "manifest", str(evidence), "--commit", COMMIT,
                 "--image", IMAGE, "--run-url", RUN_URL, "--output", str(output)]
    monkeypatch.setattr("sys.argv", arguments)
    main()
    assert json.loads(output.read_text())["status"] == "tested-not-published"
    (evidence / "system.xml").write_text("<invalid", encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 1
    assert "P6 evidence rejected" in capsys.readouterr().err


def test_external_candidate_is_never_rebuilt_or_deleted(monkeypatch):
    monkeypatch.setenv("P5_RUN_CONTAINERS", "1")
    monkeypatch.setenv("P6_IMAGE", IMAGE)
    monkeypatch.setenv("P6_APP_VERSION", COMMIT)
    command = Mock(return_value=b"")
    properties = Mock()
    monkeypatch.setattr(system_fixtures, "run_command", command)
    generator = system_fixtures.images.__wrapped__(properties)
    versions = next(generator)
    assert versions["current"] == IMAGE
    stack = system_fixtures.Stack(versions, Path("unused.env"))
    assert stack.env["P5_IMAGE"] == IMAGE
    with pytest.raises(StopIteration):
        next(generator)
    calls = [call.args[0] for call in command.call_args_list]
    assert len(calls) == 2 and calls[0][:2] == ["docker", "build"] and calls[1][:3] == ["docker", "image", "rm"]
    assert all(IMAGE not in call for call in calls)
    properties.assert_any_call("p6_image_id", IMAGE)
    properties.assert_any_call("p6_commit", COMMIT)


def test_invalid_external_candidate_fails_before_any_command(monkeypatch):
    monkeypatch.setenv("P5_RUN_CONTAINERS", "1")
    monkeypatch.setenv("P6_IMAGE", "mutable:tag")
    monkeypatch.setenv("P6_APP_VERSION", COMMIT)
    command = Mock(side_effect=AssertionError("Must not run commands"))
    monkeypatch.setattr(system_fixtures, "run_command", command)
    with pytest.raises(pytest.fail.Exception, match="immutable"):
        next(system_fixtures.images.__wrapped__(Mock()))
    command.assert_not_called()


@pytest.mark.parametrize("candidate", [False, True])
def test_rollback_version_expectations_work_in_standalone_and_candidate_modes(monkeypatch, candidate):
    monkeypatch.setenv("P6_IMAGE", IMAGE if candidate else "")
    monkeypatch.setenv("P6_APP_VERSION", COMMIT if candidate else "")
    stack = Mock(images={"previous": "old-image", "current": IMAGE}, env={}, url="https://unused.invalid")
    for helper in ("register", "save_movie", "assert_saved_calendar"):
        monkeypatch.setattr(system_cases, helper, Mock(return_value="unchanged-uid"))

    def health(*args, **kwargs):
        version = COMMIT if candidate else "p5-current"
        return Mock(headers={"X-App-Version": version if stack.env["P5_IMAGE"] == IMAGE else "p5-previous"})

    monkeypatch.setattr(system_cases.requests, "get", health)
    system_cases.test_s6_compatible_packaged_release_and_rollback(Mock(), stack)
    assert stack.env["P5_IMAGE"] == "old-image"
    assert stack.start_app.call_count == (3 if candidate else 2)


def test_workflow_runs_container_checks_on_pr_and_gates_manual_runs_and_publication():
    workflow = yaml.load((ROOT / ".github/workflows/ci.yaml").read_text(), Loader=yaml.BaseLoader)
    inputs = workflow["on"]["workflow_dispatch"]["inputs"]
    assert inputs["run_container_checks"]["default"] == inputs["publish_release"]["default"] == "false"
    jobs = workflow["jobs"]
    expected_condition = "github.event_name == 'pull_request' || (github.event_name == 'workflow_dispatch' && inputs.run_container_checks)"
    assert jobs["integration"]["if"] == expected_condition
    assert jobs["system"]["if"] == expected_condition
    first_round = ["unit", "worker-unit", "lint", "offline-regression", "source-security"]
    assert jobs["build-image"]["needs"] == first_round + ["observability-check"]
    assert "needs" not in jobs["observability-check"]
    assert jobs["load-test"]["needs"] == "build-image" and jobs["load-test"]["if"] == expected_condition
    assert jobs["load-test"]["env"]["P9_RUN_LOAD"] == "1"
    worker_unit = next(step for step in jobs["worker-unit"]["steps"] if step.get("name") == "Worker unit tests")
    assert "tests/test_worker.py" in worker_unit["run"]
    assert "needs" not in jobs["worker-unit"]
    assert jobs["image-security"]["needs"] == "build-image"
    assert jobs["integration"]["needs"] == "build-image"
    assert jobs["system"]["needs"] == ["integration", "image-security", "opentofu-check", "load-test"]
    assert jobs["opentofu-check"]["needs"] == "build-image"
    assert jobs["opentofu-check"]["if"] == expected_condition
    worker_step = next(
        step for step in jobs["integration"]["steps"]
        if step.get("name") == "Worker queue, retries and lease recovery"
    )
    assert "tests/test_worker_database.py" in worker_step["run"]
    assert set(jobs["build-image"]["outputs"]) == {"source_sha", "image_id", "digest"}
    for job in first_round + ["observability-check"]:
        assert "needs" not in jobs[job]
    build = next(step for step in jobs["build-image"]["steps"] if step.get("name") == "Build and identify the release candidate")
    assert "--metadata-file reports/build-metadata.json" in build["run"]
    assert "docker save --output reports/candidate-image.tar" in build["run"]
    steps = jobs["system"]["steps"]
    checkout = next(step for step in steps if step.get("uses") == "actions/checkout@v4")
    assert checkout["with"]["persist-credentials"] == "false"
    names = [step.get("name") for step in steps]
    expected_order = [
        "Load the exact built candidate", "S1-S7 packaged browser acceptance",
        "Validate complete candidate evidence", "Publish only the tested candidate",
    ]
    assert [names.index(name) for name in expected_order] == sorted(names.index(name) for name in expected_order)
    publish = steps[names.index("Publish only the tested candidate")]
    assert publish["if"] == "inputs.publish_release" and "docker build " not in publish["run"]
    assert 'docker tag "$P6_IMAGE"' in publish["run"] and '"$IMAGE:sha-$GITHUB_SHA"' in publish["run"]
    preflight = next(step for step in jobs["unit"]["steps"] if step.get("name") == "Validate release request")
    assert "github.event.repository.default_branch" in preflight["env"]["DEFAULT_BRANCH"]
    assert '"$GITHUB_REF" != "$DEFAULT_BRANCH"' in preflight["run"] and '"$CONTAINERS" != "true"' in preflight["run"]
    assert workflow["permissions"] == {"contents": "read"}
    for job in ("unit", "worker-unit", "lint", "offline-regression", "source-security", "build-image", "image-security", "integration"):
        assert "packages" not in jobs[job].get("permissions", {})
    assert jobs["image-security"]["steps"][3]["with"]["name"] == "pycinwa-candidate-${{ github.sha }}"
    assert yaml.safe_load((ROOT / "trivy.yaml").read_text())["ignore-unfixed"] is False
    installer = yaml.load((ROOT / ".github/actions/setup-trivy/action.yaml").read_text(), Loader=yaml.BaseLoader)
    assert installer["runs"]["using"] == "composite"
    installation = installer["runs"]["steps"][0]
    assert installation["shell"] == "bash" and f"/v{TRIVY_VERSION}/" in installation["run"]
    assert "sha256sum --check" in installation["run"]


def test_python_images_use_pinned_alpine_bases():
    expected_base = (
        "FROM python:3.12.13-alpine@sha256:"
        "6d43704baacd1bfbe7c295d7f13079d5d8104ed33568873133f8fc69980419df"
    )
    for dockerfile in ("Dockerfile", "Dockerfile.p2"):
        assert (ROOT / dockerfile).read_text(encoding="utf-8").startswith(expected_base)


def test_database_images_use_pinned_postgres_19_alpine():
    expected_image = (
        "postgres:19-alpine@sha256:"
        "5486f5ec5895b1865a92723024e364ed90d09f3def5380251a0523df50608baa"
    )
    for filename in (
        "compose.yaml", "compose.p5.yaml", ".github/workflows/ci.yaml",
        "deploy/base/database.yaml",
    ):
        assert expected_image in (ROOT / filename).read_text(encoding="utf-8")


def test_p5_services_publish_dynamic_loopback_ports():
    compose = yaml.safe_load((ROOT / "compose.p5.yaml").read_text(encoding="utf-8"))
    expected_ports = {
        "app": {
            "target": 8000,
            "published": "${P5_APP_PORT:?Test app port required}",
            "host_ip": "127.0.0.1",
        },
        "api": {
            "target": 8080,
            "published": "${P5_API_PORT:?Test API port required}",
            "host_ip": "127.0.0.1",
        },
    }
    for service, port in expected_ports.items():
        assert compose["services"][service]["ports"] == [port]
    assert compose["services"]["app"]["networks"] == ["host-access", "test"]
    assert compose["services"]["api"]["networks"] == ["host-access", "test"]
    assert compose["networks"]["test"]["internal"] is True
    assert compose["networks"]["host-access"]["driver_opts"][
        "com.docker.network.bridge.enable_ip_masquerade"
    ] == "false"
