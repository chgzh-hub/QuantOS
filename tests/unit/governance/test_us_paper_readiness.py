"""Unit tests for M6-10 US-first Paper readiness with CN interface reservation."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from quantos.execution.paper_feed_models import FeedInstrument
from quantos.governance.dual_market_candidate import build_m604_candidate
from quantos.governance.dual_market_configuration import M6FormalPaperInstrumentScope
from quantos.governance.dual_market_evidence_verifier import (
    US_REQUIRED_RULE_CATEGORIES,
)
from quantos.governance.runtime_provider_validation import (
    EvidenceValidationState,
    InstrumentMetadataValidationEvidence,
    MarketRuleSourceEvidence,
)
from quantos.governance.us_paper_readiness import (
    MarketTrackStatus,
    SanitizedAlpacaSmokeEvidence,
    build_us_paper_review_packet,
    evaluate_us_first_paper_readiness,
    load_and_verify_us_governance_evidence,
    load_sanitized_alpaca_smoke_evidence,
)
from quantos.providers.alpaca.adapter import AlpacaFeedClass
from quantos.providers.configuration import discover_dual_market_environment
from quantos.providers.operational_models import (
    MappingStatus,
    OperationalMarket,
    OperationalProvider,
)
from quantos.providers.smoke import ProviderSmokeOutcome, SmokeCheckState

NOW = datetime(2026, 12, 23, 6, 0, tzinfo=timezone.utc)
SHA = "b" * 64


def _scope() -> M6FormalPaperInstrumentScope:
    discovery = discover_dual_market_environment({})
    spy = FeedInstrument(instrument_id=uuid4(), symbol="SPY", exchange="ARCX")
    qqq = FeedInstrument(instrument_id=uuid4(), symbol="QQQ", exchange="XNAS")
    return build_m604_candidate(discovery=discovery, spy=spy, qqq=qqq).scope


def _passed_alpaca_smoke() -> SanitizedAlpacaSmokeEvidence:
    return SanitizedAlpacaSmokeEvidence(
        validated_at=NOW,
        feed_capability=AlpacaFeedClass.IEX_LIMITED,
        authentication=SmokeCheckState.PASS,
        freshness=SmokeCheckState.PASS,
        mapping=SmokeCheckState.PASS,
        outcome=ProviderSmokeOutcome.PASSED,
        symbols_checked=("SPY", "QQQ"),
        network_calls=4,
    )


def test_us_first_without_smoke_stays_in_active_preparation_and_reserves_cn() -> None:
    scope = _scope()
    assessment = evaluate_us_first_paper_readiness(formal_scope=scope)
    assert assessment.scope_mode == "US_ONLY_CN_RESERVED"
    assert assessment.us_track_status is MarketTrackStatus.ACTIVE_PREPARATION
    assert assessment.cn_track_status is MarketTrackStatus.RESERVED_DEFERRED
    assert assessment.cn_reserved_symbols == ("510300", "159915")
    assert assessment.us_ready_for_human_review is False
    assert assessment.cn_ready_for_human_review is False
    assert assessment.dual_market_ready is False
    assert "ALPACA_READ_ONLY_SMOKE_EVIDENCE_MISSING" in assessment.us_blocker_codes
    assert not any("510300" in b or "159915" in b for b in assessment.us_blocker_codes)


def test_us_first_ready_for_human_review_without_cn_qmt_and_never_auto_enabled() -> (
    None
):
    scope = _scope()
    us_entries = [e for e in scope.entries if e.market is OperationalMarket.US]
    metadata = tuple(
        InstrumentMetadataValidationEvidence(
            instrument=e.canonical_instrument.instrument,
            provider=OperationalProvider.ALPACA_MARKET_DATA,
            source_identity="ALPACA_ASSET_CATALOG_2026",
            observed_metadata_hash=SHA,
            validation_time=NOW,
            validation_state=EvidenceValidationState.VALIDATED,
            canonical_symbol_validated=True,
            exchange_validated=True,
            asset_type_validated=True,
            currency_validated=True,
            provider_code_validated=True,
            instrument_master_present=True,
        )
        for e in us_entries
    )
    rules = tuple(
        MarketRuleSourceEvidence(
            market=OperationalMarket.US,
            exchange=e.canonical_instrument.instrument.exchange,
            instrument=e.canonical_instrument.instrument,
            rule_categories=tuple(
                sorted(US_REQUIRED_RULE_CATEGORIES, key=lambda c: c.value)
            ),
            source_identity="NYSE_ARCA_AND_NASDAQ_RULEBOOK_2026",
            effective_date=date(2026, 1, 1),
            recorded_date=date(2026, 12, 23),
            source_document_hash=SHA,
            validation_state=EvidenceValidationState.VALIDATED,
        )
        for e in us_entries
    )
    mappings = {
        (
            e.canonical_instrument.instrument.symbol,
            e.canonical_instrument.instrument.exchange,
        ): MappingStatus.APPROVED_FOR_SCOPE_CONFIGURATION
        for e in us_entries
    }

    assessment = evaluate_us_first_paper_readiness(
        formal_scope=scope,
        alpaca_smoke=_passed_alpaca_smoke(),
        metadata_evidence=metadata,
        rule_evidence=rules,
        mapping_states=mappings,
    )
    assert assessment.us_track_status is MarketTrackStatus.READY_FOR_HUMAN_REVIEW
    assert assessment.cn_track_status is MarketTrackStatus.RESERVED_DEFERRED
    assert assessment.us_ready_for_human_review is True
    assert assessment.cn_ready_for_human_review is False
    assert assessment.dual_market_ready is False
    assert assessment.us_blocker_codes == ()
    assert assessment.paper_governance_approved is False
    assert assessment.paper_activation_authorized is False
    assert assessment.paper_enabled is False
    assert assessment.live_enabled is False


def test_alpaca_smoke_evidence_rejects_overclaim() -> None:
    with pytest.raises(ValueError, match="M6_10_ALPACA_SMOKE_EVIDENCE_OVERCLAIM"):
        SanitizedAlpacaSmokeEvidence(
            validated_at=NOW,
            feed_capability=AlpacaFeedClass.IEX_LIMITED,
            authentication=SmokeCheckState.PASS,
            freshness=SmokeCheckState.FAIL,
            mapping=SmokeCheckState.PASS,
            outcome=ProviderSmokeOutcome.PASSED,
            symbols_checked=("SPY", "QQQ"),
            network_calls=4,
        )


def test_load_sanitized_evidence_and_tamper_detection(tmp_path: Path) -> None:
    evidence = _passed_alpaca_smoke()
    evidence_file = tmp_path / "alpaca_smoke.json"
    evidence_file.write_text(
        json.dumps(evidence.model_dump(mode="json"), sort_keys=True),
        encoding="utf-8",
    )
    loaded = load_sanitized_alpaca_smoke_evidence(evidence_file)
    assert loaded.content_hash == evidence.content_hash
    assert loaded.outcome is ProviderSmokeOutcome.PASSED

    tampered_data = evidence.model_dump(mode="json")
    tampered_data["network_calls"] = 999
    evidence_file.write_text(
        json.dumps(tampered_data, sort_keys=True),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="M6_10_ALPACA_EVIDENCE_TAMPERED"):
        load_sanitized_alpaca_smoke_evidence(evidence_file)


def test_build_us_paper_review_packet_preserves_governance_gates() -> None:
    scope = _scope()
    smoke = _passed_alpaca_smoke()
    assessment = evaluate_us_first_paper_readiness(
        formal_scope=scope,
        alpaca_smoke=smoke,
    )
    packet = build_us_paper_review_packet(
        assessment=assessment,
        alpaca_smoke=smoke,
        generated_at=NOW,
    )
    assert packet.scope_mode == "US_ONLY_CN_RESERVED"
    assert packet.alpaca_smoke_evidence_hash == smoke.content_hash
    assert packet.alpaca_smoke_outcome is ProviderSmokeOutcome.PASSED
    assert packet.alpaca_feed_capability is AlpacaFeedClass.IEX_LIMITED
    assert packet.human_approval_required is True
    assert packet.paper_governance_approved is False
    assert packet.paper_activation_authorized is False
    assert packet.paper_enabled is False
    assert packet.live_enabled is False


def test_load_and_verify_us_governance_evidence_lifecycle(tmp_path: Path) -> None:
    missing = load_and_verify_us_governance_evidence(tmp_path / "missing.json")
    assert missing.file_status == "MISSING"
    assert missing.metadata_validated is False
    assert missing.rules_validated is False

    required_cats = sorted(c.value for c in US_REQUIRED_RULE_CATEGORIES)
    valid_payload = {
        "schema": "quantos.us_governance_evidence_template.v1",
        "instruments": [
            {
                "symbol": "SPY",
                "exchange": "ARCX",
                "metadata_evidence": {
                    "validation_state": "VALIDATED",
                    "source_identity": "NYSE_ARCA_CATALOG_2026",
                    "observed_metadata_hash": SHA,
                },
                "rule_source_evidence": {
                    "validation_state": "VALIDATED",
                    "required_categories": required_cats,
                    "source_identity": "NYSE_ARCA_RULEBOOK_2026",
                    "effective_date": "2026-01-01",
                    "source_document_hash": SHA,
                    "provider_is_rule_authority": False,
                    "numeric_rule_facts_persisted": False,
                },
            },
            {
                "symbol": "QQQ",
                "exchange": "XNAS",
                "metadata_evidence": {
                    "validation_state": "VALIDATED",
                    "source_identity": "NASDAQ_CATALOG_2026",
                    "observed_metadata_hash": SHA,
                },
                "rule_source_evidence": {
                    "validation_state": "VALIDATED",
                    "required_categories": required_cats,
                    "source_identity": "NASDAQ_RULEBOOK_2026",
                    "effective_date": "2026-01-01",
                    "source_document_hash": SHA,
                    "provider_is_rule_authority": False,
                    "numeric_rule_facts_persisted": False,
                },
            },
        ],
    }
    valid_file = tmp_path / "valid_us.json"
    valid_file.write_text(json.dumps(valid_payload), encoding="utf-8")
    ok = load_and_verify_us_governance_evidence(valid_file)
    assert ok.file_status == "VALIDATED"
    assert ok.metadata_validated is True
    assert ok.rules_validated is True
    assert ok.blockers == ()
    assert ok.paper_governance_approved is False
    assert ok.paper_enabled is False
    assert ok.live_enabled is False

    bad_payload = json.loads(json.dumps(valid_payload))
    bad_payload["instruments"][0]["rule_source_evidence"][
        "provider_is_rule_authority"
    ] = True
    bad_file = tmp_path / "bad_us.json"
    bad_file.write_text(json.dumps(bad_payload), encoding="utf-8")
    bad = load_and_verify_us_governance_evidence(bad_file)
    assert bad.file_status == "INVALID_OR_CONFLICT"
    assert bad.rules_validated is False
    assert "US_PROVIDER_NOT_RULE_AUTHORITY:SPY" in bad.blockers
