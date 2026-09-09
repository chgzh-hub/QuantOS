"""Immutable M1-13 qualification and Protocol-to-Snapshot binding contracts."""

from __future__ import annotations

import hashlib
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal, Self, cast
from uuid import UUID, uuid4

from pydantic import Field, model_validator

from quantos.core.enums import AdjustmentType, CorporateActionType, Timeframe
from quantos.core.models.base import DomainModel
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.holdout_models import (
    HOLDOUT_END,
    HOLDOUT_START,
    HoldoutInstrument,
    HoldoutObservationState,
    HoldoutReservationState,
)

HOLDOUT_DATASET_QUALIFICATION_VERSION: Literal[1] = 1
BOUND_HOLDOUT_DATASET_VERSION: Literal[1] = 1
HOLDOUT_DATASET_ARTIFACT_SCHEMA_VERSION: Literal[1] = 1
EXPECTED_WARMUP_TIMESTAMPS = (
    datetime.fromisoformat("2024-12-24T18:00:00+00:00"),
    datetime.fromisoformat("2024-12-26T21:00:00+00:00"),
    datetime.fromisoformat("2024-12-27T21:00:00+00:00"),
    datetime.fromisoformat("2024-12-30T21:00:00+00:00"),
    datetime.fromisoformat("2024-12-31T21:00:00+00:00"),
)
SUPPORTED_HOLDOUT_ACTION_TYPES = frozenset(
    {
        CorporateActionType.CASH_DIVIDEND,
        CorporateActionType.SPLIT,
        CorporateActionType.REVERSE_SPLIT,
    }
)


class HoldoutDatasetEligibility(StrEnum):
    ELIGIBLE_FOR_ECONOMIC_BACKTEST_RESEARCH = "eligible_for_economic_backtest_research"
    BLOCKED = "blocked"


class HoldoutDatasetQualification(DomainModel):
    """Coverage-only qualification; no strategy or performance inputs exist."""

    qualification_id: UUID = Field(default_factory=uuid4)
    qualification_version: Literal[1] = HOLDOUT_DATASET_QUALIFICATION_VERSION
    created_at: UtcDateTime
    created_by: NonEmptyStr
    protocol_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    provider: Literal["tiingo"] = "tiingo"
    provider_adapter_version: Literal[1] = 1
    instrument: HoldoutInstrument = Field(default_factory=HoldoutInstrument)
    start: UtcDateTime = HOLDOUT_START
    end: UtcDateTime = HOLDOUT_END
    timeframe: Literal[Timeframe.ONE_DAY] = Timeframe.ONE_DAY
    adjustment: Literal[AdjustmentType.NONE] = AdjustmentType.NONE
    expected_sessions: int = Field(gt=0)
    received_sessions: int = Field(ge=0)
    missing_count: int = Field(ge=0)
    duplicate_count: int = Field(ge=0)
    invalid_count: int = Field(ge=0)
    coverage_ratio: Decimal = Field(ge=0, le=1)
    calendar_source: NonEmptyStr
    calendar_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    calendar_integrity: bool
    instrument_integrity: bool
    corporate_action_count: int = Field(ge=0)
    cash_dividend_count: int = Field(ge=0)
    split_count: int = Field(ge=0)
    unsupported_action_count: int = Field(ge=0)
    action_types: tuple[CorporateActionType, ...]
    action_component_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    authoritative_action_component: bool
    snapshot_id: UUID
    snapshot_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    snapshot_integrity: bool
    warmup_required: Literal[5] = 5
    warmup_timestamps: tuple[UtcDateTime, ...] = Field(min_length=5, max_length=5)
    offline_reproducible: bool
    protocol_integrity: bool
    eligibility: HoldoutDatasetEligibility
    qualification_hash: str = Field(pattern=r"^[0-9a-f]{64}$")

    @classmethod
    def create(cls, **values: object) -> HoldoutDatasetQualification:
        provisional = cls.model_construct(
            **cast(Any, values), qualification_hash="0" * 64
        )
        return cls.model_validate(
            {
                **values,
                "qualification_hash": compute_holdout_qualification_hash(provisional),
            }
        )

    @model_validator(mode="after")
    def validate_qualification(self) -> Self:
        supported = set(self.action_types).issubset(SUPPORTED_HOLDOUT_ACTION_TYPES)
        exact_counts = (
            self.received_sessions == self.expected_sessions
            and self.missing_count == 0
            and self.duplicate_count == 0
            and self.invalid_count == 0
            and self.coverage_ratio == Decimal("1")
        )
        exact_actions = (
            self.corporate_action_count
            == self.cash_dividend_count
            + self.split_count
            + self.unsupported_action_count
        )
        exact_scope = (
            self.start == HOLDOUT_START
            and self.end == HOLDOUT_END
            and self.instrument == HoldoutInstrument()
        )
        exact_warmup = self.warmup_timestamps == EXPECTED_WARMUP_TIMESTAMPS and all(
            timestamp < HOLDOUT_START for timestamp in self.warmup_timestamps
        )
        all_gates = (
            exact_scope
            and exact_counts
            and exact_actions
            and supported
            and self.unsupported_action_count == 0
            and self.calendar_integrity
            and self.instrument_integrity
            and self.authoritative_action_component
            and self.snapshot_integrity
            and exact_warmup
            and self.offline_reproducible
            and self.protocol_integrity
        )
        expected_eligibility = (
            HoldoutDatasetEligibility.ELIGIBLE_FOR_ECONOMIC_BACKTEST_RESEARCH
            if all_gates
            else HoldoutDatasetEligibility.BLOCKED
        )
        if self.eligibility is not expected_eligibility:
            raise ValueError("Holdout Dataset eligibility is inconsistent.")
        if self.qualification_hash != compute_holdout_qualification_hash(self):
            raise ValueError("Holdout Dataset qualification hash is inconsistent.")
        return self


