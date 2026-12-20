"""Local HTTP server for Payment Helper (`python server.py --port 8000`)."""

from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os

from lambda_handler import get_controller, route_http_request


class PaymentHelperHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: object) -> None:
        print(f"[PaymentHelper] {self.address_string()} - {fmt % args}", flush=True)

    def _dispatch(self) -> None:
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw_body = self.rfile.read(length) if length > 0 else b""
        hdrs = {k: v for k, v in self.headers.items()}
        status, resp_headers, resp_bytes = route_http_request(
            method=self.command,
            path=self.path,
            headers=hdrs,
            raw_body=raw_body,
            client_ip=self.client_address[0],
        )
        self.send_response(status)
        for k, v in resp_headers.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(resp_bytes)))
        self.end_headers()
        self.wfile.write(resp_bytes)

    def do_GET(self) -> None:
        self._dispatch()

    def do_POST(self) -> None:
        self._dispatch()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Payment Helper locally")
    parser.add_argument("--host", default=os.getenv("HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8000")))
    args = parser.parse_args()

    ctrl = get_controller()
    health = ctrl.health_report()
    server = ThreadingHTTPServer((args.host, args.port), PaymentHelperHandler)
    print(
        f"Payment Helper live at http://{args.host}:{args.port} "
        f"[p_safe={health['p_safe_source']} | cases={health['queue_cases_loaded']} | ledger_valid={health['ledger_valid']}]",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Payment Helper...", flush=True)
        server.server_close()


if __name__ == "__main__":
    main()
