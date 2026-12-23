"""M6-07 dual-market authoritative metadata and rule-source evidence verifier.

This module validates externally supplied, auditable instrument metadata and
official market-rule provenance against the formal M6 dual-market candidate
scope. It never fabricates evidence, never mutates the Instrument Master,
never treats market-data providers as exchange-rule authorities, and never
grants Paper or Live trading authorization.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal, Self

from pydantic import model_validator

from quantos.core.models.strategy import Sha256Hex
from quantos.core.types import NonEmptyStr
from quantos.execution.paper_feed_models import FeedInstrument, FeedSealedModel
from quantos.governance.dual_market_configuration import (
    FormalScopeEntry,
    M6FormalPaperInstrumentScope,
)
from quantos.governance.runtime_provider_validation import (
    AllowlistValidationState,
    EvidenceValidationState,
    InstrumentMetadataValidationEvidence,
    InstrumentReadinessState,
    MarketRuleSourceEvidence,
    OperationalInstrumentReadiness,
    RuleCategory,
)
from quantos.providers.operational_models import (
    MappingStatus,
    OperationalMarket,
    OperationalProvider,
)

CN_REQUIRED_RULE_CATEGORIES: frozenset[RuleCategory] = frozenset(
    {
        RuleCategory.LOT_SIZE,
        RuleCategory.TICK_SIZE,
        RuleCategory.TRADING_SESSIONS,
        RuleCategory.PRICE_LIMIT,
        RuleCategory.SUSPENSION,
        RuleCategory.ORDER_TYPE,
        RuleCategory.TIME_IN_FORCE,
    }
)

US_REQUIRED_RULE_CATEGORIES: frozenset[RuleCategory] = frozenset(
    {
        RuleCategory.TICK_SIZE,
        RuleCategory.TRADING_SESSIONS,
        RuleCategory.ORDER_TYPE,
        RuleCategory.TIME_IN_FORCE,
        RuleCategory.EXTENDED_HOURS,
        RuleCategory.FRACTIONAL_SHARES,
    }
)

_MARKET_EXPECTED_PROVIDER: dict[OperationalMarket, OperationalProvider] = {
    OperationalMarket.CN: OperationalProvider.QMT_GATEWAY,
    OperationalMarket.US: OperationalProvider.ALPACA_MARKET_DATA,
}


class VerifiedInstrumentEvidenceResult(FeedSealedModel):
    """Fail-closed verification outcome for one formal scope instrument."""

    instrument: FeedInstrument
    market: OperationalMarket
    provider: OperationalProvider
    metadata_state: EvidenceValidationState
    rule_source_state: EvidenceValidationState
    mapping_state: MappingStatus
    market_data_state: EvidenceValidationState
    missing_rule_categories: tuple[RuleCategory, ...]
    readiness: InstrumentReadinessState
    blockers: tuple[NonEmptyStr, ...]

    @model_validator(mode="after")
    def validate_no_overclaim(self) -> Self:
        all_valid = (
            self.metadata_state is EvidenceValidationState.VALIDATED
            and self.rule_source_state is EvidenceValidationState.VALIDATED
            and self.mapping_state is MappingStatus.APPROVED_FOR_SCOPE_CONFIGURATION
            and self.market_data_state is EvidenceValidationState.VALIDATED
            and not self.missing_rule_categories
            and not self.blockers
        )
        if (
            self.readiness is InstrumentReadinessState.READY_FOR_ACTIVATION_REVIEW
        ) != all_valid:
            raise ValueError("M6_07_INSTRUMENT_EVIDENCE_OVERCLAIM")
        return self


class DualMarketEvidenceSummary(FeedSealedModel):
    """Aggregated fail-closed dual-market evidence assessment."""

    formal_scope_hash: Sha256Hex
    instrument_results: tuple[VerifiedInstrumentEvidenceResult, ...]
    cn_ready_for_review: bool
    us_ready_for_review: bool
    dual_market_ready_for_review: bool
    allowlist_state: AllowlistValidationState
    blocker_codes: tuple[NonEmptyStr, ...]
    paper_governance_approved: Literal[False] = False
    paper_activation_authorized: Literal[False] = False
    paper_enabled: Literal[False] = False
    live_enabled: Literal[False] = False

    @model_validator(mode="after")
    def validate_dual_market_isolation(self) -> Self:
        if self.dual_market_ready_for_review != (
            self.cn_ready_for_review and self.us_ready_for_review
        ):
            raise ValueError("M6_07_DUAL_MARKET_READINESS_MISMATCH")
        if (
            self.allowlist_state
            is AllowlistValidationState.VALIDATED_FOR_ACTIVATION_REVIEW
            and not self.dual_market_ready_for_review
        ):
            raise ValueError("M6_07_ALLOWLIST_OVERCLAIM")
        if self.dual_market_ready_for_review and self.blocker_codes:
            raise ValueError("M6_07_READY_WITH_ACTIVE_BLOCKERS")
        return self


def required_rule_categories_for_market(
    market: OperationalMarket,
) -> frozenset[RuleCategory]:
    """Return the mandatory official rule categories for a market."""
    if market is OperationalMarket.CN:
        return CN_REQUIRED_RULE_CATEGORIES
    if market is OperationalMarket.US:
        return US_REQUIRED_RULE_CATEGORIES
    raise ValueError(f"M6_07_UNSUPPORTED_MARKET:{market}")


def _instrument_key(instrument: FeedInstrument) -> tuple[str, str]:
    return (instrument.symbol, instrument.exchange)


def verify_instrument_metadata_evidence(
    *,
    entry: FormalScopeEntry,
    evidence: InstrumentMetadataValidationEvidence | None,
) -> tuple[EvidenceValidationState, tuple[str, ...]]:
    """Verify one instrument's metadata evidence against its formal scope entry."""
    instrument = entry.canonical_instrument.instrument
    if evidence is None:
        return (
            EvidenceValidationState.PENDING,
            (f"METADATA_EVIDENCE_MISSING:{instrument.symbol}",),
        )
    expected_provider = _MARKET_EXPECTED_PROVIDER[entry.market]
    blockers: list[str] = []
    if _instrument_key(evidence.instrument) != _instrument_key(instrument):
        blockers.append(f"METADATA_INSTRUMENT_MISMATCH:{instrument.symbol}")
    if evidence.instrument.instrument_id != instrument.instrument_id:
        blockers.append(f"METADATA_UUID_MISMATCH:{instrument.symbol}")
    if evidence.provider is not expected_provider:
        blockers.append(f"METADATA_PROVIDER_MISMATCH:{instrument.symbol}")
    if blockers:
        return (EvidenceValidationState.CONFLICT, tuple(blockers))

    if evidence.validation_state is EvidenceValidationState.CONFLICT:
        return (
            EvidenceValidationState.CONFLICT,
            (f"METADATA_VALIDATION_CONFLICT:{instrument.symbol}",),
        )
    if evidence.validation_state is EvidenceValidationState.BLOCKED:
        return (
            EvidenceValidationState.BLOCKED,
            (f"METADATA_VALIDATION_BLOCKED:{instrument.symbol}",),
        )
    if evidence.validation_state is not EvidenceValidationState.VALIDATED:
        return (
            EvidenceValidationState.PENDING,
            (f"CANONICAL_INSTRUMENT_VALIDATION_PENDING:{instrument.symbol}",),
        )
    return (EvidenceValidationState.VALIDATED, ())


