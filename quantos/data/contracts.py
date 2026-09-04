"""Immutable provider-neutral requests and market-data result contracts."""

from typing import Self

from pydantic import Field, field_validator, model_validator

from quantos.core.enums import AdjustmentType, DataSourceType, Timeframe
from quantos.core.models import Bar, Tick
from quantos.core.models.base import DomainModel
from quantos.core.types import NonEmptyStr, UtcDateTime


def normalize_exchange(value: str) -> str:
    """Strip and uppercase an explicit exchange without guessing from a symbol."""
    normalized = value.strip().upper()
    if not normalized:
        raise ValueError("exchange must not be empty")
    return normalized


class DataSourceInfo(DomainModel):
    """Non-secret identity of the provider that supplied a result."""

    provider_name: NonEmptyStr
    source_type: DataSourceType
    version: NonEmptyStr
    description: str | None = None


class DataProviderCapabilities(DomainModel):
    """Small declared capability set without a plugin framework."""

    supports_bars: bool
    supports_ticks: bool
    supports_calendar: bool
    supports_instruments: bool
    supported_adjustments: tuple[AdjustmentType, ...] = (AdjustmentType.NONE,)


class HistoricalBarsRequest(DomainModel):
    """Provider-neutral request using a left-closed, right-open time range."""

    symbols: tuple[NonEmptyStr, ...] = Field(min_length=1)
    start: UtcDateTime
    end: UtcDateTime
    timeframe: Timeframe
    exchange: str | None = None
    adjustment: AdjustmentType = AdjustmentType.NONE
    limit: int | None = Field(default=None, gt=0)

    @field_validator("exchange")
    @classmethod
    def normalize_optional_exchange(cls, value: str | None) -> str | None:
        return None if value is None else normalize_exchange(value)

    @model_validator(mode="after")
    def validate_range(self) -> Self:
        if self.start >= self.end:
            raise ValueError("start must be earlier than end")
        return self


class LatestTickRequest(DomainModel):
    """Provider-neutral request for one latest stored tick per symbol."""

    symbols: tuple[NonEmptyStr, ...] = Field(min_length=1)
    exchange: str | None = None

    @field_validator("exchange")
    @classmethod
    def normalize_optional_exchange(cls, value: str | None) -> str | None:
        return None if value is None else normalize_exchange(value)


class _TimedResult(DomainModel):
    requested_at: UtcDateTime
    received_at: UtcDateTime

    @model_validator(mode="after")
    def validate_timing(self) -> Self:
        if self.received_at < self.requested_at:
            raise ValueError("received_at must not be earlier than requested_at")
        return self


class BarsResult(_TimedResult):
    """Deterministic immutable historical-bar response."""

    bars: tuple[Bar, ...]
    source: DataSourceInfo
    warnings: tuple[str, ...] = ()
    adjustment: AdjustmentType = AdjustmentType.NONE
    adjustment_source: NonEmptyStr | None = None

    @model_validator(mode="after")
    def validate_adjustment_provenance(self) -> Self:
        if (
            self.adjustment is AdjustmentType.NONE
            and self.adjustment_source is not None
        ):
            raise ValueError("NONE results must not claim an adjustment source")
        if (
            self.adjustment is not AdjustmentType.NONE
            and self.adjustment_source is None
        ):
            raise ValueError("adjusted results require an adjustment source")
        return self


class TicksResult(_TimedResult):
    """Deterministic immutable latest-tick response."""

    ticks: tuple[Tick, ...]
    source: DataSourceInfo
    warnings: tuple[str, ...] = ()
