"""Structured JSON logs with a per-request correlation ID (development plan 8.3).

Records never include request bodies, cookies, headers other than the request
ID, query strings, credentials or tracebacks; call sites log fixed messages and
exception class names only.
"""

import json
import logging
import os
import re
import sys
import time
import uuid
from datetime import datetime, timezone

from flask import g, has_request_context, request

REQUEST_ID_HEADER = "X-Request-ID"
_VALID_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{8,64}")


def new_request_id(supplied: str | None) -> str:
    """Keep a well-formed upstream ID so proxies can correlate; never trust arbitrary text."""
    if supplied and _VALID_REQUEST_ID.fullmatch(supplied):
        return supplied
    return uuid.uuid4().hex


class JsonFormatter(logging.Formatter):
    def __init__(self, service: str):
        super().__init__()
        self.service = service

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "service": self.service,
            "message": record.getMessage(),
        }
        if has_request_context() and g.get("request_id"):
            entry["request_id"] = g.request_id
        entry.update(getattr(record, "fields", {}))
        if record.exc_info:
            entry["exception"] = record.exc_info[0].__name__
        return json.dumps(entry, ensure_ascii=False, separators=(",", ":"))


def configure_logging(service: str) -> None:
    """Replace the root handler with a JSON stream handler; honors LOG_FORMAT and LOG_LEVEL."""
    root = logging.getLogger()
    for handler in [item for item in root.handlers if getattr(item, "_pycinwa", False)]:
        root.removeHandler(handler)
    handler = logging.StreamHandler(sys.stdout)
    handler._pycinwa = True
    if os.environ.get("LOG_FORMAT", "json").lower() == "text":
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    else:
        handler.setFormatter(JsonFormatter(service))
    root.addHandler(handler)
    root.setLevel(os.environ.get("LOG_LEVEL", "INFO").upper())


def register_request_hooks(app, telemetry_getter) -> None:
    """Add the correlation ID, the request metric and one access event per business request."""
    access = logging.getLogger("pycinwa.access")

    @app.before_request
    def start_request():
        g.request_id = new_request_id(request.headers.get(REQUEST_ID_HEADER))
        g.request_started = time.perf_counter()

    @app.after_request
    def finish_request(response):
        request_id = g.get("request_id")
        if request_id:
            response.headers[REQUEST_ID_HEADER] = request_id
        if request.blueprint == "health" or "request_started" not in g:
            return response
        elapsed = time.perf_counter() - g.request_started
        route = request.url_rule.rule if request.url_rule is not None else "unmatched"
        telemetry_getter().record_request(request.method, route, response.status_code, elapsed)
        access.info("http_request_completed", extra={"fields": {
            "event": "http_request_completed", "method": request.method, "route": route,
            "status": response.status_code, "duration_ms": round(elapsed * 1000, 2),
        }})
        return response
