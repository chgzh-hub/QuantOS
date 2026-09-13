"""Immutable historical-provider revision governance contracts."""

from __future__ import annotations

import hashlib
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID, uuid5

from pydantic import Field, StringConstraints, field_validator, model_validator

from quantos.core.enums import CorporateActionType
from quantos.core.models.base import DomainModel
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.data.snapshot.hashing import canonical_json_bytes

Sha256Hex = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]

HISTORICAL_REVISION_GOVERNANCE_VERSION: Literal[1] = 1
_IDENTITY_NAMESPACE = UUID("665bf27d-7dde-4aef-a5ed-cd3f70872d8d")
_OBSERVATION_NAMESPACE = UUID("cc0d6a1d-36d2-4796-9f68-9b9c3db74820")
_CONFLICT_NAMESPACE = UUID("bf5a2bdd-b26a-4208-a42f-31718a4d5644")
_REVIEW_NAMESPACE = UUID("b6b86543-8dcf-4b3a-b0ca-101181a1187a")
_EVIDENCE_NAMESPACE = UUID("b025236d-fc08-440b-9b61-177a37ef1c83")


def _hash(value: object) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()

_SECRET_MARKERS = (
    "apikey=",
    "api_key=",
    "token=",
    "authorization:",
    "password=",
    "secret=",
    "bearer ",
)



class RevisionConflictType(StrEnum):
    VALUE_REVISION = "VALUE_REVISION"
    DATE_REVISION = "DATE_REVISION"
    STATUS_REVISION = "STATUS_REVISION"
    CANCELLATION = "CANCELLATION"
    DUPLICATE_SOURCE = "DUPLICATE_SOURCE"
    UNSUPPORTED_REVISION = "UNSUPPORTED_REVISION"
    UNKNOWN = "UNKNOWN"


class RevisionConflictStatus(StrEnum):
    OPEN = "OPEN"
    REVIEWED = "REVIEWED"
    UNRESOLVED = "UNRESOLVED"


class ReviewDecision(StrEnum):
    CONFIRM_EXISTING = "CONFIRM_EXISTING"
    ACCEPT_REVISION = "ACCEPT_REVISION"
    UNRESOLVED = "UNRESOLVED"


class CorporateActionObservationStatus(StrEnum):
    ACTIVE = "ACTIVE"
    CANCELLED = "CANCELLED"


class VerificationSourceType(StrEnum):
    ISSUER = "ISSUER"
    EXCHANGE = "EXCHANGE"
    OFFICIAL_FILING = "OFFICIAL_FILING"
    PROVIDER_DETAIL = "PROVIDER_DETAIL"


class CorporateActionLogicalIdentity(DomainModel):
    """Stable action identity whose hash excludes all economic values."""

    logical_action_id: Sha256Hex
    instrument_id: UUID
    symbol: NonEmptyStr
    exchange: NonEmptyStr
    action_type: CorporateActionType
    anchor_ex_date: date
    distribution_kind: NonEmptyStr
    distribution_sequence: int = Field(ge=1)

    @staticmethod
    def _document(
        *,
        instrument_id: UUID,
        symbol: str,
        exchange: str,
        action_type: CorporateActionType,
        anchor_ex_date: date,
        distribution_kind: str,
        distribution_sequence: int,
    ) -> dict[str, object]:
        return {
            "instrument_id": str(instrument_id),
            "symbol": symbol.strip().upper(),
            "exchange": exchange.strip().upper(),
            "action_type": action_type.value,
            "anchor_ex_date": anchor_ex_date.isoformat(),
            "distribution_kind": distribution_kind.strip().lower(),
            "distribution_sequence": distribution_sequence,
        }

    @classmethod
    def create(
        cls,
        *,
        instrument_id: UUID,
        symbol: str,
        exchange: str,
        action_type: CorporateActionType,
        anchor_ex_date: date,
        distribution_kind: str,
        distribution_sequence: int,
    ) -> CorporateActionLogicalIdentity:
        document = cls._document(
            instrument_id=instrument_id,
            symbol=symbol,
            exchange=exchange,
            action_type=action_type,
            anchor_ex_date=anchor_ex_date,
            distribution_kind=distribution_kind,
            distribution_sequence=distribution_sequence,
        )
        return cls(
            logical_action_id=_hash(document),
            instrument_id=instrument_id,
            symbol=symbol.strip().upper(),
            exchange=exchange.strip().upper(),
            action_type=action_type,
            anchor_ex_date=anchor_ex_date,
            distribution_kind=distribution_kind.strip().lower(),
            distribution_sequence=distribution_sequence,
        )

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        document = self._document(
            instrument_id=self.instrument_id,
            symbol=self.symbol,
            exchange=self.exchange,
            action_type=self.action_type,
            anchor_ex_date=self.anchor_ex_date,
            distribution_kind=self.distribution_kind,
            distribution_sequence=self.distribution_sequence,
        )
        if self.logical_action_id != _hash(document):
            raise ValueError("Logical Corporate Action identity hash is inconsistent.")
        return self


