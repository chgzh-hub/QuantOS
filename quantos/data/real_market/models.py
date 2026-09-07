"""Immutable declarations and factual reports for real-market research imports."""

from __future__ import annotations

import hashlib
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import StrEnum
from typing import Self
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from quantos.core.enums import AdjustmentType, AssetType, Timeframe
from quantos.core.models.base import DomainModel
from quantos.core.time import require_timezone_aware
from quantos.core.types import NonEmptyStr, PositiveDecimal, UtcDateTime
from quantos.data.snapshot import InstrumentKey
from quantos.data.snapshot.hashing import canonical_json_bytes

PROVIDER_ADAPTER_VERSION = 1
REAL_MARKET_NORMALIZATION_VERSION = 1


class RealDataSource(StrEnum):
    """Read-only external sources recognized by real-market research."""

    ALPHA_VANTAGE = "alpha_vantage"
    TIINGO = "tiingo"


class ProviderVolumeUnit(StrEnum):
    """Explicit source volume units accepted by the first adapter."""

    SHARES = "shares"


class ProviderInstrumentMapping(DomainModel):
    """Explicit QuantOS-to-provider identity and unit mapping."""

    instrument_id: UUID
    instrument: InstrumentKey
    provider_symbol: NonEmptyStr
    provider_timezone: NonEmptyStr
    exchange_timezone: NonEmptyStr
    currency: NonEmptyStr
    asset_type: AssetType
    lot_size: PositiveDecimal
    tick_size: PositiveDecimal
    listing_date: date | None = None
    delisting_date: date | None = None
    price_unit: NonEmptyStr
    volume_unit: ProviderVolumeUnit = ProviderVolumeUnit.SHARES

    @field_validator("currency", "price_unit")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        normalized = value.strip().upper()
        if len(normalized) != 3 or not normalized.isalpha():
            raise ValueError("currency units must be three-letter codes")
        return normalized

    @model_validator(mode="after")
    def validate_units_and_dates(self) -> Self:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        if self.price_unit != self.currency:
            raise ValueError("Provider price unit must match Instrument currency")
        try:
            ZoneInfo(self.exchange_timezone)
            ZoneInfo(self.provider_timezone)
        except ZoneInfoNotFoundError as error:
            raise ValueError("Provider mapping timezone is unknown") from error
        if (
            self.listing_date is not None
            and self.delisting_date is not None
            and self.delisting_date < self.listing_date
        ):
            raise ValueError("Mapping delisting date precedes listing date")
        return self


