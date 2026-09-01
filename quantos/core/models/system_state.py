"""Historical system-state facts without health-check behavior."""

from uuid import UUID, uuid4

from pydantic import Field

from quantos.core.correlation import new_correlation_id
from quantos.core.enums import SystemStateType
from quantos.core.models.base import DomainModel
from quantos.core.time import utc_now
from quantos.core.types import NonEmptyStr, UtcDateTime


class SystemStateRecord(DomainModel):
    """One component state transition suitable for append-only history."""

    state_id: UUID = Field(default_factory=uuid4)
    component: NonEmptyStr
    state: SystemStateType
    timestamp: UtcDateTime = Field(default_factory=utc_now)
    correlation_id: UUID = Field(default_factory=new_correlation_id)
    reason: NonEmptyStr | None = None