class CorporateActionEconomicFields(DomainModel):
    """Versionable economic facts; financial values always use Decimal."""

    ex_date: date
    record_date: date | None = None
    payment_date: date | None = None
    cash_amount: Decimal | None = None
    ratio_numerator: Decimal | None = None
    ratio_denominator: Decimal | None = None
    currency: str | None = None
    status: CorporateActionObservationStatus = CorporateActionObservationStatus.ACTIVE

    @field_validator(
        "cash_amount", "ratio_numerator", "ratio_denominator", mode="before"
    )
    @classmethod
    def reject_float(cls, value: object) -> object:
        if isinstance(value, (float, bool)):
            raise ValueError("Corporate Action economic values must use Decimal.")
        return value

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().upper()
        if len(normalized) != 3 or not normalized.isalpha():
            raise ValueError("currency must be a three-letter code")
        return normalized

    @model_validator(mode="after")
    def validate_values(self) -> Self:
        if self.cash_amount is not None and self.cash_amount <= 0:
            raise ValueError("cash_amount must be positive")
        ratios = (self.ratio_numerator, self.ratio_denominator)
        if (ratios[0] is None) != (ratios[1] is None):
            raise ValueError("ratio fields must appear together")
        if any(value is not None and value <= 0 for value in ratios):
            raise ValueError("ratio fields must be positive")
        return self


def _observation_document(
    *,
    provider: str,
    provider_dataset: str,
    logical_identity: CorporateActionLogicalIdentity,
    observed_fields: CorporateActionEconomicFields,
    source_payload_hash: str,
    adapter_version: str,
) -> dict[str, object]:
    return {
        "provider": provider.strip().lower(),
        "provider_dataset": provider_dataset.strip(),
        "logical_identity": logical_identity.model_dump(mode="json"),
        "observed_fields": observed_fields.model_dump(mode="json"),
        "source_payload_hash": source_payload_hash,
        "adapter_version": adapter_version.strip(),
    }


class ProviderObservation(DomainModel):
    observation_id: UUID
    provider: NonEmptyStr
    provider_dataset: NonEmptyStr
    logical_identity: CorporateActionLogicalIdentity
    observed_fields: CorporateActionEconomicFields
    retrieved_at: UtcDateTime
    source_payload_hash: Sha256Hex
    adapter_version: NonEmptyStr
    observation_hash: Sha256Hex
    @field_validator("provider", "provider_dataset", "adapter_version")
    @classmethod
    def reject_secret_provenance(cls, value: str) -> str:
        if any(marker in value.casefold() for marker in _SECRET_MARKERS):
            raise ValueError("Provider provenance must not contain credentials.")
        return value


    @classmethod
    def create(
        cls,
        *,
        provider: str,
        provider_dataset: str,
        logical_identity: CorporateActionLogicalIdentity,
        observed_fields: CorporateActionEconomicFields,
        retrieved_at: UtcDateTime,
        source_payload_hash: str,
        adapter_version: str,
    ) -> ProviderObservation:
        document = _observation_document(
            provider=provider,
            provider_dataset=provider_dataset,
            logical_identity=logical_identity,
            observed_fields=observed_fields,
            source_payload_hash=source_payload_hash,
            adapter_version=adapter_version,
        )
        observation_hash = _hash(document)
        return cls(
            observation_id=uuid5(_OBSERVATION_NAMESPACE, observation_hash),
            provider=provider.strip().lower(),
            provider_dataset=provider_dataset.strip(),
            logical_identity=logical_identity,
            observed_fields=observed_fields,
            retrieved_at=retrieved_at,
            source_payload_hash=source_payload_hash,
            adapter_version=adapter_version.strip(),
            observation_hash=observation_hash,
        )

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        expected = _hash(
            _observation_document(
                provider=self.provider,
                provider_dataset=self.provider_dataset,
                logical_identity=self.logical_identity,
                observed_fields=self.observed_fields,
                source_payload_hash=self.source_payload_hash,
                adapter_version=self.adapter_version,
            )
        )
        if (
            self.observation_hash != expected
            or self.observation_id != uuid5(_OBSERVATION_NAMESPACE, expected)
        ):
            raise ValueError("Provider Observation identity is inconsistent.")
        return self


