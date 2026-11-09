"""A tiny fake service to practice against. Standard library only.

Run:  python mock_service.py
It listens on http://localhost:8080
  GET  /health/<service>   -> {"service": ..., "status": ...}
  GET  /logs/<service>?n=  -> {"lines": [...]}
  POST /restart/<service>  -> {"service": ..., "restarted": true}
The "api" service starts degraded. Restarting it heals it.
"""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

LOGS = {
    "api": [
        "INFO started",
        "ERROR db timeout after 5s",
        "INFO retry ok",
        "ERROR db timeout after 5s",
        "WARN password=hunter2 in config dump",
    ],
    "worker": ["INFO job 1 done", "INFO job 2 done"],
}
HEALED = set()


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body):
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def do_GET(self):
        url = urlparse(self.path)
        parts = url.path.strip("/").split("/")
        if len(parts) == 2 and parts[1] in LOGS:
            if parts[0] == "health":
                degraded = parts[1] == "api" and parts[1] not in HEALED
                return self._send(200, {"service": parts[1], "status": "degraded" if degraded else "healthy"})
            if parts[0] == "logs":
                n = int(parse_qs(url.query).get("n", ["100"])[0])
                return self._send(200, {"lines": LOGS[parts[1]][-n:]})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        parts = urlparse(self.path).path.strip("/").split("/")
        if len(parts) == 2 and parts[0] == "restart" and parts[1] in LOGS:
            HEALED.add(parts[1])
            return self._send(200, {"service": parts[1], "restarted": True})
        self._send(404, {"error": "not found"})

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print("mock service on http://localhost:8080")
    HTTPServer(("localhost", 8080), Handler).serve_forever()
