"""Closed-loop HTTP load generator for the P9 SLO tests (standard library plus requests).

Each virtual user reuses a signed session cookie of one pre-registered account.
Registration and login are throttled to 10 attempts per client address, so the
users of a run share a handful of accounts instead of signing in again.
"""

import random
import re
import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import requests
from requests.adapters import HTTPAdapter

TIMEOUT = (3, 10)
WATCHLIST_KINDS = ("watchlist", "export")
SEARCH_KINDS = ("search", "movies")
CSRF = re.compile(r'name="csrf_token" value="([^"]+)"')
ADD_FORM = re.compile(r"/main/api/add-to-watchlist/(\d+)")


@dataclass
class Account:
    name: str
    cookies: dict
    csrf_token: str
    spare_ids: list = field(default_factory=list)


@dataclass(frozen=True)
class Sample:
    kind: str
    status: int
    seconds: float


def search_url(day: date) -> str:
    return f"/main/?date={day.isoformat()}&allCinemas=on"


def register_account(base: str, name: str, password: str) -> Account:
    session = requests.Session()
    page = session.get(base + "/auth/register", timeout=TIMEOUT)
    token = CSRF.search(page.text).group(1)
    response = session.post(base + "/auth/register", data={
        "csrf_token": token, "username": name, "password": password, "confirmation": password,
    }, allow_redirects=False, timeout=TIMEOUT)
    assert response.status_code == 302, f"Registration failed with HTTP {response.status_code}."
    watchlist = session.get(base + "/watchlist/", timeout=TIMEOUT)
    assert watchlist.status_code == 200
    return Account(name, session.cookies.get_dict(), CSRF.search(watchlist.text).group(1))


def _session(account: Account) -> requests.Session:
    session = requests.Session()
    session.mount("http://", HTTPAdapter(pool_connections=1, pool_maxsize=1))
    session.cookies.update(account.cookies)
    return session


def prime_catalog(base: str, account: Account, days: list[date], seconds: float = 90) -> None:
    """Request each day once and wait until the worker has stored every cinema."""
    session = _session(account)
    deadline = time.monotonic() + seconds
    for day in days:
        while True:
            assert time.monotonic() < deadline, f"Worker did not refresh {day} in time."
            session.get(base + search_url(day), timeout=TIMEOUT)
            status = session.get(base + f"/main/api/refresh-status?date={day.isoformat()}", timeout=TIMEOUT).json()
            if not status["entries"]:
                break
            time.sleep(0.5)


def assign_screenings(base: str, accounts: list[Account], day: date, saved_per_account: int = 6) -> None:
    session = _session(accounts[0])
    page = session.get(base + search_url(day), timeout=TIMEOUT).text
    ids = sorted({int(item) for item in ADD_FORM.findall(page)})
    assert len(ids) >= saved_per_account + 4, "The substitute API produced too few screenings."
    for account in accounts:
        session = _session(account)
        for screening_id in ids[:saved_per_account]:
            response = session.post(base + f"/main/api/add-to-watchlist/{screening_id}", data={
                "csrf_token": account.csrf_token,
            }, allow_redirects=False, timeout=TIMEOUT)
            assert response.status_code == 302
        account.spare_ids = ids[saved_per_account:saved_per_account + 4]


class Phase:
    """One timed phase; every request is recorded, failures are data rather than exceptions."""

    def __init__(self, base, accounts, days, mix, think_time, seed):
        self.base, self.accounts, self.days = base, accounts, days
        self.kinds = list(mix)
        self.weights = list(mix.values())
        self.think_time, self.seed = think_time, seed
        self.samples: list[Sample] = []
        self._lock = threading.Lock()

    def run(self, virtual_users: int, seconds: float) -> list[Sample]:
        deadline = time.monotonic() + seconds
        threads = [
            threading.Thread(target=self._user, args=(index, deadline), daemon=True)
            for index in range(virtual_users)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(seconds + 30)
        return self.samples

    def _call(self, local, kind, session, method, path, **options):
        started = time.perf_counter()
        try:
            response = session.request(method, self.base + path, timeout=TIMEOUT, allow_redirects=False, **options)
            status = response.status_code
            response.content  # the full body belongs to the user-visible latency
        except requests.RequestException:
            status = 0
        local.append(Sample(kind, status, time.perf_counter() - started))

    def _user(self, index, deadline):
        rng = random.Random(self.seed * 1000 + index)
        account = self.accounts[index % len(self.accounts)]
        session = _session(account)
        local: list[Sample] = []
        while time.monotonic() < deadline:
            kind = rng.choices(self.kinds, self.weights)[0]
            if kind == "watchlist":
                self._call(local, "watchlist", session, "GET", "/watchlist/")
            elif kind == "export":
                self._call(local, "export", session, "POST", "/watchlist/export", data={"csrf_token": account.csrf_token})
            elif kind == "search":
                if rng.random() < 0.2:
                    self._call(local, "movies", session, "GET", "/movies/")
                else:
                    self._call(local, "search", session, "GET", search_url(rng.choice(self.days)))
            else:
                screening_id = rng.choice(account.spare_ids)
                data = {"csrf_token": account.csrf_token}
                self._call(local, "modify", session, "POST", f"/main/api/add-to-watchlist/{screening_id}", data=data)
                self._call(local, "modify", session, "POST", f"/main/api/remove-from-watchlist/{screening_id}", data=data)
            time.sleep(self.think_time)
        with self._lock:
            self.samples.extend(local)


def summarize(samples: list[Sample], kinds: tuple[str, ...]) -> dict:
    """Client-side SLI: eligible are 2xx, 5xx and transport failures; good are 200."""
    chosen = [item for item in samples if item.kind in kinds]
    eligible = [item for item in chosen if item.status == 0 or 200 <= item.status < 300 or item.status >= 500]
    good = [item for item in eligible if item.status == 200]
    seconds = sorted(item.seconds for item in good)
    statuses = defaultdict(int)
    for item in chosen:
        statuses[item.status] += 1
    return {
        "requests": len(chosen),
        "eligible": len(eligible),
        "good": len(good),
        "availability": len(good) / len(eligible) if eligible else None,
        "p95_seconds": seconds[max(0, -(-95 * len(seconds) // 100) - 1)] if seconds else None,
        "statuses": dict(sorted(statuses.items())),
    }


def future_days(first_offset: int, count: int) -> list[date]:
    today = datetime.now(ZoneInfo("Europe/Budapest")).date()
    return [today + timedelta(days=first_offset + index) for index in range(count)]