def _evidence_document(
    *,
    source_name: str,
    source_type: VerificationSourceType,
    source_location: str,
    document_identity: str,
    document_as_of: str,
    logical_action_id: str,
    verified_fields: CorporateActionEconomicFields,
    source_document_hash: str,
) -> dict[str, object]:
    return {
        "source_name": source_name.strip(),
        "source_type": source_type.value,
        "source_location": source_location.strip(),
        "document_identity": document_identity.strip(),
        "document_as_of": document_as_of.strip(),
        "logical_action_id": logical_action_id,
        "verified_fields": verified_fields.model_dump(mode="json"),
        "source_document_hash": source_document_hash,
    }


class VerificationEvidence(DomainModel):
    evidence_id: UUID
    source_name: NonEmptyStr
    source_type: VerificationSourceType
    source_location: NonEmptyStr
    document_identity: NonEmptyStr
    document_as_of: NonEmptyStr
    retrieved_at: UtcDateTime
    logical_action_id: Sha256Hex
    verified_fields: CorporateActionEconomicFields
    source_document_hash: Sha256Hex
    normalized_evidence_hash: Sha256Hex

    @field_validator("source_location", "document_identity", "document_as_of")
    @classmethod
    def reject_secret_source(cls, value: str) -> str:
        if any(marker in value.casefold() for marker in _SECRET_MARKERS):
            raise ValueError("Verification provenance must not contain credentials.")
        return value

    @classmethod
    def create(
        cls,
        *,
        source_name: str,
        source_type: VerificationSourceType,
        source_location: str,
        document_identity: str,
        document_as_of: str,
        retrieved_at: UtcDateTime,
        logical_action_id: str,
        verified_fields: CorporateActionEconomicFields,
        source_document_hash: str,
    ) -> VerificationEvidence:
        document = _evidence_document(
            source_name=source_name,
            source_type=source_type,
            source_location=source_location,
            document_identity=document_identity,
            document_as_of=document_as_of,
            logical_action_id=logical_action_id,
            verified_fields=verified_fields,
            source_document_hash=source_document_hash,
        )
        evidence_hash = _hash(document)
        return cls(
            evidence_id=uuid5(_EVIDENCE_NAMESPACE, evidence_hash),
            source_name=source_name.strip(),
            source_type=source_type,
            source_location=source_location.strip(),
            document_identity=document_identity.strip(),
            document_as_of=document_as_of.strip(),
            retrieved_at=retrieved_at,
            logical_action_id=logical_action_id,
            verified_fields=verified_fields,
            source_document_hash=source_document_hash,
            normalized_evidence_hash=evidence_hash,
        )

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        expected = _hash(
            _evidence_document(
                source_name=self.source_name,
                source_type=self.source_type,
                source_location=self.source_location,
                document_identity=self.document_identity,
                document_as_of=self.document_as_of,
                logical_action_id=self.logical_action_id,
                verified_fields=self.verified_fields,
                source_document_hash=self.source_document_hash,
            )
        )
        if self.normalized_evidence_hash != expected or self.evidence_id != uuid5(
            _EVIDENCE_NAMESPACE, expected
        ):
            raise ValueError("Verification Evidence identity is inconsistent.")
        return self


