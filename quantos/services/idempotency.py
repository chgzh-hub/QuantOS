"""PostgreSQL-backed idempotency operations without background scheduling."""

from datetime import datetime
from uuid import UUID

from quantos.core.correlation import new_correlation_id
from quantos.core.models import IdempotencyAcquireResult
from quantos.core.time import require_timezone_aware, utc_now
from quantos.persistence.repositories import IdempotencyRepository

DISALLOWED_KEY_MARKERS = (
    "authorization:",
    "bearer ",
    "api_key=",
    "password=",
    "private_key",
    "token=",
)


def _validate_idempotency_key(key: str) -> None:
    normalized = key.strip().casefold()
    if any(marker in normalized for marker in DISALLOWED_KEY_MARKERS):
        raise ValueError("idempotency key must not contain credential material")


class IdempotencyService:
    """Use PostgreSQL as the durable source of scoped idempotency truth."""

    def __init__(self, repository: IdempotencyRepository) -> None:
        self._repository = repository

    async def acquire(
        self,
        *,
        scope: str,
        key: str,
        expires_at: datetime,
        correlation_id: UUID | None = None,
    ) -> IdempotencyAcquireResult:
        _validate_idempotency_key(key)
        return await self._repository.acquire(
            scope,
            key,
            expires_at,
            correlation_id or new_correlation_id(),
        )

    async def exists(self, scope: str, key: str) -> bool:
        _validate_idempotency_key(key)
        return await self._repository.exists(scope, key)

    async def cleanup_expired(self, now: datetime | None = None) -> int:
        cutoff = require_timezone_aware(now) if now is not None else utc_now()
        return await self._repository.delete_expired(cutoff)
