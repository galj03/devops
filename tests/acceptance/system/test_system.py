import os
from datetime import datetime, timezone
from pathlib import Path

import pytest
import requests
from icalendar import Calendar

pytestmark = pytest.mark.system
PASSWORD = "synthetic-p5-test-password"
SEARCH = "/main/?date=2026-11-07&cinemas=1124&title=P5+Short&max_length=90"


def register(page, stack, username="P5User"):
    page.goto(stack.url + "/auth/register")
    page.locator('[name="username"]').fill(username)
    page.locator('[name="password"]').fill(PASSWORD)
    page.locator('[name="confirmation"]').fill(PASSWORD)
    page.get_by_role("button", name="Register", exact=True).click()
    assert page.url == stack.url + "/watchlist/"


def login(page, stack, password=PASSWORD):
    page.goto(stack.url + "/auth/login")
    page.locator('[name="username"]').fill("P5User")
    page.locator('[name="password"]').fill(password)
    page.get_by_role("button", name="Sign in", exact=True).click()


def save_movie(page, stack):
    page.goto(stack.url + SEARCH)
    page.get_by_role("button", name="Add to watchlist", exact=True).click()
    page.goto(stack.url + "/watchlist/")
    assert page.locator('td[headers="title"]').all_text_contents()[0].strip() == "P5 Short Movie"


def export(page, stack):
    page.goto(stack.url + "/watchlist/")
    with page.expect_download() as download:
        page.get_by_role("button", name="Export", exact=True).click()
    result = download.value
    assert result.suggested_filename == "watchlist.ics"
    return Calendar.from_ical(Path(result.path()).read_bytes()).walk("VEVENT")


def assert_saved_calendar(page, stack):
    events = export(page, stack)
    assert len(events) == 1
    assert str(events[0]["SUMMARY"]) == "P5 Short Movie"
    assert events[0].decoded("DTSTART") == datetime(2026, 11, 7, 17, tzinfo=timezone.utc)
    assert events[0].decoded("DTEND") == datetime(2026, 11, 7, 18, 30, tzinfo=timezone.utc)
    assert str(events[0]["UID"]).endswith("@pycinwa")
    return str(events[0]["UID"])


def test_s1_search_login_watchlist_download(page, stack):
    register(page, stack)
    page.get_by_role("button", name="Sign out", exact=True).click()
    page.goto(stack.url + "/main/")
    page.locator('input[name="title"]').fill("P5 Short")
    page.locator('input[name="date"]').fill("2026-11-07")
    page.locator('input[name="max_length"]').fill("90")
    page.locator('input[name="allCinemas"]').uncheck()
    page.locator('select[name="cinemas"]').select_option("1124")
    page.get_by_role("button", name="Search", exact=True).click()
    page.locator('td[headers="title"]').first.wait_for(state="visible")
    assert page.locator('td[headers="title"]').count() == 1
    assert "P5 Short Movie" in page.locator('td[headers="title"]').inner_text()
    page.get_by_role("link", name="Sign in to save").click()
    page.locator('[name="username"]').fill("P5User")
    page.locator('[name="password"]').fill(PASSWORD)
    page.get_by_role("button", name="Sign in", exact=True).click()
    page.get_by_role("button", name="Add to watchlist", exact=True).click()
    page.get_by_role("link", name="Event planner").click()
    assert_saved_calendar(page, stack)


def test_s2_bad_add_is_unchanged_then_correctable(page, stack):
    register(page, stack)
    save_movie(page, stack)
    before = assert_saved_calendar(page, stack)
    page.goto(stack.url + SEARCH)
    form = page.locator('form[action*="/api/remove-from-watchlist/"]').first
    # A browser submits the real CSRF-protected form with an invalid screening ID.
    form.evaluate("(form) => {form.action='/main/api/add-to-watchlist/999999'; form.submit();}")
    page.wait_for_url("**/main/api/add-to-watchlist/999999")
    assert "Your watchlist is unchanged" in page.locator("main").inner_text()
    assert assert_saved_calendar(page, stack) == before
    page.goto(stack.url + SEARCH)
    page.get_by_role("button", name="Remove from watchlist", exact=True).click()
    page.get_by_role("button", name="Add to watchlist", exact=True).click()
    assert assert_saved_calendar(page, stack) == before


