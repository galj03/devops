"""Live continuity probe: seed a watchlist, then verify it from a brand new session.

Usage: python continuity.py seed|verify <base_url> <state.json> [username]
Uses only a synthetic test account; exports contain no secrets.
"""
import json
import re
import sys
import time
from datetime import datetime, timedelta

import requests
from icalendar import Calendar

PASSWORD = "synthetic-p7-test-password"
CINEMA = "1124"


def csrf(html):
    match = re.search(r'name="csrf_token" value="([^"]+)"', html)
    assert match, "no csrf token on page"
    return match.group(1)


def sign_in(base, username, register):
    session = requests.Session()
    if register:
        page = session.get(base + "/auth/register", timeout=10)
        data = {"csrf_token": csrf(page.text), "username": username, "password": PASSWORD, "confirmation": PASSWORD}
        response = session.post(base + "/auth/register", data=data, timeout=10)
        if "/watchlist" in response.url:
            return session
        print("registration did not auto-login (account may exist); trying login")
    page = session.get(base + "/auth/login", timeout=10)
    data = {"csrf_token": csrf(page.text), "username": username, "password": PASSWORD}
    response = session.post(base + "/auth/login", data=data, timeout=10)
    assert response.status_code == 200 and "Invalid username or password" not in response.text, "login failed"
    return session


def export_events(base, session):
    page = session.get(base + "/watchlist/", timeout=10)
    response = session.post(base + "/watchlist/export", data={"csrf_token": csrf(page.text)}, timeout=10)
    assert response.status_code == 200 and response.headers["Content-Type"].startswith("text/calendar"), response.status_code
    events = Calendar.from_ical(response.content).walk("VEVENT")
    return sorted((str(e["UID"]), str(e["SUMMARY"]), e.decoded("DTSTART").isoformat(), e.decoded("DTEND").isoformat()) for e in events)


def find_screening(base, session):
    for offset in (1, 2, 3):
        day = (datetime.utcnow() + timedelta(days=offset)).date().isoformat()
        url = f"{base}/main/?date={day}&cinemas={CINEMA}"
        for _ in range(30):
            html = session.get(url, timeout=15).text
            match = re.search(r'action="([^"]*/api/add-to-watchlist/\d+)"', html)
            if match:
                return url, match.group(1)
            time.sleep(3)
    raise SystemExit("no screening became available (cinema API unreachable from the cluster?)")


def main():
    mode, base, state_path = sys.argv[1:4]
    username = sys.argv[4] if len(sys.argv) > 4 else "P7User"
    if mode == "seed":
        session = sign_in(base, username, register=True)
        url, action = find_screening(base, session)
        page = session.get(url, timeout=15)
        session.post(base + action if action.startswith("/") else action, data={"csrf_token": csrf(page.text), "next": ""}, timeout=15)
        events = export_events(base, session)
        assert len(events) == 1, events
        json.dump({"username": username, "events": events}, open(state_path, "w"), indent=2)
        print("SEEDED", json.dumps(events))
    else:
        saved = json.load(open(state_path))
        session = sign_in(base, saved["username"], register=False)
        events = export_events(base, session)
        expected = [tuple(e) for e in saved["events"]]
        print("EXPECTED", json.dumps(expected))
        print("ACTUAL  ", json.dumps(events))
        if events != expected:
            raise SystemExit("MISMATCH: saved watchlist/ICS changed")
        print("CONTINUITY OK: same account, same watchlist entry and ICS (UID/start/end) from a fresh session")


if __name__ == "__main__":
    main()
