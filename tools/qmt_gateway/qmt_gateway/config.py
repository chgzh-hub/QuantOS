"""Non-secret QMT gateway configuration with secure bind defaults."""

from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass
from uuid import UUID

ALLOWED_SYMBOLS = ("510300.SH", "159915.SZ")


class GatewayConfigurationError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class GatewayConfig:
    listen_host: str
    listen_port: int
    gateway_id: UUID
    target_identity: str
    heartbeat_interval_seconds: int
    protocol_version: str
    allowed_symbols: tuple[str, ...]
    security_mode: str
    credential_reference: str | None
    tls_certificate_path: str | None
    tls_private_key_path: str | None

    @classmethod
    def from_environment(cls) -> "GatewayConfig":
        host = os.environ.get("QMT_GATEWAY_LISTEN_HOST", "127.0.0.1")
        try:
            port = int(os.environ.get("QMT_GATEWAY_LISTEN_PORT", "8765"))
            interval = int(os.environ.get("QMT_GATEWAY_HEARTBEAT_SECONDS", "5"))
            gateway_id = UUID(os.environ["QMT_GATEWAY_ID"])
        except (KeyError, TypeError, ValueError) as error:
            raise GatewayConfigurationError(
                "QMT_GATEWAY_CONFIGURATION_INVALID"
            ) from error
        raw_symbols = os.environ.get(
            "QMT_GATEWAY_ALLOWED_SYMBOLS", ",".join(ALLOWED_SYMBOLS)
        )
        symbols = tuple(item.strip() for item in raw_symbols.split(",") if item.strip())
        config = cls(
            listen_host=host,
            listen_port=port,
            gateway_id=gateway_id,
            target_identity=os.environ.get("QMT_GATEWAY_TARGET_IDENTITY", "").strip(),
            heartbeat_interval_seconds=interval,
            protocol_version=os.environ.get(
                "QMT_GATEWAY_PROTOCOL_VERSION", "QMT_GATEWAY_PROTOCOL_V1"
            ),
            allowed_symbols=symbols,
            security_mode=os.environ.get("QMT_GATEWAY_SECURITY_MODE", "LOCALHOST_ONLY"),
            credential_reference=os.environ.get("QMT_GATEWAY_CREDENTIAL_REFERENCE"),
            tls_certificate_path=os.environ.get("QMT_GATEWAY_TLS_CERTIFICATE_PATH"),
            tls_private_key_path=os.environ.get("QMT_GATEWAY_TLS_PRIVATE_KEY_PATH"),
        )
        config.validate()
        return config

    @property
    def loopback(self) -> bool:
        try:
            return ipaddress.ip_address(self.listen_host).is_loopback
        except ValueError:
            return self.listen_host.lower() == "localhost"

    def validate(self) -> None:
        if not 1 <= self.listen_port <= 65535:
            raise GatewayConfigurationError("QMT_GATEWAY_PORT_INVALID")
        if self.heartbeat_interval_seconds <= 0 or not self.target_identity:
            raise GatewayConfigurationError("QMT_GATEWAY_CONFIGURATION_INVALID")
        if self.protocol_version != "QMT_GATEWAY_PROTOCOL_V1":
            raise GatewayConfigurationError("QMT_GATEWAY_PROTOCOL_UNSUPPORTED")
        if set(self.allowed_symbols) != set(ALLOWED_SYMBOLS):
            raise GatewayConfigurationError("QMT_GATEWAY_SCOPE_MISMATCH")
        if self.loopback:
            if self.security_mode not in {"LOCALHOST_ONLY", "TLS_SHARED_SECRET"}:
                raise GatewayConfigurationError("QMT_GATEWAY_SECURITY_MODE_INVALID")
            return
        if self.security_mode != "TLS_SHARED_SECRET":
            raise GatewayConfigurationError("QMT_GATEWAY_PUBLIC_BIND_REJECTED")
        if not (
            self.credential_reference
            and self.credential_reference.startswith("ENV:")
            and self.tls_certificate_path
            and self.tls_private_key_path
        ):
            raise GatewayConfigurationError(
                "QMT_GATEWAY_SECURITY_CONFIGURATION_MISSING"
            )

    def security_token(self) -> str | None:
        if self.security_mode == "LOCALHOST_ONLY":
            return None
        assert self.credential_reference is not None
        value = os.environ.get(self.credential_reference.removeprefix("ENV:"))
        if not value:
            raise GatewayConfigurationError("QMT_GATEWAY_SECURITY_REFERENCE_MISSING")
        return value
