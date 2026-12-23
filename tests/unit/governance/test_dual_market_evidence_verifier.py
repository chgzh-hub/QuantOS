"""Unit tests for M6-07 dual-market authoritative metadata & rule-source verifier."""

from __future__ import annotations

from datetime import date, datetime, timezone
from uuid import uuid4

from quantos.execution.paper_feed_models import FeedInstrument
from quantos.governance.dual_market_candidate import (
    build_m604_candidate,
)
from quantos.governance.dual_market_configuration import M6FormalPaperInstrumentScope
from quantos.governance.dual_market_evidence_verifier import (
    CN_REQUIRED_RULE_CATEGORIES,
    US_REQUIRED_RULE_CATEGORIES,
    evaluate_dual_market_evidence_readiness,
    to_operational_instrument_readiness,
)
from quantos.governance.runtime_provider_validation import (
    AllowlistValidationState,
    EvidenceValidationState,
    InstrumentMetadataValidationEvidence,
    InstrumentReadinessState,
    MarketRuleSourceEvidence,
    RuleCategory,
)
from quantos.providers.configuration import discover_dual_market_environment
from quantos.providers.operational_models import (
    MappingStatus,
    OperationalMarket,
    OperationalProvider,
)

NOW = datetime(2026, 12, 23, 4, 0, tzinfo=timezone.utc)
VALID_SHA256 = "a" * 64


def _formal_scope() -> M6FormalPaperInstrumentScope:
    discovery = discover_dual_market_environment({})
    spy = FeedInstrument(instrument_id=uuid4(), symbol="SPY", exchange="ARCX")
    qqq = FeedInstrument(instrument_id=uuid4(), symbol="QQQ", exchange="XNAS")
    return build_m604_candidate(discovery=discovery, spy=spy, qqq=qqq).scope


def _valid_metadata(
    instrument: FeedInstrument,
    market: OperationalMarket,
) -> InstrumentMetadataValidationEvidence:
    provider = (
        OperationalProvider.QMT_GATEWAY
        if market is OperationalMarket.CN
        else OperationalProvider.ALPACA_MARKET_DATA
    )
    return InstrumentMetadataValidationEvidence(
        instrument=instrument,
        provider=provider,
        source_identity="OFFICIAL_EXCHANGE_CATALOG_V1",
        observed_metadata_hash=VALID_SHA256,
        validation_time=NOW,
        validation_state=EvidenceValidationState.VALIDATED,
        canonical_symbol_validated=True,
        exchange_validated=True,
        asset_type_validated=True,
        currency_validated=True,
        provider_code_validated=True,
        instrument_master_present=True,
    )


def _valid_rule(
    instrument: FeedInstrument,
    market: OperationalMarket,
    *,
    categories: tuple[RuleCategory, ...] | None = None,
) -> MarketRuleSourceEvidence:
    default_categories = (
        tuple(sorted(CN_REQUIRED_RULE_CATEGORIES, key=lambda c: c.value))
        if market is OperationalMarket.CN
        else tuple(sorted(US_REQUIRED_RULE_CATEGORIES, key=lambda c: c.value))
    )
    return MarketRuleSourceEvidence(
        market=market,
        exchange=instrument.exchange,
        instrument=instrument,
        rule_categories=default_categories if categories is None else categories,
        source_identity="EXCHANGE_RULEBOOK_OFFICIAL_2026",
        effective_date=date(2026, 1, 1),
        recorded_date=date(2026, 12, 23),
        source_document_hash=VALID_SHA256,
        validation_state=EvidenceValidationState.VALIDATED,
    )


def test_missing_evidence_stays_pending_and_fail_closed() -> None:
    scope = _formal_scope()
    summary = evaluate_dual_market_evidence_readiness(
        formal_scope=scope,
        metadata_evidence=(),
        rule_evidence=(),
    )
    assert summary.cn_ready_for_review is False
    assert summary.us_ready_for_review is False
    assert summary.dual_market_ready_for_review is False
    assert summary.allowlist_state is AllowlistValidationState.READY_FOR_VALIDATION
    assert summary.paper_governance_approved is False
    assert summary.paper_activation_authorized is False
    assert summary.paper_enabled is False
    assert summary.live_enabled is False
    assert len(summary.instrument_results) == 4
    assert all(
        item.readiness is InstrumentReadinessState.PENDING
        for item in summary.instrument_results
    )


def test_us_only_ready_does_not_imply_cn_or_dual_market_readiness() -> None:
    scope = _formal_scope()
    us_entries = [e for e in scope.entries if e.market is OperationalMarket.US]
    metadata = tuple(
        _valid_metadata(e.canonical_instrument.instrument, e.market) for e in us_entries
    )
    rules = tuple(
        _valid_rule(e.canonical_instrument.instrument, e.market) for e in us_entries
    )
    mapping_states = {
        (
            e.canonical_instrument.instrument.symbol,
            e.canonical_instrument.instrument.exchange,
        ): MappingStatus.APPROVED_FOR_SCOPE_CONFIGURATION
        for e in us_entries
    }
    market_data_states = {
        (
            e.canonical_instrument.instrument.symbol,
            e.canonical_instrument.instrument.exchange,
        ): EvidenceValidationState.VALIDATED
        for e in us_entries
    }

    summary = evaluate_dual_market_evidence_readiness(
        formal_scope=scope,
        metadata_evidence=metadata,
        rule_evidence=rules,
        mapping_states=mapping_states,
        market_data_states=market_data_states,
    )
    assert summary.us_ready_for_review is True
    assert summary.cn_ready_for_review is False
    assert summary.dual_market_ready_for_review is False
    assert summary.allowlist_state is AllowlistValidationState.READY_FOR_VALIDATION