def verify_market_rule_source_evidence(
    *,
    entry: FormalScopeEntry,
    evidence: MarketRuleSourceEvidence | None,
) -> tuple[EvidenceValidationState, tuple[RuleCategory, ...], tuple[str, ...]]:
    """Verify official exchange-rule source provenance for one scope instrument."""
    instrument = entry.canonical_instrument.instrument
    required = required_rule_categories_for_market(entry.market)
    if evidence is None:
        return (
            EvidenceValidationState.PENDING,
            tuple(sorted(required, key=lambda item: item.value)),
            (f"RULE_SOURCE_EVIDENCE_MISSING:{instrument.symbol}",),
        )
    conflicts: list[str] = []
    if evidence.market is not entry.market:
        conflicts.append(f"RULE_MARKET_MISMATCH:{instrument.symbol}")
    if evidence.exchange != instrument.exchange:
        conflicts.append(f"RULE_EXCHANGE_MISMATCH:{instrument.symbol}")
    if _instrument_key(evidence.instrument) != _instrument_key(instrument):
        conflicts.append(f"RULE_INSTRUMENT_MISMATCH:{instrument.symbol}")
    if evidence.instrument.instrument_id != instrument.instrument_id:
        conflicts.append(f"RULE_UUID_MISMATCH:{instrument.symbol}")
    if conflicts:
        return (
            EvidenceValidationState.CONFLICT,
            tuple(sorted(required, key=lambda item: item.value)),
            tuple(conflicts),
        )

    provided = frozenset(evidence.rule_categories)
    missing = tuple(sorted(required - provided, key=lambda item: item.value))
    if evidence.validation_state is EvidenceValidationState.CONFLICT:
        return (
            EvidenceValidationState.CONFLICT,
            missing,
            (f"MARKET_RULE_SOURCE_CONFLICT:{instrument.symbol}",),
        )
    if evidence.validation_state is EvidenceValidationState.BLOCKED:
        return (
            EvidenceValidationState.BLOCKED,
            missing,
            (f"MARKET_RULE_SOURCE_BLOCKED:{instrument.symbol}",),
        )
    if evidence.validation_state is not EvidenceValidationState.VALIDATED:
        return (
            EvidenceValidationState.PENDING,
            missing,
            (f"MARKET_RULE_SOURCE_VALIDATION_PENDING:{instrument.symbol}",),
        )
    if missing:
        return (
            EvidenceValidationState.BLOCKED,
            missing,
            (f"MARKET_RULE_CATEGORIES_INCOMPLETE:{instrument.symbol}",),
        )
    return (EvidenceValidationState.VALIDATED, (), ())


