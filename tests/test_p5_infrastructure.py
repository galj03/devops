from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy.exc import OperationalError

from scripts.check_p5_report import check_report


def test_liveness_is_independent_of_database_and_login(web, sign_in):
    app, client, store = web
    sign_in(client)
    with patch("pycinwa.auth.transaction", side_effect=AssertionError("Health must not load a user")):
        response = client.get("/health/live")
    assert response.status_code == 200 and response.json == {"status": "ok"}
    app.extensions["database"].connect.assert_not_called()


def test_readiness_checks_schema_and_returns_no_connection_details(web):
    app, client, store = web
    app.extensions["database"].connect.return_value = MagicMock()
    connection = app.extensions["database"].connect.return_value.__enter__.return_value
    connection.scalar.return_value = "0002"
    assert client.get("/health/ready").json == {"status": "ok"}
    connection.scalar.return_value = "0001"
    assert client.get("/health/ready").status_code == 503
    app.extensions["database"].connect.side_effect = OperationalError("private-url", {}, Exception("secret"))
    response = client.get("/health/ready")
    assert response.status_code == 503 and response.json == {"status": "unavailable"}
    assert b"secret" not in response.data and b"private-url" not in response.data


def test_version_is_present_on_success_and_failure(web):
    app, client, store = web
    app.config["APP_VERSION"] = "synthetic-commit"
    for path in ("/health/live", "/not-found"):
        assert client.get(path).headers["X-App-Version"] == "synthetic-commit"


def report_xml(count=9, prefix="u", child=""):
    return "<testsuites><testsuite>" + "".join(
        f'<testcase name="test_{prefix}{number}_case">{child}</testcase>'
        for number in range(1, count + 1)
    ) + "</testsuite></testsuites>"


def test_report_gate_accepts_exact_category_counts(tmp_path):
    report = tmp_path / "report.xml"
    for category, prefix, count in (("unit", "u", 9), ("integration", "i", 8), ("system", "s", 7)):
        report.write_text(report_xml(count, prefix), encoding="utf-8")
        assert f"{count}/{count} passed" in check_report(report, category)


@pytest.mark.parametrize("body", [
    report_xml(0), report_xml(8), report_xml(10), report_xml(prefix="i"),
    report_xml(child="<skipped/>"), report_xml(child="<failure/>"), report_xml(child="<error/>"),
    report_xml().replace("test_u9_", "test_u8_"),
    report_xml().replace("</testsuite>", '<testcase name="unexpected"/></testsuite>'),
])
def test_report_gate_rejects_incomplete_or_unsuccessful_results(tmp_path, body):
    report = tmp_path / "report.xml"
    report.write_text(body, encoding="utf-8")
    with pytest.raises(ValueError):
        check_report(report, "unit")
