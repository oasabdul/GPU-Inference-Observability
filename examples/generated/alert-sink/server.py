#!/usr/bin/env python3
"""Minimal Alertmanager webhook sink: log alerts to stdout and return 200."""

from __future__ import annotations

import json
import signal
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAX_BODY_BYTES = 1_048_576


class Handler(BaseHTTPRequestHandler):
    server_version = "pai-alert-sink/1"

    def _write_json(self, status: int, payload: dict[str, object]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/healthz":
            self._write_json(200, {"status": "ok", "service": "alert-sink"})
        else:
            self._write_json(404, {"error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/alerts":
            self._write_json(404, {"error": "not_found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._write_json(400, {"error": "invalid_content_length"})
            return
        if length <= 0 or length > MAX_BODY_BYTES:
            self._write_json(413, {"error": "invalid_body_size"})
            return
        body = self.rfile.read(length)
        try:
            payload = json.loads(body)
        except json.JSONDecodeError:
            self._write_json(400, {"error": "invalid_json"})
            return
        record = {
            "timestamp": datetime.now(UTC).isoformat(),
            "event": "alertmanager_webhook",
            "payload": payload,
        }
        print(json.dumps(record, separators=(",", ":")), flush=True)
        self._write_json(200, {"status": "received"})

    def log_message(self, fmt: str, *args: object) -> None:
        # Request paths and status only; never log headers or bodies here.
        print(f"alert-sink {self.address_string()} {fmt % args}", flush=True)


def main() -> None:
    server = ThreadingHTTPServer(("0.0.0.0", 9099), Handler)

    def shutdown(_signum: int, _frame: object) -> None:
        # shutdown() waits for serve_forever() to return, so a signal handler
        # running on the serving thread must hand it to a separate thread.
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    server.serve_forever()


if __name__ == "__main__":
    main()
