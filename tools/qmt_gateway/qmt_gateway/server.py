"""Read-only HTTPS/localhost server for the thin Windows QMT gateway."""

from __future__ import annotations

import hmac
import json
import ssl
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .config import GatewayConfig
from .runtime import XtDataRuntime


class GatewayServer(ThreadingHTTPServer):
    def __init__(self, config: GatewayConfig, runtime: XtDataRuntime) -> None:
        super().__init__((config.listen_host, config.listen_port), GatewayHandler)
        self.config = config
        self.runtime = runtime
        self.security_token = config.security_token()


class GatewayHandler(BaseHTTPRequestHandler):
    server: GatewayServer

    def do_GET(self) -> None:  # noqa: N802
        if not self._authorized():
            self._reply(HTTPStatus.UNAUTHORIZED, {"status": "unauthorized"})
            return
        parsed = urlparse(self.path)
        try:
            if parsed.path == "/health":
                self._reply(HTTPStatus.OK, self.server.runtime.health())
            elif parsed.path == "/ready":
                payload = self.server.runtime.ready()
                status = (
                    HTTPStatus.OK
                    if payload["status"] == "ready"
                    else HTTPStatus.SERVICE_UNAVAILABLE
                )
                self._reply(status, payload)
            elif parsed.path == "/heartbeat":
                self._reply(HTTPStatus.OK, self.server.runtime.heartbeat())
            elif parsed.path == "/diagnostics":
                self._reply(HTTPStatus.OK, self.server.runtime.diagnostics())
            elif parsed.path in {"/quote", "/bar"}:
                symbol = parse_qs(parsed.query).get("symbol", [""])[0]
                payload = (
                    self.server.runtime.quote(symbol)
                    if parsed.path == "/quote"
                    else self.server.runtime.bar(symbol)
                )
                if payload is None:
                    self._reply(HTTPStatus.SERVICE_UNAVAILABLE, {"status": "not_ready"})
                else:
                    self._reply(HTTPStatus.OK, payload)
            else:
                self._reply(HTTPStatus.NOT_FOUND, {"status": "not_found"})
        except ValueError:
            self._reply(HTTPStatus.BAD_REQUEST, {"status": "invalid_request"})

    def log_message(self, format: str, *args: object) -> None:
        return

    def _authorized(self) -> bool:
        expected = self.server.security_token
        if expected is None:
            return self.server.config.loopback
        presented = self.headers.get("X-QuantOS-Gateway-Token", "")
        return hmac.compare_digest(expected, presented)

    def _reply(self, status: HTTPStatus, payload: dict[str, object]) -> None:
        body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def serve(config: GatewayConfig) -> None:
    runtime = XtDataRuntime(config)
    runtime.start()
    server = GatewayServer(config, runtime)
    if not config.loopback:
        assert config.tls_certificate_path is not None
        assert config.tls_private_key_path is not None
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(
            certfile=config.tls_certificate_path,
            keyfile=config.tls_private_key_path,
        )
        server.socket = context.wrap_socket(server.socket, server_side=True)
    try:
        server.serve_forever()
    finally:
        runtime.stop()
        server.server_close()