def _conflict_document(
    *,
    logical_action_id: str,
    old_observation_id: UUID,
    old_canonical_hash: str,
    new_observation_id: UUID,
    differing_fields: tuple[str, ...],
    conflict_type: RevisionConflictType,
) -> dict[str, object]:
    return {
        "logical_action_id": logical_action_id,
        "old_observation_id": str(old_observation_id),
        "old_canonical_hash": old_canonical_hash,
        "new_observation_id": str(new_observation_id),
        "differing_fields": tuple(sorted(set(differing_fields))),
        "conflict_type": conflict_type.value,
    }


class RevisionConflict(DomainModel):
    conflict_id: UUID
    logical_action_id: Sha256Hex
    old_observation_id: UUID
    old_canonical_hash: Sha256Hex
    new_observation_id: UUID
    differing_fields: tuple[NonEmptyStr, ...] = Field(min_length=1)
    conflict_type: RevisionConflictType
    detected_at: UtcDateTime
    status: RevisionConflictStatus = RevisionConflictStatus.OPEN
    review_id: UUID | None = None
    conflict_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        logical_action_id: str,
        old_observation_id: UUID,
        old_canonical_hash: str,
        new_observation_id: UUID,
        differing_fields: tuple[str, ...],
        conflict_type: RevisionConflictType,
        detected_at: UtcDateTime,
        status: RevisionConflictStatus = RevisionConflictStatus.OPEN,
        review_id: UUID | None = None,
    ) -> RevisionConflict:
        document = _conflict_document(
            logical_action_id=logical_action_id,
            old_observation_id=old_observation_id,
            old_canonical_hash=old_canonical_hash,
            new_observation_id=new_observation_id,
            differing_fields=differing_fields,
            conflict_type=conflict_type,
        )
        conflict_hash = _hash(document)
        return cls(
            conflict_id=uuid5(_CONFLICT_NAMESPACE, conflict_hash),
            logical_action_id=logical_action_id,
            old_observation_id=old_observation_id,
            old_canonical_hash=old_canonical_hash,
            new_observation_id=new_observation_id,
            differing_fields=tuple(sorted(set(differing_fields))),
            conflict_type=conflict_type,
            detected_at=detected_at,
            status=status,
            review_id=review_id,
            conflict_hash=conflict_hash,
        )

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        expected = _hash(
            _conflict_document(
                logical_action_id=self.logical_action_id,
                old_observation_id=self.old_observation_id,
                old_canonical_hash=self.old_canonical_hash,
                new_observation_id=self.new_observation_id,
                differing_fields=self.differing_fields,
                conflict_type=self.conflict_type,
            )
        )
        if (
            self.conflict_hash != expected
            or self.conflict_id != uuid5(_CONFLICT_NAMESPACE, expected)
        ):
            raise ValueError("Revision Conflict identity is inconsistent.")
        if self.status is RevisionConflictStatus.OPEN and self.review_id is not None:
            raise ValueError("Open conflict cannot reference a review.")
        return self


def _review_document(
    *,
    conflict_id: UUID,
    decision: ReviewDecision,
    verification_evidence_ids: tuple[UUID, ...],
    reviewed_by: str,
    rationale: str,
) -> dict[str, object]:
    return {
        "conflict_id": str(conflict_id),
        "decision": decision.value,
        "verification_evidence_ids": [
            str(item)
            for item in sorted(set(verification_evidence_ids), key=str)
        ],
        "reviewed_by": reviewed_by.strip(),
        "rationale": rationale.strip(),
    }