def compute_real_market_request_hash(
    *,
    source: RealDataSource,
    instruments: tuple[InstrumentKey, ...],
    start: datetime,
    end: datetime,
    timeframe: Timeframe,
    adjustment: AdjustmentType,
    adapter_version: int,
) -> str:
    payload = {
        "adapter_version": adapter_version,
        "adjustment": adjustment.value,
        "end": end.astimezone(timezone.utc).isoformat(),
        "instruments": [
            {"exchange": item.exchange, "symbol": item.symbol} for item in instruments
        ],
        "source": source.value,
        "start": start.astimezone(timezone.utc).isoformat(),
        "timeframe": timeframe.value,
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


class RealMarketDatasetRequest(DomainModel):
    """One bounded, predeclared raw daily research-data request."""

    source: RealDataSource = RealDataSource.ALPHA_VANTAGE
    instruments: tuple[InstrumentKey, ...] = Field(min_length=1, max_length=3)
    start: UtcDateTime
    end: UtcDateTime
    timeframe: Timeframe = Timeframe.ONE_DAY
    adjustment: AdjustmentType = AdjustmentType.NONE
    created_by: NonEmptyStr
    adapter_version: int = PROVIDER_ADAPTER_VERSION
    request_hash: str = Field(pattern=r"^[0-9a-f]{64}$")

    @classmethod
    def create(
        cls,
        *,
        instruments: tuple[InstrumentKey, ...],
        start: datetime,
        end: datetime,
        created_by: str,
        source: RealDataSource = RealDataSource.ALPHA_VANTAGE,
        adapter_version: int = PROVIDER_ADAPTER_VERSION,
    ) -> RealMarketDatasetRequest:
        require_timezone_aware(start)
        require_timezone_aware(end)
        ordered = tuple(
            sorted(instruments, key=lambda item: (item.exchange, item.symbol))
        )
        normalized_start = start.astimezone(timezone.utc)
        normalized_end = end.astimezone(timezone.utc)
        return cls(
            instruments=ordered,
            start=normalized_start,
            end=normalized_end,
            created_by=created_by,
            source=source,
            adapter_version=adapter_version,
            request_hash=compute_real_market_request_hash(
                source=source,
                instruments=ordered,
                start=normalized_start,
                end=normalized_end,
                timeframe=Timeframe.ONE_DAY,
                adjustment=AdjustmentType.NONE,
                adapter_version=adapter_version,
            ),
        )

    @field_validator("start", "end")
    @classmethod
    def normalize_utc(cls, value: datetime) -> datetime:
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def validate_fixed_scope(self) -> Self:
        if self.start >= self.end:
            raise ValueError("Real-market request start must precede end")
        ordered = tuple(
            sorted(self.instruments, key=lambda item: (item.exchange, item.symbol))
        )
        if self.instruments != ordered:
            raise ValueError("Real-market instruments must use canonical order")
        identities = {(item.symbol, item.exchange) for item in self.instruments}
        if len(identities) != len(self.instruments):
            raise ValueError("Real-market instruments must be distinct")
        if len({item.exchange for item in self.instruments}) != 1:
            raise ValueError(
                "Real-market imports require one explicit exchange per request"
            )
        if self.timeframe is not Timeframe.ONE_DAY:
            raise ValueError("Real-market imports currently support daily Bars only")
        if self.adjustment is not AdjustmentType.NONE:
            raise ValueError(
                "Real-market imports currently accept raw unadjusted Bars only"
            )
        if self.adapter_version != PROVIDER_ADAPTER_VERSION:
            raise ValueError("Unsupported real-market adapter version")
        expected = compute_real_market_request_hash(
            source=self.source,
            instruments=self.instruments,
            start=self.start,
            end=self.end,
            timeframe=self.timeframe,
            adjustment=self.adjustment,
            adapter_version=self.adapter_version,
        )
        if self.request_hash != expected:
            raise ValueError("Real-market request hash is inconsistent")
        return self


class InstrumentCoverage(DomainModel):
    """Observed and expected session facts for one declared Instrument."""

    instrument: InstrumentKey
    first_bar: UtcDateTime
    last_bar: UtcDateTime
    bar_count: int = Field(gt=0)
    trading_session_count: int = Field(ge=0)
    missing_session_count: int = Field(ge=0)
    duplicate_count: int = Field(ge=0)
    invalid_count: int = Field(ge=0)
    coverage_ratio: Decimal = Field(ge=0)

    @model_validator(mode="after")
    def validate_counts(self) -> Self:
        if self.first_bar > self.last_bar:
            raise ValueError("Coverage first Bar must not follow last Bar")
        if self.missing_session_count > self.trading_session_count:
            raise ValueError("Missing sessions exceed declared sessions")
        expected_ratio = (
            Decimal("0")
            if self.trading_session_count == 0
            else Decimal(self.bar_count) / Decimal(self.trading_session_count)
        )
        if self.coverage_ratio != expected_ratio:
            raise ValueError("Coverage ratio is inconsistent")
        return self


class DatasetCoverageReport(DomainModel):
    """Ordered per-Instrument coverage facts without an automatic grade."""

    request_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    instruments: tuple[InstrumentCoverage, ...] = Field(min_length=1)


class RealMarketSourceLineage(DomainModel):
    """Non-secret source and transformation provenance."""

    source: RealDataSource
    request_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    ingestion_id: UUID
    fetched_at: UtcDateTime
    adapter_version: int = PROVIDER_ADAPTER_VERSION
    normalization_version: int = REAL_MARKET_NORMALIZATION_VERSION
    raw_source_identity: NonEmptyStr
    source_content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class RealMarketImportReport(DomainModel):
    """Terminal factual summary of one atomic real-market import."""

    request_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    source: RealDataSource
    ingestion_id: UUID
    instruments: tuple[InstrumentKey, ...]
    start: UtcDateTime
    end: UtcDateTime
    received_count: int = Field(ge=0)
    normalized_count: int = Field(ge=0)
    written_count: int = Field(ge=0)
    skipped_count: int = Field(ge=0)
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    lineage: RealMarketSourceLineage
    coverage: DatasetCoverageReport
    completed_at: UtcDateTime
