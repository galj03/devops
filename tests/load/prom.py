"""Small Prometheus HTTP API client and the histogram maths used to cross-check server-side SLIs."""

import math

import requests


class Prometheus:
    def __init__(self, base: str):
        self.base = base

    def query(self, expression: str) -> list[dict]:
        response = requests.get(self.base + "/api/v1/query", params={"query": expression}, timeout=10)
        response.raise_for_status()
        body = response.json()
        assert body["status"] == "success", body
        return body["data"]["result"]

    def value(self, expression: str) -> float | None:
        """The single sample of a query, or None when the query has no result (no data)."""
        result = self.query(expression)
        if not result:
            return None
        assert len(result) == 1, f"Expected one sample for {expression!r}, got {len(result)}."
        return float(result[0]["value"][1])

    def alerts(self) -> list[dict]:
        response = requests.get(self.base + "/api/v1/alerts", timeout=10)
        response.raise_for_status()
        return response.json()["data"]["alerts"]

    def firing(self) -> set[str]:
        return {item["labels"]["alertname"] for item in self.alerts() if item["state"] == "firing"}

    def ever_active(self, seconds: int) -> set[str]:
        """Alert names that were pending or firing at any time in the last ``seconds``."""
        result = self.query(f'count by (alertname) (max_over_time(ALERTS{{alertstate="firing"}}[{seconds}s]))')
        return {item["metric"]["alertname"] for item in result}


def quantile(q: float, cumulative: dict[float, float]) -> float | None:
    """histogram_quantile for cumulative classic buckets keyed by upper bound (math.inf for +Inf)."""
    bounds = sorted(cumulative)
    if not bounds or cumulative[bounds[-1]] <= 0:
        return None
    rank = q * cumulative[bounds[-1]]
    previous_bound, previous_count = 0.0, 0.0
    for bound in bounds:
        count = cumulative[bound]
        if count >= rank:
            if math.isinf(bound):
                return previous_bound
            if count == previous_count:
                return bound
            return previous_bound + (bound - previous_bound) * (rank - previous_count) / (count - previous_count)
        previous_bound, previous_count = bound, count
    return previous_bound


def parse_bound(value: str) -> float:
    return math.inf if value == "+Inf" else float(value)