class RevisionReview(DomainModel):
    review_id: UUID
    conflict_id: UUID
    decision: ReviewDecision
    verification_evidence_ids: tuple[UUID, ...]
    reviewed_by: NonEmptyStr
    reviewed_at: UtcDateTime
    rationale: NonEmptyStr
    review_hash: Sha256Hex

    @field_validator("reviewed_by", "rationale")
    @classmethod
    def reject_secret_review(cls, value: str) -> str:
        if any(marker in value.casefold() for marker in _SECRET_MARKERS):
            raise ValueError("Review provenance must not contain credentials.")
        return value

    @classmethod
    def create(
        cls,
        *,
        conflict_id: UUID,
        decision: ReviewDecision,
        verification_evidence_ids: tuple[UUID, ...],
        reviewed_by: str,
        reviewed_at: UtcDateTime,
        rationale: str,
    ) -> RevisionReview:
        document = _review_document(
            conflict_id=conflict_id,
            decision=decision,
            verification_evidence_ids=verification_evidence_ids,
            reviewed_by=reviewed_by,
            rationale=rationale,
        )
        review_hash = _hash(document)
        return cls(
            review_id=uuid5(_REVIEW_NAMESPACE, review_hash),
            conflict_id=conflict_id,
            decision=decision,
            verification_evidence_ids=tuple(
                sorted(set(verification_evidence_ids), key=str)
            ),
            reviewed_by=reviewed_by.strip(),
            reviewed_at=reviewed_at,
            rationale=rationale.strip(),
            review_hash=review_hash,
        )

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        expected = _hash(
            _review_document(
                conflict_id=self.conflict_id,
                decision=self.decision,
                verification_evidence_ids=self.verification_evidence_ids,
                reviewed_by=self.reviewed_by,
                rationale=self.rationale,
            )
        )
        if self.review_hash != expected or self.review_id != uuid5(
            _REVIEW_NAMESPACE, expected
        ):
            raise ValueError("Revision Review identity is inconsistent.")
        return self


def _canonical_document(
    *,
    logical_action_id: str,
    canonical_version: int,
    economic_fields: CorporateActionEconomicFields,
    selected_observation_ids: tuple[UUID, ...],
    verification_evidence_ids: tuple[UUID, ...],
    review_decision: ReviewDecision,
    effective_provenance: tuple[str, ...],
    supersedes_version: int | None,
    supersedes_canonical_hash: str | None,
) -> dict[str, object]:
    return {
        "logical_action_id": logical_action_id,
        "canonical_version": canonical_version,
        "economic_fields": economic_fields.model_dump(mode="json"),
        "selected_observation_ids": [
            str(item) for item in sorted(set(selected_observation_ids), key=str)
        ],
        "verification_evidence_ids": [
            str(item)
            for item in sorted(set(verification_evidence_ids), key=str)
        ],
        "review_decision": review_decision.value,
        "effective_provenance": sorted(set(effective_provenance)),
        "supersedes_version": supersedes_version,
        "supersedes_canonical_hash": supersedes_canonical_hash,
    }


