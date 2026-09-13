"""Immutable M1-17 independent research-dataset qualification contracts."""

from __future__ import annotations

import hashlib
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from quantos.core.enums import AdjustmentType, CorporateActionType, Timeframe
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.data.revision import CanonicalCorporateActionSnapshotBinding
from quantos.data.snapshot import InstrumentKey
from quantos.data.snapshot.hashing import canonical_json_bytes

INDEPENDENT_RESEARCH_DATASET_VERSION: Literal[1] = 1


class IndependentDatasetEligibility(StrEnum):
    ELIGIBLE_FOR_HYPOTHESIS_RESEARCH = "ELIGIBLE_FOR_HYPOTHESIS_RESEARCH"
    ELIGIBLE_FOR_HYPOTHESIS_VALIDATION = "ELIGIBLE_FOR_HYPOTHESIS_VALIDATION"
    BLOCKED = "BLOCKED"


class ResearchDatasetContextExtension(DomainModel):
    original_evaluation_start: UtcDateTime
    technical_context_start: UtcDateTime
    reason: Literal["minimum warmup support"] = "minimum warmup support"
    context_in_metrics: Literal[False] = False
    changes_evaluation_range: Literal[False] = False

    @model_validator(mode="after")
    def validate_context(self) -> Self:
        if self.technical_context_start >= self.original_evaluation_start:
            raise ValueError("Technical context must precede evaluation.")
        return self


class DatasetEvaluationRange(DomainModel):
    name: Literal["development", "validation"]
    evaluation_start: UtcDateTime
    evaluation_end: UtcDateTime
    snapshot_start: UtcDateTime
    snapshot_end: UtcDateTime

    @model_validator(mode="after")
    def validate_boundaries(self) -> Self:
        if not (
            self.snapshot_start
            <= self.evaluation_start
            < self.evaluation_end
            == self.snapshot_end
        ):
            raise ValueError("Evaluation and Snapshot boundaries are inconsistent.")
        return self


class ProviderInstrumentIdentity(DomainModel):
    instrument_id: UUID
    instrument: InstrumentKey
    asset_type: Literal["etf"] = "etf"
    currency: Literal["USD"] = "USD"
    lot_size: Literal["1"] = "1"
    tick_size: Literal["0.01"] = "0.01"
    provider: Literal["tiingo"] = "tiingo"
    provider_symbol: NonEmptyStr
    provider_exchange_code: NonEmptyStr
    provider_start_date: date
    provider_end_date: date
    listing_date: date
    listing_available_before_scope: Literal[True] = True


class AnnualSessionExpectation(DomainModel):
    year: int = Field(ge=2009, le=2021)
    expected_sessions: int = Field(gt=0)


class CalendarIdentity(DomainModel):
    exchange: Literal["ARCX", "XNAS"]
    source: NonEmptyStr
    implementation_version: Literal[1] = 1
    library_version: NonEmptyStr
    authority_urls: tuple[NonEmptyStr, ...] = Field(min_length=1)
    calendar_hash: Sha256Hex
    expected_by_year: tuple[AnnualSessionExpectation, ...]
    special_closures: tuple[date, ...]
    early_closes: tuple[date, ...]
    dst_aware: Literal[True] = True


class InstrumentYearCoverage(DomainModel):
    instrument: InstrumentKey
    year: int = Field(ge=2009, le=2021)
    expected: int = Field(gt=0)
    received: int = Field(ge=0)
    missing: int = Field(ge=0)
    duplicate: int = Field(ge=0)
    invalid: int = Field(ge=0)
    coverage_ratio: Decimal = Field(ge=0, le=1)

    @model_validator(mode="after")
    def validate_counts(self) -> Self:
        if self.received + self.missing != self.expected:
            raise ValueError("Per-year coverage counts do not reconcile.")
        expected_ratio = Decimal(self.received) / Decimal(self.expected)
        if self.coverage_ratio != expected_ratio:
            raise ValueError("Per-year coverage ratio is inconsistent.")
        return self

    @property
    def complete(self) -> bool:
        return (
            self.received == self.expected
            and self.missing == 0
            and self.duplicate == 0
            and self.invalid == 0
            and self.coverage_ratio == Decimal("1")
        )


