"""Fail-closed historical Corporate Action revision workflow."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime
from typing import Never

from quantos.core.models import CorporateAction
from quantos.data.reference.exceptions import ReferenceDataConflictError
from quantos.data.revision.models import (
    CanonicalCorporateActionVersion,
    CorporateActionEconomicFields,
    CorporateActionLogicalIdentity,
    HistoricalRevisionRegistry,
    ProviderObservation,
    ReviewDecision,
    RevisionConflict,
    RevisionConflictStatus,
    RevisionConflictType,
    RevisionReview,
    VerificationEvidence,
)
from quantos.data.snapshot.hashing import canonical_json_bytes


class HistoricalDataRevisionConflict(ReferenceDataConflictError):
    """A safe explicit revision requiring a governed human review."""

    def __init__(
        self,
        conflict: RevisionConflict,
        registry: HistoricalRevisionRegistry | None = None,
    ) -> None:
        self.conflict = conflict
        self.registry = registry
        super().__init__(
            "Historical Corporate Action revision requires explicit review."
        )


@dataclass(frozen=True)
class IngestionRevisionResolution:
    logical_action_id: str
    canonical_version: int
    canonical_hash: str
    persist_legacy_action: bool
    idempotent: bool


def action_economic_fields(action: CorporateAction) -> CorporateActionEconomicFields:
    return CorporateActionEconomicFields(
        ex_date=action.ex_date,
        record_date=action.record_date,
        payment_date=action.payment_date,
        cash_amount=action.cash_amount,
        ratio_numerator=action.ratio_numerator,
        ratio_denominator=action.ratio_denominator,
        currency=action.currency,
    )


def logical_identity_for_action(
    action: CorporateAction,
    *,
    distribution_kind: str,
    distribution_sequence: int,
) -> CorporateActionLogicalIdentity:
    return CorporateActionLogicalIdentity.create(
        instrument_id=action.instrument_id,
        symbol=action.symbol,
        exchange=action.exchange,
        action_type=action.action_type,
        anchor_ex_date=action.ex_date,
        distribution_kind=distribution_kind,
        distribution_sequence=distribution_sequence,
    )


def normalized_action_payload_hash(action: CorporateAction) -> str:
    payload = {
        "instrument_id": str(action.instrument_id),
        "symbol": action.symbol,
        "exchange": action.exchange,
        "action_type": action.action_type.value,
        "economic_fields": action_economic_fields(action).model_dump(mode="json"),
        "source": action.source,
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


def observation_from_action(
    action: CorporateAction,
    *,
    logical_identity: CorporateActionLogicalIdentity,
    provider: str,
    provider_dataset: str,
    retrieved_at: datetime,
    adapter_version: str,
    source_payload_hash: str | None = None,
) -> ProviderObservation:
    if logical_identity.action_type is not action.action_type:
        raise ValueError("Action type does not match logical identity.")
    return ProviderObservation.create(
        provider=provider,
        provider_dataset=provider_dataset,
        logical_identity=logical_identity,
        observed_fields=action_economic_fields(action),
        retrieved_at=retrieved_at,
        source_payload_hash=source_payload_hash
        or normalized_action_payload_hash(action),
        adapter_version=adapter_version,
    )


def differing_fields(
    old: CorporateActionEconomicFields, new: CorporateActionEconomicFields
) -> tuple[str, ...]:
    old_values = old.model_dump(mode="json")
    new_values = new.model_dump(mode="json")
    return tuple(
        sorted(key for key in old_values if old_values[key] != new_values[key])
    )


def classify_conflict(fields: tuple[str, ...]) -> RevisionConflictType:
    if not fields:
        return RevisionConflictType.DUPLICATE_SOURCE
    if fields == ("ex_date",):
        return RevisionConflictType.DATE_REVISION
    if fields == ("status",):
        return RevisionConflictType.STATUS_REVISION
    if "status" in fields:
        return RevisionConflictType.CANCELLATION
    value_fields = {
        "cash_amount",
        "currency",
        "ratio_numerator",
        "ratio_denominator",
        "record_date",
        "payment_date",
    }
    if set(fields) <= value_fields:
        return RevisionConflictType.VALUE_REVISION
    return RevisionConflictType.UNKNOWN


def create_initial_registry(
    observation: ProviderObservation,
    *,
    provenance: tuple[str, ...],
) -> HistoricalRevisionRegistry:
    canonical = CanonicalCorporateActionVersion.create(
        logical_action_id=observation.logical_identity.logical_action_id,
        canonical_version=1,
        economic_fields=observation.observed_fields,
        selected_observation_ids=(observation.observation_id,),
        review_decision=ReviewDecision.CONFIRM_EXISTING,
        effective_provenance=provenance,
    )
    return HistoricalRevisionRegistry.create(
        observations=(observation,), canonical_versions=(canonical,)
    )


def register_revision(
    registry: HistoricalRevisionRegistry,
    new_observation: ProviderObservation,
    *,
    detected_at: datetime,
) -> tuple[HistoricalRevisionRegistry, RevisionConflict | None]:
    logical_id = new_observation.logical_identity.logical_action_id
    current = _current_canonical(registry, logical_id)
    existing_observation = next(
        (
            item
            for item in registry.observations
            if item.observation_id == new_observation.observation_id
        ),
        None,
    )
    if existing_observation is not None:
        new_observation = existing_observation
    if current.economic_fields == new_observation.observed_fields:
        if existing_observation is not None:
            return registry, None
        return (
            HistoricalRevisionRegistry.create(
                observations=(*registry.observations, new_observation),
                verification_evidence=registry.verification_evidence,
                conflicts=registry.conflicts,
                reviews=registry.reviews,
                canonical_versions=registry.canonical_versions,
            ),
            None,
        )
    old_observation_id = current.selected_observation_ids[0]
    fields = differing_fields(current.economic_fields, new_observation.observed_fields)
    conflict = RevisionConflict.create(
        logical_action_id=logical_id,
        old_observation_id=old_observation_id,
        old_canonical_hash=current.canonical_hash,
        new_observation_id=new_observation.observation_id,
        differing_fields=fields,
        conflict_type=classify_conflict(fields),
        detected_at=detected_at,
    )
    existing_conflict = next(
        (
            item
            for item in registry.conflicts
            if item.conflict_hash == conflict.conflict_hash
        ),
        None,
    )
    return (
        HistoricalRevisionRegistry.create(
            observations=(*registry.observations, new_observation),
            verification_evidence=registry.verification_evidence,
            conflicts=(*registry.conflicts, existing_conflict or conflict),
            reviews=registry.reviews,
            canonical_versions=registry.canonical_versions,
        ),
        existing_conflict or conflict,
    )


def review_revision(
    registry: HistoricalRevisionRegistry,
    *,
    conflict_id: object,
    decision: ReviewDecision,
    evidence: tuple[VerificationEvidence, ...],
    reviewed_by: str,
    reviewed_at: datetime,
    rationale: str,
) -> HistoricalRevisionRegistry:
    conflict = next(
        (item for item in registry.conflicts if item.conflict_id == conflict_id), None
    )
    if conflict is None:
        raise ValueError("Revision Conflict is absent from the Registry.")
    old = _canonical_by_hash(registry, conflict.old_canonical_hash)
    new_observation = next(
        item
        for item in registry.observations
        if item.observation_id == conflict.new_observation_id
    )
    if any(item.logical_action_id != conflict.logical_action_id for item in evidence):
        raise ValueError("Verification evidence has a different logical action.")

    def evidence_supports(fields: CorporateActionEconomicFields) -> bool:
        compared_fields = ("ex_date", "currency", *conflict.differing_fields)
        return bool(evidence) and all(
            all(
                getattr(item.verified_fields, field_name)
                == getattr(fields, field_name)
                for field_name in compared_fields
            )
            for item in evidence
        )

    if decision is ReviewDecision.CONFIRM_EXISTING:
        if not evidence_supports(old.economic_fields):
            raise ValueError("CONFIRM_EXISTING requires supporting evidence.")
    elif decision is ReviewDecision.ACCEPT_REVISION:
        if not evidence_supports(new_observation.observed_fields):
            raise ValueError("ACCEPT_REVISION requires supporting evidence.")
    review = RevisionReview.create(
        conflict_id=conflict.conflict_id,
        decision=decision,
        verification_evidence_ids=tuple(item.evidence_id for item in evidence),
        reviewed_by=reviewed_by,
        reviewed_at=reviewed_at,
        rationale=rationale,
    )
    status = (
        RevisionConflictStatus.UNRESOLVED
        if decision is ReviewDecision.UNRESOLVED
        else RevisionConflictStatus.REVIEWED
    )
    reviewed_conflict = RevisionConflict.create(
        logical_action_id=conflict.logical_action_id,
        old_observation_id=conflict.old_observation_id,
        old_canonical_hash=conflict.old_canonical_hash,
        new_observation_id=conflict.new_observation_id,
        differing_fields=conflict.differing_fields,
        conflict_type=conflict.conflict_type,
        detected_at=conflict.detected_at,
        status=status,
        review_id=review.review_id,
    )
    versions = registry.canonical_versions
    if decision is ReviewDecision.ACCEPT_REVISION:
        versions = (
            *versions,
            CanonicalCorporateActionVersion.create(
                logical_action_id=conflict.logical_action_id,
                canonical_version=old.canonical_version + 1,
                economic_fields=new_observation.observed_fields,
                selected_observation_ids=(new_observation.observation_id,),
                verification_evidence_ids=tuple(
                    item.evidence_id for item in evidence
                ),
                review_decision=decision,
                effective_provenance=(
                    f"review:{review.review_id}",
                    *(f"evidence:{item.evidence_id}" for item in evidence),
                ),
                supersedes_version=old.canonical_version,
                supersedes_canonical_hash=old.canonical_hash,
            ),
        )
    conflicts = tuple(
        reviewed_conflict if item.conflict_id == conflict.conflict_id else item
        for item in registry.conflicts
    )
    return HistoricalRevisionRegistry.create(
        observations=registry.observations,
        verification_evidence=(*registry.verification_evidence, *evidence),
        conflicts=conflicts,
        reviews=(*registry.reviews, review),
        canonical_versions=versions,
    )


def resolve_registered_revision(
    registry: HistoricalRevisionRegistry,
    *,
    new_observation: ProviderObservation,
) -> IngestionRevisionResolution:
    logical_id = new_observation.logical_identity.logical_action_id
    current = _current_canonical(registry, logical_id)
    if current.economic_fields == new_observation.observed_fields:
        return IngestionRevisionResolution(
            logical_action_id=logical_id,
            canonical_version=current.canonical_version,
            canonical_hash=current.canonical_hash,
            persist_legacy_action=False,
            idempotent=True,
        )
    matching = next(
        (
            item
            for item in registry.conflicts
            if item.logical_action_id == logical_id
            and item.new_observation_id == new_observation.observation_id
        ),
        None,
    )
    if matching is None or matching.status is not RevisionConflictStatus.REVIEWED:
        conflict = matching or _unregistered_conflict(
            registry, new_observation, current
        )
        raise HistoricalDataRevisionConflict(conflict, registry)
    review = next(
        item for item in registry.reviews if item.review_id == matching.review_id
    )
    if review.decision is ReviewDecision.CONFIRM_EXISTING:
        selected = _canonical_by_hash(registry, matching.old_canonical_hash)
    elif review.decision is ReviewDecision.ACCEPT_REVISION:
        selected = _current_canonical(registry, logical_id)
    else:
        raise HistoricalDataRevisionConflict(matching)
    return IngestionRevisionResolution(
        logical_action_id=logical_id,
        canonical_version=selected.canonical_version,
        canonical_hash=selected.canonical_hash,
        persist_legacy_action=False,
        idempotent=False,
    )


def _unregistered_conflict(
    registry: HistoricalRevisionRegistry,
    new_observation: ProviderObservation,
    current: CanonicalCorporateActionVersion,
) -> RevisionConflict:
    fields = differing_fields(current.economic_fields, new_observation.observed_fields)
    return RevisionConflict.create(
        logical_action_id=new_observation.logical_identity.logical_action_id,
        old_observation_id=current.selected_observation_ids[0],
        old_canonical_hash=current.canonical_hash,
        new_observation_id=new_observation.observation_id,
        differing_fields=fields,
        conflict_type=classify_conflict(fields),
        detected_at=new_observation.retrieved_at,
    )


def raise_unresolved(conflict: RevisionConflict) -> Never:
    raise HistoricalDataRevisionConflict(conflict)


def _current_canonical(
    registry: HistoricalRevisionRegistry, logical_action_id: str
) -> CanonicalCorporateActionVersion:
    matches = tuple(
        item
        for item in registry.canonical_versions
        if item.logical_action_id == logical_action_id
    )
    if not matches:
        raise ValueError("Canonical Corporate Action is absent from the Registry.")
    return max(matches, key=lambda item: item.canonical_version)


def _canonical_by_hash(
    registry: HistoricalRevisionRegistry, canonical_hash: str
) -> CanonicalCorporateActionVersion:
    match = next(
        (
            item
            for item in registry.canonical_versions
            if item.canonical_hash == canonical_hash
        ),
        None,
    )
    if match is None:
        raise ValueError("Canonical Corporate Action hash is absent.")
    return match
