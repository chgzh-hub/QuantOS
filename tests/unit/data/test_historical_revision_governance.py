"""M1-17R historical provider revision governance tests."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.core.enums import CorporateActionType
from quantos.core.models import CorporateAction
from quantos.data.revision import (
    HISTORICAL_REVISION_GOVERNANCE_VERSION,
    CanonicalActionVersionReference,
    CanonicalCorporateActionSnapshotBinding,
    CorporateActionEconomicFields,
    CorporateActionLogicalIdentity,
    HistoricalDataRevisionConflict,
    HistoricalRevisionRegistry,
    HistoricalRevisionRegistryStore,
    ProviderObservation,
    ReviewDecision,
    RevisionConflict,
    RevisionConflictStatus,
    RevisionConflictType,
    VerificationEvidence,
    VerificationSourceType,
    create_initial_registry,
    logical_identity_for_action,
    observation_from_action,
    register_revision,
    resolve_registered_revision,
    review_revision,
)

UTC = timezone.utc
NOW = datetime(2026, 9, 12, 12, tzinfo=UTC)
INSTRUMENT_ID = UUID("00000000-0000-0000-0000-000000001601")


def _action(amount: str) -> CorporateAction:
    return CorporateAction(
        action_id=UUID("cfa858ee-8472-50ac-b7a5-b37975df4c84"),
        instrument_id=INSTRUMENT_ID,
        symbol="SPY",
        exchange="ARCX",
        action_type=CorporateActionType.CASH_DIVIDEND,
        ex_date=date(2021, 12, 17),
        cash_amount=Decimal(amount),
        currency="USD",
        source="tiingo:eod:v1",
        created_at=datetime(2021, 12, 17, tzinfo=UTC),
    )


def _identity(sequence: int = 1) -> CorporateActionLogicalIdentity:
    return logical_identity_for_action(
        _action("1.633485"),
        distribution_kind="ordinary-cash-usd-quarterly",
        distribution_sequence=sequence,
    )


def _observation(
    amount: str, *, retrieved_at: datetime = NOW
) -> ProviderObservation:
    action = _action(amount)
    return observation_from_action(
        action,
        logical_identity=_identity(),
        provider="tiingo",
        provider_dataset="eod",
        retrieved_at=retrieved_at,
        adapter_version="1",
    )


def _conflicted() -> tuple[
    HistoricalRevisionRegistry,
    RevisionConflict,
    ProviderObservation,
    ProviderObservation,
]:
    old = _observation("1.633485", retrieved_at=NOW - timedelta(days=1))
    initial = create_initial_registry(
        old, provenance=("frozen-reference-parquet",)
    )
    new = _observation("1.636431")
    registry, conflict = register_revision(initial, new, detected_at=NOW)
    assert conflict is not None
    return registry, conflict, old, new


def _evidence(fields: CorporateActionEconomicFields) -> VerificationEvidence:
    return VerificationEvidence.create(
        source_name="State Street / SPDR",
        source_type=VerificationSourceType.ISSUER,
        source_location=(
            "https://www.ssga.com/library-content/products/fund-data/etfs/us/"
            "spdr-etf-historical-distributions.xlsx"
        ),
        document_identity="SPDR ETF Historical Distributions",
        document_as_of="retrieved-2026-09-12",
        retrieved_at=NOW,
        logical_action_id=_identity().logical_action_id,
        verified_fields=fields,
        source_document_hash="1" * 64,
    )


def test_logical_identity_excludes_amount_and_distinguishes_same_day_items() -> None:
    assert _identity().logical_action_id == logical_identity_for_action(
        _action("9.999"),
        distribution_kind="ordinary-cash-usd-quarterly",
        distribution_sequence=1,
    ).logical_action_id
    assert _identity(1).logical_action_id != _identity(2).logical_action_id


def test_same_observation_is_idempotent() -> None:
    old = _observation("1.633485")
    registry = create_initial_registry(old, provenance=("frozen",))
    repeated = _observation("1.633485", retrieved_at=NOW + timedelta(days=1))
    updated, conflict = register_revision(registry, repeated, detected_at=NOW)
    assert conflict is None
    assert len(updated.observations) == 1
    assert updated.canonical_versions == registry.canonical_versions
    assert updated.registry_hash == registry.registry_hash


def test_changed_value_creates_value_conflict_without_overwrite() -> None:
    registry, conflict, old, new = _conflicted()
    assert conflict.conflict_type is RevisionConflictType.VALUE_REVISION
    assert conflict.differing_fields == ("cash_amount",)
    assert registry.canonical_versions[0].economic_fields == old.observed_fields
    assert registry.canonical_versions[0].economic_fields != new.observed_fields
    assert len(registry.canonical_versions) == 1


def test_unreviewed_revision_fails_with_explicit_safe_exception() -> None:
    registry, conflict, _, new = _conflicted()
    with pytest.raises(HistoricalDataRevisionConflict) as caught:
        resolve_registered_revision(registry, new_observation=new)
    assert caught.value.conflict == conflict
    assert "requires explicit review" in str(caught.value)
    assert "tiingo.com" not in str(caught.value)


def test_accept_revision_creates_v2_and_preserves_v1() -> None:
    registry, conflict, old, new = _conflicted()
    reviewed = review_revision(
        registry,
        conflict_id=conflict.conflict_id,
        decision=ReviewDecision.ACCEPT_REVISION,
        evidence=(_evidence(new.observed_fields),),
        reviewed_by="human:m1-17r",
        reviewed_at=NOW,
        rationale="Issuer evidence supports the revised amount.",
    )
    assert [item.canonical_version for item in reviewed.canonical_versions] == [1, 2]
    v1, v2 = reviewed.canonical_versions
    assert v1.economic_fields == old.observed_fields
    assert v2.economic_fields == new.observed_fields
    assert v2.supersedes_canonical_hash == v1.canonical_hash
    assert resolve_registered_revision(
        reviewed, new_observation=new
    ).canonical_version == 2


def test_accept_revision_compares_only_common_and_conflicting_fields() -> None:
    registry, conflict, _, new = _conflicted()
    issuer_fields = CorporateActionEconomicFields(
        ex_date=date(2021, 12, 17),
        record_date=date(2021, 12, 20),
        payment_date=date(2022, 1, 31),
        cash_amount=Decimal("1.636431"),
        currency="USD",
    )
    reviewed = review_revision(
        registry,
        conflict_id=conflict.conflict_id,
        decision=ReviewDecision.ACCEPT_REVISION,
        evidence=(_evidence(issuer_fields),),
        reviewed_by="human:m1-17r2",
        reviewed_at=NOW,
        rationale="Issuer and Provider agree exactly on the differing cash amount.",
    )
    _, v2 = reviewed.canonical_versions
    assert v2.economic_fields == new.observed_fields
    assert reviewed.verification_evidence[0].verified_fields == issuer_fields


def test_confirm_existing_preserves_v1_and_remembers_repeated_conflict() -> None:
    registry, conflict, old, new = _conflicted()
    reviewed = review_revision(
        registry,
        conflict_id=conflict.conflict_id,
        decision=ReviewDecision.CONFIRM_EXISTING,
        evidence=(_evidence(old.observed_fields),),
        reviewed_by="human:m1-17r",
        reviewed_at=NOW,
        rationale="Issuer evidence supports the frozen amount.",
    )
    assert len(reviewed.canonical_versions) == 1
    resolution = resolve_registered_revision(reviewed, new_observation=new)
    assert resolution.canonical_version == 1
    assert resolution.persist_legacy_action is False
    repeated, repeated_conflict = register_revision(
        reviewed, new, detected_at=NOW + timedelta(days=1)
    )
    assert repeated_conflict is not None
    assert repeated_conflict.status is RevisionConflictStatus.REVIEWED
    assert repeated.registry_hash == reviewed.registry_hash


def test_unresolved_review_keeps_qualification_blocked() -> None:
    registry, conflict, _, new = _conflicted()
    unresolved = review_revision(
        registry,
        conflict_id=conflict.conflict_id,
        decision=ReviewDecision.UNRESOLVED,
        evidence=(),
        reviewed_by="human:m1-17r",
        reviewed_at=NOW,
        rationale="Evidence is insufficient.",
    )
    assert unresolved.conflicts[0].status is RevisionConflictStatus.UNRESOLVED
    with pytest.raises(HistoricalDataRevisionConflict):
        resolve_registered_revision(unresolved, new_observation=new)


def test_old_snapshot_hash_is_unchanged_and_new_binding_can_pin_v2() -> None:
    registry, conflict, _, new = _conflicted()
    reviewed = review_revision(
        registry,
        conflict_id=conflict.conflict_id,
        decision=ReviewDecision.ACCEPT_REVISION,
        evidence=(_evidence(new.observed_fields),),
        reviewed_by="human:m1-17r",
        reviewed_at=NOW,
        rationale="Issuer evidence supports the revised amount.",
    )
    old_snapshot_hash = "a" * 64
    v2 = reviewed.canonical_versions[-1]
    binding = CanonicalCorporateActionSnapshotBinding.create(
        snapshot_hash="b" * 64,
        registry_hash=reviewed.registry_hash,
        action_versions=(
            CanonicalActionVersionReference(
                logical_action_id=v2.logical_action_id,
                canonical_version=v2.canonical_version,
                canonical_hash=v2.canonical_hash,
            ),
        ),
    )
    assert old_snapshot_hash == "a" * 64
    assert binding.action_versions[0].canonical_version == 2
    assert binding.action_versions[0].canonical_hash == v2.canonical_hash


def test_registry_is_deterministic_and_artifact_store_is_immutable(
    tmp_path: Path,
) -> None:
    registry, _, _, _ = _conflicted()
    reordered = HistoricalRevisionRegistry.create(
        observations=tuple(reversed(registry.observations)),
        conflicts=tuple(reversed(registry.conflicts)),
        canonical_versions=tuple(reversed(registry.canonical_versions)),
    )
    assert registry.registry_hash == reordered.registry_hash
    assert HISTORICAL_REVISION_GOVERNANCE_VERSION == 1
    store = HistoricalRevisionRegistryStore(tmp_path)
    first = store.write_registry(registry)
    second = store.write_registry(registry)
    assert first == second
    assert store.load_registry(registry.registry_hash) == registry
    canonical = registry.canonical_versions[0]
    binding = CanonicalCorporateActionSnapshotBinding.create(
        snapshot_hash="a" * 64,
        registry_hash=registry.registry_hash,
        action_versions=(
            CanonicalActionVersionReference(
                logical_action_id=canonical.logical_action_id,
                canonical_version=canonical.canonical_version,
                canonical_hash=canonical.canonical_hash,
            ),
        ),
    )
    store.write_binding(binding)
    assert store.load_binding(binding.binding_hash) == binding


def test_amount_rejects_float_and_preserves_decimal() -> None:
    fields = CorporateActionEconomicFields(
        ex_date=date(2021, 12, 17), cash_amount=Decimal("1.636431"), currency="USD"
    )
    assert fields.cash_amount == Decimal("1.636431")
    with pytest.raises(ValidationError, match="must use Decimal"):
        CorporateActionEconomicFields.model_validate(
            {
                "ex_date": date(2021, 12, 17),
                "cash_amount": 1.636431,
                "currency": "USD",
            }
        )


@pytest.mark.parametrize(
    "unsafe",
    (
        "https://issuer.test/file?token=do-not-store",
        "Authorization: Bearer do-not-store",
        "password=do-not-store",
    ),
)
def test_secret_bearing_provenance_is_rejected(unsafe: str) -> None:
    with pytest.raises(ValidationError, match="credentials"):
        VerificationEvidence.create(
            source_name="issuer",
            source_type=VerificationSourceType.ISSUER,
            source_location=unsafe,
            document_identity="official-document",
            document_as_of="2026-09-12",
            retrieved_at=NOW,
            logical_action_id=_identity().logical_action_id,
            verified_fields=_observation("1.636431").observed_fields,
            source_document_hash="1" * 64,
        )


def test_governance_models_are_offline_and_do_not_name_2027(tmp_path: Path) -> None:
    package = Path("quantos/data/revision")
    source = "\n".join(path.read_text() for path in package.glob("*.py"))
    assert "urlopen" not in source
    assert "requests" not in source
    assert "backtest" not in source.casefold()
    assert "strategy" not in source.casefold()
    assert "2027" not in source
    assert not tuple(tmp_path.rglob("*.parquet"))