class CanonicalCorporateActionVersion(DomainModel):
    logical_action_id: Sha256Hex
    canonical_version: int = Field(ge=1)
    economic_fields: CorporateActionEconomicFields
    selected_observation_ids: tuple[UUID, ...] = Field(min_length=1)
    verification_evidence_ids: tuple[UUID, ...] = ()
    review_decision: ReviewDecision
    effective_provenance: tuple[NonEmptyStr, ...] = Field(min_length=1)
    supersedes_version: int | None = Field(default=None, ge=1)
    supersedes_canonical_hash: Sha256Hex | None = None
    canonical_hash: Sha256Hex

    @field_validator("effective_provenance")
    @classmethod
    def reject_secret_effective_provenance(
        cls, value: tuple[str, ...]
    ) -> tuple[str, ...]:
        if any(
            marker in item.casefold() for item in value for marker in _SECRET_MARKERS
        ):
            raise ValueError("Canonical provenance must not contain credentials.")
        return value
    @classmethod
    def create(
        cls,
        *,
        logical_action_id: str,
        canonical_version: int,
        economic_fields: CorporateActionEconomicFields,
        selected_observation_ids: tuple[UUID, ...],
        verification_evidence_ids: tuple[UUID, ...] = (),
        review_decision: ReviewDecision,
        effective_provenance: tuple[str, ...],
        supersedes_version: int | None = None,
        supersedes_canonical_hash: str | None = None,
    ) -> CanonicalCorporateActionVersion:
        document = _canonical_document(
            logical_action_id=logical_action_id,
            canonical_version=canonical_version,
            economic_fields=economic_fields,
            selected_observation_ids=selected_observation_ids,
            verification_evidence_ids=verification_evidence_ids,
            review_decision=review_decision,
            effective_provenance=effective_provenance,
            supersedes_version=supersedes_version,
            supersedes_canonical_hash=supersedes_canonical_hash,
        )
        return cls(
            logical_action_id=logical_action_id,
            canonical_version=canonical_version,
            economic_fields=economic_fields,
            selected_observation_ids=tuple(
                sorted(set(selected_observation_ids), key=str)
            ),
            verification_evidence_ids=tuple(
                sorted(set(verification_evidence_ids), key=str)
            ),
            review_decision=review_decision,
            effective_provenance=tuple(sorted(set(effective_provenance))),
            supersedes_version=supersedes_version,
            supersedes_canonical_hash=supersedes_canonical_hash,
            canonical_hash=_hash(document),
        )

    @model_validator(mode="after")
    def validate_version(self) -> Self:
        if self.canonical_version == 1:
            if self.supersedes_version is not None or self.supersedes_canonical_hash:
                raise ValueError("Canonical v1 cannot supersede another version.")
        elif (
            self.supersedes_version != self.canonical_version - 1
            or self.supersedes_canonical_hash is None
        ):
            raise ValueError("Canonical revision must supersede the prior version.")
        document = _canonical_document(
            logical_action_id=self.logical_action_id,
            canonical_version=self.canonical_version,
            economic_fields=self.economic_fields,
            selected_observation_ids=self.selected_observation_ids,
            verification_evidence_ids=self.verification_evidence_ids,
            review_decision=self.review_decision,
            effective_provenance=self.effective_provenance,
            supersedes_version=self.supersedes_version,
            supersedes_canonical_hash=self.supersedes_canonical_hash,
        )
        if self.canonical_hash != _hash(document):
            raise ValueError("Canonical Corporate Action hash is inconsistent.")
        return self


class CanonicalActionVersionReference(DomainModel):
    logical_action_id: Sha256Hex
    canonical_version: int = Field(ge=1)
    canonical_hash: Sha256Hex


class CanonicalCorporateActionSnapshotBinding(DomainModel):
    binding_version: Literal[1] = 1
    snapshot_hash: Sha256Hex
    registry_hash: Sha256Hex
    action_versions: tuple[CanonicalActionVersionReference, ...]
    binding_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        snapshot_hash: str,
        registry_hash: str,
        action_versions: tuple[CanonicalActionVersionReference, ...],
    ) -> CanonicalCorporateActionSnapshotBinding:
        ordered = tuple(
            sorted(
                action_versions,
                key=lambda item: (item.logical_action_id, item.canonical_version),
            )
        )
        document = {
            "binding_version": 1,
            "snapshot_hash": snapshot_hash,
            "registry_hash": registry_hash,
            "action_versions": [item.model_dump(mode="json") for item in ordered],
        }
        return cls(**document, binding_hash=_hash(document))  # type: ignore[arg-type]

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        ordered = tuple(
            sorted(
                self.action_versions,
                key=lambda item: (item.logical_action_id, item.canonical_version),
            )
        )
        document = {
            "binding_version": self.binding_version,
            "snapshot_hash": self.snapshot_hash,
            "registry_hash": self.registry_hash,
            "action_versions": [item.model_dump(mode="json") for item in ordered],
        }
        if self.action_versions != ordered or self.binding_hash != _hash(document):
            raise ValueError("Canonical Corporate Action binding is inconsistent.")
        return self


def _registry_document(
    *,
    governance_version: int,
    observations: tuple[ProviderObservation, ...],
    verification_evidence: tuple[VerificationEvidence, ...],
    conflicts: tuple[RevisionConflict, ...],
    reviews: tuple[RevisionReview, ...],
    canonical_versions: tuple[CanonicalCorporateActionVersion, ...],
) -> dict[str, object]:
    return {
        "governance_version": governance_version,
        "observations": [item.model_dump(mode="json") for item in observations],
        "verification_evidence": [
            item.model_dump(mode="json") for item in verification_evidence
        ],
        "conflicts": [item.model_dump(mode="json") for item in conflicts],
        "reviews": [item.model_dump(mode="json") for item in reviews],
        "canonical_versions": [
            item.model_dump(mode="json") for item in canonical_versions
        ],
    }


