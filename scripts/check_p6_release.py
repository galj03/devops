"""Fail closed on P6 scan evidence and bind tested image, commit, SBOM and registry digest."""

import argparse
import ast
import hashlib
import json
import re
from pathlib import Path
from xml.etree import ElementTree

from scripts.check_p5_report import check_report

TRIVY_VERSION = "0.76.2"
SEVERITIES = {"UNKNOWN", "LOW", "MEDIUM", "HIGH", "CRITICAL"}
BLOCKING = {"HIGH", "CRITICAL"}
DIGEST = r"sha256:[0-9a-f]{64}"
SLO_POLICY = Path(__file__).resolve().parents[1] / "policy" / "slo.json"
EVIDENCE = (
    "offline/unit.xml", "integration/integration.xml", "system.xml",
    "load/load.xml", "load/summary.json",
    "source/source-vulnerabilities.json", "source/source-secrets.json",
    "image-inspect.json", "image-vulnerabilities.json", "sbom.cdx.json",
)


def schema_contract() -> dict:
    directory = Path(__file__).resolve().parents[1] / "migrations" / "versions"
    revisions = {}
    hashes = {}
    for path in sorted(directory.glob("*.py")):
        assignments = {
            node.targets[0].id: ast.literal_eval(node.value)
            for node in ast.parse(path.read_text(encoding="utf-8")).body
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id in {"revision", "down_revision"}
        }
        revision = assignments["revision"]
        if not isinstance(revision, str) or revision in revisions:
            raise ValueError("Invalid or duplicate migration revision.")
        revisions[revision] = assignments["down_revision"]
        hashes[path.name] = hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    heads = set(revisions) - set(revisions.values())
    if len(heads) != 1:
        raise ValueError("A single migration head is required.")
    return {"revision": heads.pop(), "migrations_sha256": hashes}


def object_value(value: object) -> dict:
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object in evidence.")
    return value


def object_list(value: object) -> list[dict]:
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise ValueError("Expected a JSON object list in evidence.")
    return value


def read_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: dict | list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def scan_results(report: dict, artifact_type: str) -> list[dict]:
    if report.get("SchemaVersion") != 2 or report.get("ArtifactType") != artifact_type or object_value(report.get("Trivy")).get("Version") != TRIVY_VERSION:
        raise ValueError(f"Expected Trivy {TRIVY_VERSION} schema 2 report with artifact type {artifact_type!r}.")
    return object_list(report.get("Results", []))


def check_vulnerabilities(report: dict, artifact_type: str) -> None:
    results = scan_results(report, artifact_type)
    required = {"lang-pkgs", "os-pkgs"} if artifact_type == "container_image" else {"lang-pkgs"}
    inventoried = {result.get("Class") for result in results if object_list(result.get("Packages", []))}
    if not required.issubset(inventoried):
        raise ValueError("Incomplete package inventory in vulnerability report.")
    runtime = [
        result for result in results if result.get("Class") == "lang-pkgs" and (artifact_type == "container_image" or result.get("Target") == "requirements.txt")
    ]
    names = {package.get("Name", "").lower() for result in runtime for package in object_list(result.get("Packages", []))}
    if not {"flask", "sqlalchemy"}.issubset(names):
        raise ValueError("Runtime Python dependencies were not inventoried.")
    for result in results:
        if result.get("ExperimentalModifiedFindings"):
            raise ValueError("Suppressed findings are not permitted.")
        for finding in object_list(result.get("Vulnerabilities", [])):
            severity = finding.get("Severity")
            if severity not in SEVERITIES:
                raise ValueError("Missing or invalid vulnerability severity.")
            if severity in BLOCKING:
                raise ValueError("HIGH/CRITICAL vulnerability blocks release, even without a fix.")


def check_source(vulnerabilities: Path, secrets: Path, summary: Path) -> None:
    report = object_value(read_json(secrets))
    results = scan_results(report, "repository")
    if any(result.get("Class") not in {"secret", "lang-pkgs"} or "Vulnerabilities" in result for result in results):
        raise ValueError("Secret evidence contains results from a different scanner.")
    findings = [
        finding for result in results
        for finding in object_list(result.get("Secrets", []))
    ]
    # Never copy matched values, code excerpts or raw scanner objects into CI artifacts.
    write_json(summary, {"scanner_version": TRIVY_VERSION, "finding_count": len(findings)})
    if findings:
        raise ValueError(f"Secret scan rejected: {len(findings)} finding(s); raw values were not published.")
    check_vulnerabilities(object_value(read_json(vulnerabilities)), "repository")