def test_s3_outage_saved_export_and_recovery(page, stack):
    register(page, stack)
    save_movie(page, stack)
    uid = assert_saved_calendar(page, stack)
    stack.sql("UPDATE fetch_state SET last_success_at = now() - interval '1 hour'")
    stack.mode("error")
    page.goto(stack.url + SEARCH)
    assert "Showing saved data" in page.locator("#catalog-refresh-status").inner_text()
    assert assert_saved_calendar(page, stack) == uid
    response = page.goto(stack.url + "/main/?date=2026-11-08&cinemas=1124")
    assert response.status == 200
    assert "Programme data is loading" in page.get_by_role("status").inner_text()
    stack.mode("success")
    page.goto(stack.url + SEARCH)
    page.locator("#catalog-refresh-status").wait_for(state="detached", timeout=20000)
    assert assert_saved_calendar(page, stack) == uid


def test_s4_restart_and_replacement_preserve_private_data(page, stack, browser):
    register(page, stack)
    save_movie(page, stack)
    uid = assert_saved_calendar(page, stack)
    stack.compose("restart", "app", "db")
    stack.compose("up", "--detach", "--wait", "db", "app")
    assert assert_saved_calendar(page, stack) == uid
    stack.compose("stop", "app")
    stack.compose("up", "--detach", "--force-recreate", "--wait", "db")
    stack.start_app()
    context = browser.new_context(accept_downloads=True)
    try:
        fresh = context.new_page()
        login(fresh, stack)
        assert assert_saved_calendar(fresh, stack) == uid
    finally:
        context.close()


def test_s5_backup_restore_to_separate_empty_database(page, stack, browser):
    register(page, stack)
    save_movie(page, stack)
    uid = assert_saved_calendar(page, stack)
    backup = stack.compose("exec", "-T", "db", "pg_dump", "-U", "pycinwa", "-d", "pycinwa", "--format=custom")
    assert backup.startswith(b"PGDMP")
    stack.compose("--profile", "restore", "up", "--detach", "--wait", "restored")
    stack.compose("exec", "-T", "restored", "pg_restore", "-U", "pycinwa", "-d", "restored",
                  "--no-owner", "--exit-on-error", data=backup)
    stack.env.update(P5_DB_HOST="restored", P5_DB_NAME="restored")
    stack.start_app()
    context = browser.new_context(accept_downloads=True)
    try:
        fresh = context.new_page()
        login(fresh, stack)
        assert assert_saved_calendar(fresh, stack) == uid
    finally:
        context.close()


def test_s6_compatible_packaged_release_and_rollback(page, stack):
    if os.environ.get("P6_IMAGE"):
        stack.env["P5_IMAGE"] = stack.images["previous"]
        stack.start_app()
    register(page, stack)
    save_movie(page, stack)
    uid = assert_saved_calendar(page, stack)
    for version in ("current", "previous"):
        stack.env["P5_IMAGE"] = stack.images[version]
        stack.start_app()
        response = requests.get(stack.url + "/health/ready", timeout=5)
        expected = os.environ["P6_APP_VERSION"] if version == "current" and os.environ.get("P6_IMAGE") else "p5-" + version
        assert response.headers["X-App-Version"] == expected
        assert assert_saved_calendar(page, stack) == uid


def test_s7_registration_logout_bad_login_and_new_browser(page, stack, browser):
    page.goto(stack.url + "/auth/register")
    page.locator("main form").evaluate("(form) => {form.noValidate = true;}")
    page.locator('[name="username"]').fill("ab")
    page.locator('[name="password"]').fill(PASSWORD)
    page.locator('[name="confirmation"]').fill(PASSWORD)
    page.get_by_role("button", name="Register", exact=True).click()
    assert page.url.endswith("/auth/register")
    assert "3-64" in page.locator("main").inner_text()
    register(page, stack)
    save_movie(page, stack)
    uid = assert_saved_calendar(page, stack)
    page.get_by_role("button", name="Sign out", exact=True).click()
    page.goto(stack.url + "/watchlist/")
    assert "/auth/login" in page.url
    login(page, stack, "wrong-password")
    assert "Invalid username or password" in page.locator("main").inner_text()
    context = browser.new_context(accept_downloads=True)
    try:
        fresh = context.new_page()
        login(fresh, stack)
        assert assert_saved_calendar(fresh, stack) == uid
    finally:
        context.close()
