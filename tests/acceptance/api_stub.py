"""Controlled Cinema City substitute; never forwards requests to the Internet."""

import json
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def payload(day: str) -> dict:
    return {"body": {
        "films": [
            {"id": "p5-short", "name": "P5 Short Movie", "length": 90,
             "videoLink": None, "posterLink": None, "attributeIds": []},
            {"id": "p5-long", "name": "P5 Long Movie", "length": 150,
             "videoLink": None, "posterLink": None, "attributeIds": []},
        ],
        "events": [
            {"id": "p5-" + day + "-" + name, "filmId": "p5-" + name,
             "eventDateTime": day + "T18:00:00", "soldOut": False,
             "bookingLink": "https://example.invalid/booking", "attributeIds": []}
            for name in ("short", "long")
        ],
    }}


class Handler(BaseHTTPRequestHandler):
    mode = "success"

    def log_message(self, format, *args):
        pass

    def reply(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):  # noqa: N802 - standard library handler contract
        if self.path != "/control":
            self.reply(404, {"error": "unknown control"})
            return
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        mode = body.get("mode")
        if mode not in ("success", "error", "invalid", "timeout"):
            self.reply(400, {"error": "unknown mode"})
            return
        type(self).mode = mode
        self.reply(200, {"mode": mode})

    def do_GET(self):  # noqa: N802 - standard library handler contract
        if self.path == "/health":
            self.reply(200, {"status": "ok"})
            return
        match = re.fullmatch(r"/film-events/in-cinema/\d+/at-date/(\d{4}-\d{2}-\d{2})\?attr=&lang=en_GB", self.path)
        if not match:
            self.reply(404, {"error": "unknown API request"})
        elif self.mode == "error":
            self.reply(503, {"error": "controlled outage"})
        elif self.mode == "invalid":
            self.reply(200, {"body": {"films": [], "events": [{}]}})
        elif self.mode == "timeout":
            time.sleep(0.2)
            self.close_connection = True
        else:
            self.reply(200, payload(match[1]))


def make_server(host="127.0.0.1", port=0):
    handler = type("IsolatedHandler", (Handler,), {"mode": "success"})
    return ThreadingHTTPServer((host, port), handler)


if __name__ == "__main__":
    make_server("0.0.0.0", 8080).serve_forever()