def check_sbom(path: Path, image: str) -> None:
    bom = object_value(read_json(path))
    if bom.get("bomFormat") != "CycloneDX" or not isinstance(bom.get("specVersion"), str):
        raise ValueError("Missing CycloneDX SBOM.")
    component = object_value(object_value(bom.get("metadata")).get("component"))
    properties = object_list(component.get("properties", []))
    if component.get("type") != "container" or not any(
        prop.get("name", "").endswith(":ImageID") and prop.get("value") == image for prop in properties
    ):
        raise ValueError("SBOM does not identify the tested container image.")
    names = {item.get("name", "").lower() for item in object_list(bom.get("components"))}
    if not {"flask", "sqlalchemy"}.issubset(names):
        raise ValueError("SBOM is missing runtime Python components.")


def check_image(report_path: Path, sbom_path: Path, image: str) -> None:
    report = object_value(read_json(report_path))
    check_vulnerabilities(report, "container_image")
    if object_value(report.get("Metadata")).get("ImageID") != image:
        raise ValueError("Vulnerability report does not identify the tested image.")
    check_sbom(sbom_path, image)


def registry_reference(directory: Path, repository: str, image: str) -> str:
    if not re.fullmatch(r"ghcr\.io/[a-z0-9._-]+/[a-z0-9._-]+", repository):
        raise ValueError("Expected a lower-case GHCR repository.")
    digests = read_json(directory / "published-digests.json")
    if not isinstance(digests, list) or not all(isinstance(item, str) for item in digests):
        raise ValueError("Missing published registry digests.")
    references = [item for item in digests if re.fullmatch(re.escape(repository) + "@" + DIGEST, item)]
    if len(references) != 1:
        raise ValueError("Expected exactly one published digest for this repository.")
    manifest_path = directory / "registry-manifest.json"
    manifest = object_value(read_json(manifest_path))
    if manifest.get("schemaVersion") != 2 or object_value(manifest.get("config")).get("digest") != image:
        raise ValueError("Published registry manifest does not contain the tested image configuration.")
    # imagetools --raw adds a terminal newline; the registry digest covers the original bytes.
    raw = manifest_path.read_bytes()
    expected = references[0].split("@", 1)[1]
    if not any("sha256:" + hashlib.sha256(data).hexdigest() == expected for data in (raw, raw.removesuffix(b"\n"))):
        raise ValueError("Published registry manifest bytes do not match its digest.")
    return references[0]


def check_load_summary(path: Path) -> None:
    """Fail closed unless the recorded load run met the committed SLO policy in every phase."""
    summary = object_value(read_json(path))
    policy = object_value(read_json(SLO_POLICY))
    if summary.get("policy") != policy:
        raise ValueError("Load summary was produced under a different SLO policy than the committed one.")
    phases = object_value(summary.get("phases"))
    if set(phases) != {"baseline", "peak", "fault", "recovery"}:
        raise ValueError("Load summary must contain exactly the baseline, peak, fault and recovery phases.")
    for name, phase in phases.items():
        for group in ("watchlist", "search"):
            objective = object_value(object_value(policy["slis"]).get(group))
            for side in ("client", "server"):
                data = object_value(object_value(phase.get(side)).get(group))
                availability, p95 = data.get("availability"), data.get("p95_seconds")
                if not isinstance(availability, (int, float)) or not isinstance(p95, (int, float)):
                    raise ValueError(f"Load {name}/{group}/{side}: missing SLI data.")
                if availability < objective["availability_objective"] or p95 > objective["latency_p95_objective_seconds"]:
                    raise ValueError(f"Load {name}/{group}/{side}: objective missed.")
    fetches = object_value(object_value(phases["fault"]).get("external_fetches"))
    if not fetches.get("error", 0) > 0 or not object_value(object_value(phases["recovery"]).get("external_fetches")).get("success", 0) > 0:
        raise ValueError("Load summary lacks the controlled outage and the recovery.")
    if summary.get("firing_after_recovery") != []:
        raise ValueError("Alerts were still firing after recovery.")


