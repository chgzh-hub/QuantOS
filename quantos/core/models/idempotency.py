"""Persistent idempotency claims without locking or cleanup workers."""

from typing import Self
from uuid import UUID

from pydantic import Field, model_validator

from quantos.core.correlation import new_correlation_id
from quantos.core.models.base import DomainModel
from quantos.core.time import utc_now
from quantos.core.types import NonEmptyStr, UtcDateTime


class IdempotencyKey(DomainModel):
    """One scoped claim whose uniqueness is enforced by PostgreSQL."""

    key: NonEmptyStr
    scope: NonEmptyStr
    created_at: UtcDateTime = Field(default_factory=utc_now)
    expires_at: UtcDateTime
    correlation_id: UUID = Field(default_factory=new_correlation_id)

    @model_validator(mode="after")
    def validate_expiry(self) -> Self:
        """Ensure each claim has a non-empty validity interval."""
        if self.expires_at <= self.created_at:
            raise ValueError("expires_at must be later than created_at")
        return self


class IdempotencyAcquireResult(DomainModel):
    """Unambiguous result for an atomic idempotency acquisition."""

    acquired: bool
    existing_correlation_id: UUID | None = None
