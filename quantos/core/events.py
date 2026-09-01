"""Typed event envelopes without dispatch or transport behavior."""

from uuid import UUID, uuid4

from pydantic import Field

from quantos.core.enums import EventType
from quantos.core.models import (
    Bar,
    Instrument,
    Order,
    OrderIntent,
    PortfolioSnapshot,
    Position,
    RiskDecision,
    Signal,
    Tick,
    Trade,
)
from quantos.core.models.base import DomainModel
from quantos.core.time import utc_now
from quantos.core.types import NonEmptyStr, UtcDateTime

EventPayload = (
    Instrument
    | Bar
    | Tick
    | Signal
    | OrderIntent
    | RiskDecision
    | Order
    | Trade
    | Position
    | PortfolioSnapshot
)


class Event(DomainModel):
    """An immutable envelope carrying one explicitly supported domain model."""

    event_id: UUID = Field(default_factory=uuid4)
    event_type: EventType
    timestamp: UtcDateTime = Field(default_factory=utc_now)
    source: NonEmptyStr
    payload: EventPayload