def test_incomplete_rule_categories_block_instrument() -> None:
    scope = _formal_scope()
    cn_entry = next(
        e for e in scope.entries if e.canonical_instrument.instrument.symbol == "510300"
    )
    incomplete_categories = tuple(
        sorted(
            CN_REQUIRED_RULE_CATEGORIES - {RuleCategory.PRICE_LIMIT},
            key=lambda c: c.value,
        )
    )
    summary = evaluate_dual_market_evidence_readiness(
        formal_scope=scope,
        metadata_evidence=(
            _valid_metadata(cn_entry.canonical_instrument.instrument, cn_entry.market),
        ),
        rule_evidence=(
            _valid_rule(
                cn_entry.canonical_instrument.instrument,
                cn_entry.market,
                categories=incomplete_categories,
            ),
        ),
    )
    target = next(
        item
        for item in summary.instrument_results
        if item.instrument.symbol == "510300"
    )
    assert target.rule_source_state is EvidenceValidationState.BLOCKED
    assert target.missing_rule_categories == (RuleCategory.PRICE_LIMIT,)
    assert target.readiness is InstrumentReadinessState.BLOCKED
    assert summary.allowlist_state is AllowlistValidationState.BLOCKED


def test_metadata_uuid_or_provider_mismatch_triggers_conflict() -> None:
    scope = _formal_scope()
    spy_entry = next(
        e for e in scope.entries if e.canonical_instrument.instrument.symbol == "SPY"
    )
    wrong_uuid_instrument = FeedInstrument(
        instrument_id=uuid4(),
        symbol=spy_entry.canonical_instrument.instrument.symbol,
        exchange=spy_entry.canonical_instrument.instrument.exchange,
    )
    bad_metadata = InstrumentMetadataValidationEvidence(
        instrument=wrong_uuid_instrument,
        provider=OperationalProvider.QMT_GATEWAY,
        source_identity="MISMATCHED_SOURCE",
        observed_metadata_hash=VALID_SHA256,
        validation_time=NOW,
        validation_state=EvidenceValidationState.VALIDATED,
        canonical_symbol_validated=True,
        exchange_validated=True,
        asset_type_validated=True,
        currency_validated=True,
        provider_code_validated=True,
        instrument_master_present=True,
    )
    summary = evaluate_dual_market_evidence_readiness(
        formal_scope=scope,
        metadata_evidence=(bad_metadata,),
        rule_evidence=(),
    )
    spy_result = next(
        item for item in summary.instrument_results if item.instrument.symbol == "SPY"
    )
    assert spy_result.metadata_state is EvidenceValidationState.CONFLICT
    assert "METADATA_UUID_MISMATCH:SPY" in spy_result.blockers
    assert "METADATA_PROVIDER_MISMATCH:SPY" in spy_result.blockers
    assert spy_result.readiness is InstrumentReadinessState.BLOCKED


def test_duplicate_evidence_fails_closed_as_conflict() -> None:
    scope = _formal_scope()
    spy_entry = next(
        e for e in scope.entries if e.canonical_instrument.instrument.symbol == "SPY"
    )
    dup_meta = _valid_metadata(
        spy_entry.canonical_instrument.instrument, spy_entry.market
    )
    summary = evaluate_dual_market_evidence_readiness(
        formal_scope=scope,
        metadata_evidence=(dup_meta, dup_meta),
        rule_evidence=(),
    )
    spy_result = next(
        item for item in summary.instrument_results if item.instrument.symbol == "SPY"
    )
    assert spy_result.metadata_state is EvidenceValidationState.CONFLICT
    assert "DUPLICATE_METADATA_EVIDENCE:SPY" in spy_result.blockers


def test_complete_dual_market_evidence_ready_for_review_but_never_authorized() -> None:
    scope = _formal_scope()
    metadata = tuple(
        _valid_metadata(e.canonical_instrument.instrument, e.market)
        for e in scope.entries
    )
    rules = tuple(
        _valid_rule(e.canonical_instrument.instrument, e.market) for e in scope.entries
    )
    mapping_states = {
        (
            e.canonical_instrument.instrument.symbol,
            e.canonical_instrument.instrument.exchange,
        ): MappingStatus.APPROVED_FOR_SCOPE_CONFIGURATION
        for e in scope.entries
    }
    market_data_states = {
        (
            e.canonical_instrument.instrument.symbol,
            e.canonical_instrument.instrument.exchange,
        ): EvidenceValidationState.VALIDATED
        for e in scope.entries
    }

    summary = evaluate_dual_market_evidence_readiness(
        formal_scope=scope,
        metadata_evidence=metadata,
        rule_evidence=rules,
        mapping_states=mapping_states,
        market_data_states=market_data_states,
    )
    assert summary.cn_ready_for_review is True
    assert summary.us_ready_for_review is True
    assert summary.dual_market_ready_for_review is True
    assert (
        summary.allowlist_state
        is AllowlistValidationState.VALIDATED_FOR_ACTIVATION_REVIEW
    )
    assert summary.blocker_codes == ()
    assert summary.paper_governance_approved is False
    assert summary.paper_activation_authorized is False
    assert summary.paper_enabled is False
    assert summary.live_enabled is False

    readiness_records = to_operational_instrument_readiness(summary)
    assert len(readiness_records) == 4
    assert all(
        rec.readiness is InstrumentReadinessState.READY_FOR_ACTIVATION_REVIEW
        for rec in readiness_records
    )