def holdout_qualification_document(
    qualification: HoldoutDatasetQualification,
) -> dict[str, object]:
    return qualification.model_dump(
        mode="json",
        exclude={
            "qualification_id",
            "created_at",
            "created_by",
            "snapshot_id",
            "qualification_hash",
        },
    )


def compute_holdout_qualification_hash(
    qualification: HoldoutDatasetQualification,
) -> str:
    return hashlib.sha256(
        canonical_json_bytes(holdout_qualification_document(qualification))
    ).hexdigest()


class BoundHoldoutDataset(DomainModel):
    """Deterministic binding of a frozen Protocol to qualified dataset content."""

    binding_id: UUID = Field(default_factory=uuid4)
    binding_version: Literal[1] = BOUND_HOLDOUT_DATASET_VERSION
    created_at: UtcDateTime
    created_by: NonEmptyStr
    protocol_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    snapshot_id: UUID
    snapshot_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    qualification_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    initial_state: Literal[HoldoutObservationState.NOT_FETCHED] = (
        HoldoutObservationState.NOT_FETCHED
    )
    final_state: Literal[HoldoutObservationState.FETCHED_NOT_EVALUATED] = (
        HoldoutObservationState.FETCHED_NOT_EVALUATED
    )
    reservation_state: Literal[HoldoutReservationState.RESERVED_UNOBSERVED] = (
        HoldoutReservationState.RESERVED_UNOBSERVED
    )
    bound_dataset_hash: str = Field(pattern=r"^[0-9a-f]{64}$")

    @classmethod
    def create(
        cls,
        *,
        qualification: HoldoutDatasetQualification,
        created_at: datetime,
        created_by: str,
    ) -> BoundHoldoutDataset:
        values: dict[str, object] = {
            "binding_id": uuid4(),
            "binding_version": BOUND_HOLDOUT_DATASET_VERSION,
            "created_at": created_at,
            "created_by": created_by,
            "protocol_hash": qualification.protocol_hash,
            "snapshot_id": qualification.snapshot_id,
            "snapshot_hash": qualification.snapshot_hash,
            "qualification_hash": qualification.qualification_hash,
            "initial_state": HoldoutObservationState.NOT_FETCHED,
            "final_state": HoldoutObservationState.FETCHED_NOT_EVALUATED,
            "reservation_state": HoldoutReservationState.RESERVED_UNOBSERVED,
        }
        provisional = cls.model_construct(
            **cast(Any, values), bound_dataset_hash="0" * 64
        )
        values["bound_dataset_hash"] = compute_bound_holdout_dataset_hash(provisional)
        return cls.model_validate(values)

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        if self.bound_dataset_hash != compute_bound_holdout_dataset_hash(self):
            raise ValueError("Bound Holdout Dataset hash is inconsistent.")
        return self


def bound_holdout_dataset_document(binding: BoundHoldoutDataset) -> dict[str, object]:
    return binding.model_dump(
        mode="json",
        exclude={
            "binding_id",
            "created_at",
            "created_by",
            "snapshot_id",
            "bound_dataset_hash",
        },
    )


def compute_bound_holdout_dataset_hash(binding: BoundHoldoutDataset) -> str:
    return hashlib.sha256(
        canonical_json_bytes(bound_holdout_dataset_document(binding))
    ).hexdigest()


class HoldoutDatasetLockArtifact(DomainModel):
    schema_version: Literal[1] = HOLDOUT_DATASET_ARTIFACT_SCHEMA_VERSION
    qualification: HoldoutDatasetQualification
    binding: BoundHoldoutDataset
    artifact_hash: str = Field(pattern=r"^[0-9a-f]{64}$")

    @classmethod
    def create(
        cls,
        qualification: HoldoutDatasetQualification,
        binding: BoundHoldoutDataset,
    ) -> HoldoutDatasetLockArtifact:
        values: dict[str, object] = {
            "schema_version": HOLDOUT_DATASET_ARTIFACT_SCHEMA_VERSION,
            "qualification": qualification,
            "binding": binding,
        }
        provisional = cls.model_construct(**cast(Any, values), artifact_hash="0" * 64)
        values["artifact_hash"] = compute_holdout_dataset_artifact_hash(provisional)
        return cls.model_validate(values)

    @model_validator(mode="after")
    def validate_artifact(self) -> Self:
        if (
            self.binding.protocol_hash != self.qualification.protocol_hash
            or self.binding.snapshot_hash != self.qualification.snapshot_hash
            or self.binding.qualification_hash != self.qualification.qualification_hash
        ):
            raise ValueError("Holdout Dataset binding is inconsistent.")
        if self.artifact_hash != compute_holdout_dataset_artifact_hash(self):
            raise ValueError("Holdout Dataset artifact hash is inconsistent.")
        return self


def compute_holdout_dataset_artifact_hash(
    artifact: HoldoutDatasetLockArtifact,
) -> str:
    document = artifact.model_dump(mode="json", exclude={"artifact_hash"})
    return hashlib.sha256(canonical_json_bytes(document)).hexdigest()