class HistoricalRevisionRegistry(DomainModel):
    governance_version: Literal[1] = HISTORICAL_REVISION_GOVERNANCE_VERSION
    observations: tuple[ProviderObservation, ...]
    verification_evidence: tuple[VerificationEvidence, ...]
    conflicts: tuple[RevisionConflict, ...]
    reviews: tuple[RevisionReview, ...]
    canonical_versions: tuple[CanonicalCorporateActionVersion, ...]
    registry_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        observations: tuple[ProviderObservation, ...] = (),
        verification_evidence: tuple[VerificationEvidence, ...] = (),
        conflicts: tuple[RevisionConflict, ...] = (),
        reviews: tuple[RevisionReview, ...] = (),
        canonical_versions: tuple[CanonicalCorporateActionVersion, ...] = (),
    ) -> HistoricalRevisionRegistry:
        ordered_observations = tuple(
            sorted(
                {item.observation_hash: item for item in observations}.values(),
                key=lambda item: item.observation_hash,
            )
        )
        ordered_evidence = tuple(
            sorted(
                {
                    item.normalized_evidence_hash: item
                    for item in verification_evidence
                }.values(),
                key=lambda item: item.normalized_evidence_hash,
            )
        )
        ordered_conflicts = tuple(
            sorted(
                {item.conflict_hash: item for item in conflicts}.values(),
                key=lambda item: item.conflict_hash,
            )
        )
        ordered_reviews = tuple(
            sorted(
                {item.review_hash: item for item in reviews}.values(),
                key=lambda item: item.review_hash,
            )
        )
        ordered_versions = tuple(
            sorted(
                canonical_versions,
                key=lambda item: (item.logical_action_id, item.canonical_version),
            )
        )
        document = _registry_document(
            governance_version=1,
            observations=ordered_observations,
            verification_evidence=ordered_evidence,
            conflicts=ordered_conflicts,
            reviews=ordered_reviews,
            canonical_versions=ordered_versions,
        )
        return cls(
            observations=ordered_observations,
            verification_evidence=ordered_evidence,
            conflicts=ordered_conflicts,
            reviews=ordered_reviews,
            canonical_versions=ordered_versions,
            registry_hash=_hash(document),
        )

    @model_validator(mode="after")
    def validate_registry(self) -> Self:
        document = _registry_document(
            governance_version=self.governance_version,
            observations=self.observations,
            verification_evidence=self.verification_evidence,
            conflicts=self.conflicts,
            reviews=self.reviews,
            canonical_versions=self.canonical_versions,
        )
        if self.registry_hash != _hash(document):
            raise ValueError("Historical Revision Registry hash is inconsistent.")
        observation_ids = {item.observation_id for item in self.observations}
        evidence_ids = {item.evidence_id for item in self.verification_evidence}
        reviews_by_id = {item.review_id: item for item in self.reviews}
        canonical_hashes = {item.canonical_hash for item in self.canonical_versions}
        for conflict in self.conflicts:
            if (
                conflict.old_observation_id not in observation_ids
                or conflict.new_observation_id not in observation_ids
            ):
                raise ValueError("Revision Conflict references unknown observations.")
            if conflict.old_canonical_hash not in canonical_hashes:
                raise ValueError("Revision Conflict references unknown canonical fact.")
            if conflict.status is not RevisionConflictStatus.OPEN:
                if conflict.review_id is None:
                    raise ValueError("Reviewed conflict has no review provenance.")
                review = reviews_by_id.get(conflict.review_id)
                if review is None or review.conflict_id != conflict.conflict_id:
                    raise ValueError("Reviewed conflict has invalid provenance.")
        for review in self.reviews:
            if set(review.verification_evidence_ids) - evidence_ids:
                raise ValueError("Review references unknown verification evidence.")
        for version in self.canonical_versions:
            if set(version.selected_observation_ids) - observation_ids:
                raise ValueError("Canonical version references unknown observations.")
            if set(version.verification_evidence_ids) - evidence_ids:
                raise ValueError("Canonical version references unknown evidence.")
        return self
