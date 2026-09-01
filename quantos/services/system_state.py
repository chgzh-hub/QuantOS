"""Explicit system-state history operations without health polling."""

from datetime import datetime
from uuid import UUID

from quantos.core.correlation import new_correlation_id
from quantos.core.enums import SystemStateType
from quantos.core.models import SystemStateRecord
from quantos.core.time import utc_now
from quantos.persistence.repositories import SystemStateRepository


class SystemStateService:
    """Append and query historical component state facts."""

    def __init__(self, repository: SystemStateRepository) -> None:
        self._repository = repository

    async def append(self, record: SystemStateRecord) -> SystemStateRecord:
        return await self._repository.append(record)

    async def record(
        self,
        *,
        component: str,
        state: SystemStateType,
        reason: str | None = None,
        correlation_id: UUID | None = None,
        timestamp: datetime | None = None,
    ) -> SystemStateRecord:
        """Create and append one explicit historical state record."""
        record = SystemStateRecord(
            component=component,
            state=state,
            reason=reason,
            correlation_id=correlation_id or new_correlation_id(),
            timestamp=timestamp or utc_now(),
        )
        return await self.append(record)

    async def latest(self, component: str) -> SystemStateRecord | None:
        return await self._repository.latest_for_component(component)