def evaluate_dual_market_evidence_readiness(
    *,
    formal_scope: M6FormalPaperInstrumentScope,
    metadata_evidence: Sequence[InstrumentMetadataValidationEvidence],
    rule_evidence: Sequence[MarketRuleSourceEvidence],
    mapping_states: dict[tuple[str, str], MappingStatus] | None = None,
    market_data_states: dict[tuple[str, str], EvidenceValidationState] | None = None,
) -> DualMarketEvidenceSummary:
    """Evaluate dual-market evidence without allowing one market to imply the other."""
    metadata_by_key: dict[tuple[str, str], InstrumentMetadataValidationEvidence] = {}
    duplicate_metadata: set[tuple[str, str]] = set()
    for item in metadata_evidence:
        key = _instrument_key(item.instrument)
        if key in metadata_by_key:
            duplicate_metadata.add(key)
        metadata_by_key[key] = item

    rule_by_key: dict[tuple[str, str], MarketRuleSourceEvidence] = {}
    duplicate_rules: set[tuple[str, str]] = set()
    for rule_item in rule_evidence:
        key = _instrument_key(rule_item.instrument)
        if key in rule_by_key:
            duplicate_rules.add(key)
        rule_by_key[key] = rule_item

    results: list[VerifiedInstrumentEvidenceResult] = []
    all_blockers: list[str] = []

    for entry in formal_scope.entries:
        instrument = entry.canonical_instrument.instrument
        key = _instrument_key(instrument)
        provider = _MARKET_EXPECTED_PROVIDER[entry.market]
        blockers: list[str] = []

        if key in duplicate_metadata:
            meta_state = EvidenceValidationState.CONFLICT
            blockers.append(f"DUPLICATE_METADATA_EVIDENCE:{instrument.symbol}")
        else:
            meta_state, meta_blockers = verify_instrument_metadata_evidence(
                entry=entry,
                evidence=metadata_by_key.get(key),
            )
            blockers.extend(meta_blockers)

        if key in duplicate_rules:
            rule_state = EvidenceValidationState.CONFLICT
            missing_cats = tuple(
                sorted(
                    required_rule_categories_for_market(entry.market),
                    key=lambda item: item.value,
                )
            )
            blockers.append(f"DUPLICATE_RULE_EVIDENCE:{instrument.symbol}")
        else:
            rule_state, missing_cats, rule_blockers = (
                verify_market_rule_source_evidence(
                    entry=entry,
                    evidence=rule_by_key.get(key),
                )
            )
            blockers.extend(rule_blockers)

        mapping_state = (
            mapping_states.get(key, MappingStatus.VALIDATION_PENDING)
            if mapping_states is not None
            else MappingStatus.VALIDATION_PENDING
        )
        if mapping_state is not MappingStatus.APPROVED_FOR_SCOPE_CONFIGURATION:
            blockers.append(f"PROVIDER_MAPPING_NOT_APPROVED:{instrument.symbol}")

        market_data_state = (
            market_data_states.get(key, EvidenceValidationState.PENDING)
            if market_data_states is not None
            else EvidenceValidationState.PENDING
        )
        if market_data_state is not EvidenceValidationState.VALIDATED:
            blockers.append(
                f"OPERATIONAL_MARKET_DATA_NOT_VALIDATED:{instrument.symbol}"
            )

        if (
            meta_state is EvidenceValidationState.CONFLICT
            or rule_state is EvidenceValidationState.CONFLICT
            or meta_state is EvidenceValidationState.BLOCKED
            or rule_state is EvidenceValidationState.BLOCKED
            or market_data_state
            in {EvidenceValidationState.CONFLICT, EvidenceValidationState.BLOCKED}
        ):
            readiness = InstrumentReadinessState.BLOCKED
        elif not blockers:
            readiness = InstrumentReadinessState.READY_FOR_ACTIVATION_REVIEW
        else:
            readiness = InstrumentReadinessState.PENDING

        result = VerifiedInstrumentEvidenceResult(
            instrument=instrument,
            market=entry.market,
            provider=provider,
            metadata_state=meta_state,
            rule_source_state=rule_state,
            mapping_state=mapping_state,
            market_data_state=market_data_state,
            missing_rule_categories=missing_cats,
            readiness=readiness,
            blockers=tuple(blockers),
        )
        results.append(result)
        all_blockers.extend(blockers)

    cn_results = [r for r in results if r.market is OperationalMarket.CN]
    us_results = [r for r in results if r.market is OperationalMarket.US]
    cn_ready = bool(cn_results) and all(
        r.readiness is InstrumentReadinessState.READY_FOR_ACTIVATION_REVIEW
        for r in cn_results
    )
    us_ready = bool(us_results) and all(
        r.readiness is InstrumentReadinessState.READY_FOR_ACTIVATION_REVIEW
        for r in us_results
    )
    dual_ready = cn_ready and us_ready

    if any(r.readiness is InstrumentReadinessState.BLOCKED for r in results):
        allowlist_state = AllowlistValidationState.BLOCKED
    elif dual_ready:
        allowlist_state = AllowlistValidationState.VALIDATED_FOR_ACTIVATION_REVIEW
    else:
        allowlist_state = AllowlistValidationState.READY_FOR_VALIDATION

    deduped_blockers = tuple(dict.fromkeys(all_blockers))
    return DualMarketEvidenceSummary(
        formal_scope_hash=formal_scope.content_hash,
        instrument_results=tuple(results),
        cn_ready_for_review=cn_ready,
        us_ready_for_review=us_ready,
        dual_market_ready_for_review=dual_ready,
        allowlist_state=allowlist_state,
        blocker_codes=deduped_blockers,
    )


def to_operational_instrument_readiness(
    summary: DualMarketEvidenceSummary,
) -> tuple[OperationalInstrumentReadiness, ...]:
    """Convert verified results into M6 OperationalInstrumentReadiness records."""
    return tuple(
        OperationalInstrumentReadiness(
            instrument=item.instrument,
            provider=item.provider,
            metadata_state=item.metadata_state,
            mapping_state=item.mapping_state,
            market_data_state=item.market_data_state,
            market_rule_state=item.rule_source_state,
            readiness=item.readiness,
            blockers=item.blockers,
        )
        for item in summary.instrument_results
    )
