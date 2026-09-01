"""Strategy signal facts without execution behavior."""

from decimal import Decimal
from uuid import UUID, uuid4

from pydantic import Field

from quantos.core.enums import SignalType
from quantos.core.models.base import DomainModel
from quantos.core.time import utc_now
from quantos.core.types import NonEmptyStr, UtcDateTime


class Signal(DomainModel):
    """A strategy's declared signal, not an order or risk decision."""

    signal_id: UUID = Field(default_factory=uuid4)
    strategy_id: NonEmptyStr
    strategy_version: NonEmptyStr
    symbol: NonEmptyStr
    timestamp: UtcDateTime = Field(default_factory=utc_now)
    signal_type: SignalType
    value: Decimal
    reason: NonEmptyStr