class CorporateActionComponent(DomainModel):
    instrument: InstrumentKey
    source: Literal["tiingo:eod:v1"] = "tiingo:eod:v1"
    content_hash: Sha256Hex
    total_count: int = Field(ge=0)
    cash_dividend_count: int = Field(ge=0)
    split_count: int = Field(ge=0)
    reverse_split_count: int = Field(ge=0)
    action_types: tuple[CorporateActionType, ...]
    unsupported_action_types: tuple[NonEmptyStr, ...] = ()
    explicit_component: Literal[True] = True
    accounting_expressible: bool

    @model_validator(mode="after")
    def validate_component(self) -> Self:
        if self.total_count != (
            self.cash_dividend_count + self.split_count + self.reverse_split_count
        ):
            raise ValueError("Corporate Action counts do not reconcile.")
        supported = {
            CorporateActionType.CASH_DIVIDEND,
            CorporateActionType.SPLIT,
            CorporateActionType.REVERSE_SPLIT,
        }
        if set(self.action_types) - supported:
            raise ValueError("Corporate Action component has an unsupported type.")
        if self.unsupported_action_types and self.accounting_expressible:
            raise ValueError("Unsupported Corporate Actions must block eligibility.")
        return self


class DatasetSnapshotReference(DomainModel):
    snapshot_id: UUID
    snapshot_hash: Sha256Hex
    start: UtcDateTime
    end: UtcDateTime
    instruments: tuple[InstrumentKey, InstrumentKey, InstrumentKey]
    adjustment: Literal[AdjustmentType.NONE] = AdjustmentType.NONE
    timeframe: Literal[Timeframe.ONE_DAY] = Timeframe.ONE_DAY


class WarmupEvidence(DomainModel):
    instrument: InstrumentKey
    evaluation_start: UtcDateTime
    last_five_session_timestamps: tuple[
        UtcDateTime, UtcDateTime, UtcDateTime, UtcDateTime, UtcDateTime
    ]
    sufficient: Literal[True] = True
    context_only: Literal[True] = True
    included_in_metrics: Literal[False] = False

    @model_validator(mode="after")
    def validate_warmup(self) -> Self:
        if tuple(sorted(self.last_five_session_timestamps)) != (
            self.last_five_session_timestamps
        ):
            raise ValueError("Warmup timestamps must be chronological.")
        if any(
            value >= self.evaluation_start
            for value in self.last_five_session_timestamps
        ):
            raise ValueError("Warmup must precede evaluation start.")
        return self


class HistoricalContaminationFact(DomainModel):
    period: NonEmptyStr
    instrument_scope: NonEmptyStr
    state: NonEmptyStr
    provenance: tuple[NonEmptyStr, ...] = Field(min_length=1)


class DatasetFoundationSideEffects(DomainModel):
    provider_calls: int = Field(ge=0)
    strategy_invocations: Literal[0] = 0
    benchmark_invocations: Literal[0] = 0
    backtest_run_delta: Literal[0] = 0
    metrics_delta: Literal[0] = 0
    governance_delta: Literal[0] = 0
    observation_delta: Literal[0] = 0
    production_side_effects: Literal[0] = 0