def release_manifest(directory: Path, commit: str, image: str, run_url: str, repository: str | None = None) -> dict:
    if not re.fullmatch(r"[0-9a-f]{40}", commit) or not re.fullmatch(DIGEST, image):
        raise ValueError("A full source commit and immutable local image ID are required.")
    if not re.fullmatch(r"https://github\.com/[^/]+/[^/]+/actions/runs/[0-9]+", run_url):
        raise ValueError("A GitHub Actions run URL is required.")
    inspections = object_list(read_json(directory / "image-inspect.json"))
    if len(inspections) != 1 or inspections[0].get("Id") != image:
        raise ValueError("Image inspection does not identify the tested image.")
    config = object_value(inspections[0].get("Config"))
    if object_value(config.get("Labels")).get("org.opencontainers.image.revision") != commit or f"APP_VERSION={commit}" not in config.get("Env", []):
        raise ValueError("Image revision label and runtime version must match the source commit.")
    for category, relative in (
        ("unit", "offline/unit.xml"), ("integration", "integration/integration.xml"), ("system", "system.xml"),
        ("load", "load/load.xml"),
    ):
        check_report(directory / relative, category)
    check_load_summary(directory / "load/summary.json")
    for report in ("system.xml", "load/load.xml"):
        properties = ElementTree.parse(directory / report).findall(".//testsuite/properties/property")
        for key, value in (("p6_image_id", image), ("p6_commit", commit)):
            if [prop.get("value") for prop in properties if prop.get("name") == key] != [value]:
                raise ValueError(f"{report} must identify the tested candidate and commit exactly once.")
    check_vulnerabilities(object_value(read_json(directory / "source/source-vulnerabilities.json")), "repository")
    secrets = object_value(read_json(directory / "source/source-secrets.json"))
    if secrets.get("scanner_version") != TRIVY_VERSION or type(secrets.get("finding_count")) is not int or secrets["finding_count"] != 0:
        raise ValueError("Missing successful secret scan.")
    check_image(directory / "image-vulnerabilities.json", directory / "sbom.cdx.json", image)
    reference = registry_reference(directory, repository, image) if repository is not None else None
    files = EVIDENCE + (("published-digests.json", "registry-manifest.json") if reference else ())
    return {
        "schema_version": 1, "commit": commit, "image_id": image, "image_reference": reference,
        "status": "published" if reference else "tested-not-published", "run_url": run_url,
        "scanner_version": TRIVY_VERSION,
        "policy": {"blocking_severities": sorted(BLOCKING), "ignore_unfixed": False, "exceptions": []},
        "acceptance": {"unit": 9, "integration": 8, "system": 7, "load": 10},
        "schema": schema_contract(),
        "evidence_sha256": {name: hashlib.sha256((directory / name).read_bytes()).hexdigest() for name in files},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    source = commands.add_parser("source")
    source.add_argument("vulnerabilities", type=Path)
    source.add_argument("secrets", type=Path)
    source.add_argument("summary", type=Path)
    image = commands.add_parser("image")
    image.add_argument("report", type=Path)
    image.add_argument("sbom", type=Path)
    image.add_argument("--image", required=True)
    manifest = commands.add_parser("manifest")
    manifest.add_argument("directory", type=Path)
    for name in ("commit", "image", "run-url", "output"):
        manifest.add_argument("--" + name, required=True, type=Path if name == "output" else str)
    manifest.add_argument("--repository")
    args = parser.parse_args()
    try:
        if args.command == "source":
            check_source(args.vulnerabilities, args.secrets, args.summary)
            print("Source gate passed: runtime dependencies inventoried; no HIGH/CRITICAL findings or secrets.")
        elif args.command == "image":
            check_image(args.report, args.sbom, args.image)
            print("Image gate passed: matching inventory/SBOM; no HIGH/CRITICAL findings.")
        else:
            result = release_manifest(args.directory, args.commit, args.image, args.run_url, args.repository)
            write_json(args.output, result)
            print(f"P6 evidence accepted: {result['status']}.")
    except (ValueError, OSError, ElementTree.ParseError) as exc:
        parser.exit(1, f"P6 evidence rejected: {exc}\n")


if __name__ == "__main__":
    main()
