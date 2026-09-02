"""Explicit trading-calendar contracts without weekday inference."""

from datetime import date
from typing import Self
from uuid import UUID, uuid4

from pydantic import Field, field_validator, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.data.contracts import DataSourceInfo, _TimedResult, normalize_exchange


class TradingSession(DomainModel):
    """One explicit simple trading session for a declared trading date."""

    session_id: UUID = Field(default_factory=uuid4)
    session_name: NonEmptyStr = "regular"
    exchange: str
    trading_date: date
    open_time: UtcDateTime
    close_time: UtcDateTime

    @field_validator("exchange")
    @classmethod
    def normalize_session_exchange(cls, value: str) -> str:
        return normalize_exchange(value)

    @model_validator(mode="after")
    def validate_times(self) -> Self:
        if self.open_time >= self.close_time:
            raise ValueError("open_time must be earlier than close_time")
        return self


class TradingCalendarRequest(DomainModel):
    """Inclusive trading-date range for one explicit exchange."""

    exchange: str
    start: date
    end: date

    @field_validator("exchange")
    @classmethod
    def normalize_request_exchange(cls, value: str) -> str:
        return normalize_exchange(value)

    @model_validator(mode="after")
    def validate_range(self) -> Self:
        if self.start > self.end:
            raise ValueError("start must not be later than end")
        return self


class TradingCalendarResult(_TimedResult):
    """Explicit sessions returned without generating guessed trading dates."""

    exchange: str
    sessions: tuple[TradingSession, ...]
    source: DataSourceInfo

    @field_validator("exchange")
    @classmethod
    def normalize_result_exchange(cls, value: str) -> str:
        return normalize_exchange(value)

    @model_validator(mode="after")
    def validate_session_exchanges(self) -> Self:
        if any(session.exchange != self.exchange for session in self.sessions):
            raise ValueError("all sessions must match the result exchange")
        return self