class IndependentResearchDatasetQualification(DomainModel):
    qualification_version: Literal[1] = INDEPENDENT_RESEARCH_DATASET_VERSION
    ledger_hash: Sha256Hex
    revision_registry_hash: Sha256Hex
    provider: Literal["tiingo"] = "tiingo"
    universe: tuple[InstrumentKey, InstrumentKey, InstrumentKey]
    acquisition_start: UtcDateTime
    acquisition_end: UtcDateTime
    development_range: DatasetEvaluationRange
    validation_range: DatasetEvaluationRange
    context_extension: ResearchDatasetContextExtension
    instrument_identities: tuple[
        ProviderInstrumentIdentity,
        ProviderInstrumentIdentity,
        ProviderInstrumentIdentity,
    ]
    calendar_identities: tuple[CalendarIdentity, CalendarIdentity]
    coverage: tuple[InstrumentYearCoverage, ...] = Field(min_length=39, max_length=39)
    corporate_actions: tuple[
        CorporateActionComponent,
        CorporateActionComponent,
        CorporateActionComponent,
    ]
    development_snapshot: DatasetSnapshotReference
    validation_snapshot: DatasetSnapshotReference
    development_revision_binding: CanonicalCorporateActionSnapshotBinding
    validation_revision_binding: CanonicalCorporateActionSnapshotBinding
    warmup: tuple[
        WarmupEvidence,
        WarmupEvidence,
        WarmupEvidence,
        WarmupEvidence,
        WarmupEvidence,
        WarmupEvidence,
    ]
    contamination: tuple[HistoricalContaminationFact, ...]
    development_eligibility: IndependentDatasetEligibility
    validation_eligibility: IndependentDatasetEligibility
    offline_reproducible: Literal[True]
    context_excluded_from_metrics: Literal[True]
    side_effects: DatasetFoundationSideEffects
    qualification_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_qualification(self) -> Self:
        identities = tuple(item.instrument for item in self.instrument_identities)
        if identities != self.universe or len(set(identities)) != 3:
            raise ValueError("Qualified universe identity is inconsistent.")
        coverage_keys = {(item.instrument, item.year) for item in self.coverage}
        expected_keys = {
            (instrument, year)
            for instrument in self.universe
            for year in range(2009, 2022)
        }
        if coverage_keys != expected_keys or not all(
            item.complete for item in self.coverage
        ):
            raise ValueError("Per-Instrument/year coverage is incomplete.")
        if (
            self.development_revision_binding.registry_hash
            != self.revision_registry_hash
            or self.validation_revision_binding.registry_hash
            != self.revision_registry_hash
        ):
            raise ValueError("Revision binding Registry identity changed.")
        if (
            self.development_revision_binding.snapshot_hash
            != self.development_snapshot.snapshot_hash
            or self.validation_revision_binding.snapshot_hash
            != self.validation_snapshot.snapshot_hash
        ):
            raise ValueError("Revision binding Snapshot identity changed.")
        if {item.instrument for item in self.corporate_actions} != set(self.universe):
            raise ValueError("Every Instrument needs a Corporate Action component.")
        if not all(item.accounting_expressible for item in self.corporate_actions):
            raise ValueError("Unsupported Corporate Actions block qualification.")
        if self.development_eligibility is not (
            IndependentDatasetEligibility.ELIGIBLE_FOR_HYPOTHESIS_RESEARCH
        ):
            raise ValueError("Development Dataset is not research-eligible.")
        if self.validation_eligibility is not (
            IndependentDatasetEligibility.ELIGIBLE_FOR_HYPOTHESIS_VALIDATION
        ):
            raise ValueError("Validation Dataset is not validation-eligible.")
        if self.qualification_hash != compute_qualification_hash(self):
            raise ValueError("Independent Dataset qualification hash is inconsistent.")
        return self


class ResearchDatasetFoundationBinding(DomainModel):
    binding_version: Literal[1] = 1
    ledger_hash: Sha256Hex
    development_snapshot_hash: Sha256Hex
    validation_snapshot_hash: Sha256Hex
    qualification_hash: Sha256Hex
    revision_registry_hash: Sha256Hex
    development_revision_binding_hash: Sha256Hex
    validation_revision_binding_hash: Sha256Hex
    binding_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        ledger_hash: str,
        development_snapshot_hash: str,
        validation_snapshot_hash: str,
        qualification_hash: str,
        revision_registry_hash: str,
        development_revision_binding_hash: str,
        validation_revision_binding_hash: str,
    ) -> ResearchDatasetFoundationBinding:
        payload = {
            "binding_version": 1,
            "development_snapshot_hash": development_snapshot_hash,
            "ledger_hash": ledger_hash,
            "qualification_hash": qualification_hash,
            "revision_registry_hash": revision_registry_hash,
            "development_revision_binding_hash": (
                development_revision_binding_hash
            ),
            "validation_revision_binding_hash": (
                validation_revision_binding_hash
            ),
            "validation_snapshot_hash": validation_snapshot_hash,
        }
        return cls(**payload, binding_hash=_hash(payload))  # type: ignore[arg-type]

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        if self.binding_hash != compute_binding_hash(self):
            raise ValueError(
                "Research Dataset Foundation binding hash is inconsistent."
            )
        return self


def _hash(value: object) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def qualification_document(
    value: IndependentResearchDatasetQualification,
) -> dict[str, object]:
    document = value.model_dump(mode="json", exclude={"qualification_hash"})
    development = document["development_snapshot"]
    validation = document["validation_snapshot"]
    if isinstance(development, dict):
        development.pop("snapshot_id", None)
    if isinstance(validation, dict):
        validation.pop("snapshot_id", None)
    return document


def compute_qualification_hash(
    value: IndependentResearchDatasetQualification,
) -> str:
    return _hash(qualification_document(value))


def compute_binding_hash(value: ResearchDatasetFoundationBinding) -> str:
    return _hash(value.model_dump(mode="json", exclude={"binding_hash"}))
