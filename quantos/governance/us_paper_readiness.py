"""M6-10 US-first Paper readiness evaluation with explicit CN interface reservation.

Allows QuantOS to progress US-only Paper activation preparation (SPY/ARCX,
QQQ/XNAS via Alpaca read-only market data) while preserving CN A-share
(510300/SSE, 159915/SZSE via QMT gateway) contracts as explicitly deferred
and isolated.

Safety invariants:
- US readiness never implies CN or dual-market readiness.
- CN instruments remain explicitly blocked from activation while deferred.
- Passing smoke and evidence checks prepares a human governance review packet;
  it never enables PAPER_ENABLED or LIVE_ENABLED.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from typing import Literal, Self

from pydantic import model_validator

from quantos.core.models.strategy import Sha256Hex
from quantos.core.types import NonEmptyStr, UtcDateTime
from quantos.execution.paper_feed_models import FeedSealedModel
from quantos.governance.dual_market_configuration import M6FormalPaperInstrumentScope
from quantos.governance.dual_market_evidence_verifier import (
    VerifiedInstrumentEvidenceResult,
    evaluate_dual_market_evidence_readiness,
)
from quantos.governance.runtime_provider_validation import (
    EvidenceValidationState,
    InstrumentMetadataValidationEvidence,
    InstrumentReadinessState,
    MarketRuleSourceEvidence,
)
from quantos.providers.alpaca.adapter import AlpacaFeedClass
from quantos.providers.operational_models import (
    MappingStatus,
    OperationalMarket,
    OperationalProvider,
)
from quantos.providers.smoke import ProviderSmokeOutcome, SmokeCheckState


class MarketTrackStatus(StrEnum):
    """Per-market operational track status."""

    ACTIVE_PREPARATION = "ACTIVE_PREPARATION"
    READY_FOR_HUMAN_REVIEW = "READY_FOR_HUMAN_REVIEW"
    RESERVED_DEFERRED = "RESERVED_DEFERRED"
    BLOCKED = "BLOCKED"


class SanitizedAlpacaSmokeEvidence(FeedSealedModel):
    """Secret-free, price-free serialized evidence from an explicit Alpaca smoke."""

    provider: Literal[OperationalProvider.ALPACA_MARKET_DATA] = (
        OperationalProvider.ALPACA_MARKET_DATA
    )
    validated_at: UtcDateTime
    feed_capability: AlpacaFeedClass
    authentication: SmokeCheckState
    freshness: SmokeCheckState
    mapping: SmokeCheckState
    outcome: ProviderSmokeOutcome
    symbols_checked: tuple[Literal["SPY", "QQQ"], ...]
    network_calls: int
    trading_api_calls: Literal[0] = 0
    secret_values_retained: Literal[False] = False
    raw_payloads_retained: Literal[False] = False
    reason_codes: tuple[NonEmptyStr, ...] = ()

    @model_validator(mode="after")
    def validate_truthful_outcome(self) -> Self:
        passed = (
            self.authentication is SmokeCheckState.PASS
            and self.freshness is SmokeCheckState.PASS
            and self.mapping is SmokeCheckState.PASS
            and set(self.symbols_checked) == {"SPY", "QQQ"}
            and self.feed_capability
            in {AlpacaFeedClass.IEX_LIMITED, AlpacaFeedClass.SIP_CONSOLIDATED}
            and self.network_calls > 0
            and not self.reason_codes
        )
        if self.outcome is ProviderSmokeOutcome.PASSED and not passed:
            raise ValueError("M6_10_ALPACA_SMOKE_EVIDENCE_OVERCLAIM")
        if self.network_calls < 0:
            raise ValueError("M6_10_ALPACA_NETWORK_CALLS_INVALID")
        return self


class UsFirstPaperReadinessAssessment(FeedSealedModel):
    """US-only Paper activation readiness with explicit CN interface reservation."""

    scope_mode: Literal["US_ONLY_CN_RESERVED"] = "US_ONLY_CN_RESERVED"
    formal_scope_hash: Sha256Hex
    us_track_status: MarketTrackStatus
    cn_track_status: Literal[MarketTrackStatus.RESERVED_DEFERRED] = (
        MarketTrackStatus.RESERVED_DEFERRED
    )
    cn_reservation_reason: NonEmptyStr = (
        "CN_INTERFACE_RESERVED_WINDOWS_QMT_UNAVAILABLE"
    )
    us_instruments: tuple[VerifiedInstrumentEvidenceResult, ...]
    cn_reserved_symbols: tuple[Literal["510300", "159915"], ...] = (
        "510300",
        "159915",
    )
    alpaca_smoke_passed: bool
    us_ready_for_human_review: bool
    cn_ready_for_human_review: Literal[False] = False
    dual_market_ready: Literal[False] = False
    us_blocker_codes: tuple[NonEmptyStr, ...]
    paper_governance_approved: Literal[False] = False
    paper_activation_authorized: Literal[False] = False
    paper_enabled: Literal[False] = False
    live_enabled: Literal[False] = False

    @model_validator(mode="after")
    def validate_us_only_invariants(self) -> Self:
        if len(self.us_instruments) != 2:
            raise ValueError("M6_10_US_INSTRUMENT_SCOPE_INCOMPLETE")
        if any(item.market is not OperationalMarket.US for item in self.us_instruments):
            raise ValueError("M6_10_NON_US_INSTRUMENT_IN_US_TRACK")
        expected_ready = (
            self.alpaca_smoke_passed
            and all(
                item.readiness is InstrumentReadinessState.READY_FOR_ACTIVATION_REVIEW
                for item in self.us_instruments
            )
            and not self.us_blocker_codes
        )
        if self.us_ready_for_human_review != expected_ready:
            raise ValueError("M6_10_US_READINESS_OVERCLAIM")
        if (
            self.us_track_status is MarketTrackStatus.READY_FOR_HUMAN_REVIEW
            and not self.us_ready_for_human_review
        ):
            raise ValueError("M6_10_US_TRACK_STATUS_OVERCLAIM")
        return self


def evaluate_us_first_paper_readiness(
    *,
    formal_scope: M6FormalPaperInstrumentScope,
    alpaca_smoke: SanitizedAlpacaSmokeEvidence | None = None,
    metadata_evidence: Sequence[InstrumentMetadataValidationEvidence] = (),
    rule_evidence: Sequence[MarketRuleSourceEvidence] = (),
    mapping_states: dict[tuple[str, str], MappingStatus] | None = None,
) -> UsFirstPaperReadinessAssessment:
    """Evaluate US-only readiness while keeping CN interfaces reserved & isolated."""
    smoke_passed = (
        alpaca_smoke is not None
        and alpaca_smoke.outcome is ProviderSmokeOutcome.PASSED
    )
    us_market_data_state = (
        EvidenceValidationState.VALIDATED
        if smoke_passed
        else (
            EvidenceValidationState.BLOCKED
            if alpaca_smoke is not None
            and alpaca_smoke.outcome is ProviderSmokeOutcome.FAILED
            else EvidenceValidationState.PENDING
        )
    )
    market_data_states = {
        (
            entry.canonical_instrument.instrument.symbol,
            entry.canonical_instrument.instrument.exchange,
        ): us_market_data_state
        for entry in formal_scope.entries
        if entry.market is OperationalMarket.US
    }

    dual_summary = evaluate_dual_market_evidence_readiness(
        formal_scope=formal_scope,
        metadata_evidence=metadata_evidence,
        rule_evidence=rule_evidence,
        mapping_states=mapping_states,
        market_data_states=market_data_states,
    )

    us_results = tuple(
        item
        for item in dual_summary.instrument_results
        if item.market is OperationalMarket.US
    )
    us_blockers: list[str] = []
    if alpaca_smoke is None:
        us_blockers.append("ALPACA_READ_ONLY_SMOKE_EVIDENCE_MISSING")
    elif not smoke_passed:
        us_blockers.append(f"ALPACA_SMOKE_NOT_PASSED:{alpaca_smoke.outcome.value}")
    for item in us_results:
        us_blockers.extend(item.blockers)

    deduped_us_blockers = tuple(dict.fromkeys(us_blockers))
    any_us_blocked = any(
        item.readiness is InstrumentReadinessState.BLOCKED for item in us_results
    )
    us_ready = smoke_passed and not deduped_us_blockers and all(
        item.readiness is InstrumentReadinessState.READY_FOR_ACTIVATION_REVIEW
        for item in us_results
    )

    if any_us_blocked or (
        alpaca_smoke is not None
        and alpaca_smoke.outcome is ProviderSmokeOutcome.FAILED
    ):
        track_status = MarketTrackStatus.BLOCKED
    elif us_ready:
        track_status = MarketTrackStatus.READY_FOR_HUMAN_REVIEW
    else:
        track_status = MarketTrackStatus.ACTIVE_PREPARATION

    return UsFirstPaperReadinessAssessment(
        formal_scope_hash=formal_scope.content_hash,
        us_track_status=track_status,
        us_instruments=us_results,
        alpaca_smoke_passed=smoke_passed,
        us_ready_for_human_review=us_ready,
        us_blocker_codes=deduped_us_blockers,
    )


class UsPaperGovernanceReviewPacket(FeedSealedModel):
    """Auditable human-governance review packet for US-only Paper scope."""

    packet_version: Literal["M6_10_US_ONLY_REVIEW_V1"] = "M6_10_US_ONLY_REVIEW_V1"
    generated_at: UtcDateTime
    scope_mode: Literal["US_ONLY_CN_RESERVED"] = "US_ONLY_CN_RESERVED"
    us_track_status: MarketTrackStatus
    cn_track_status: Literal[MarketTrackStatus.RESERVED_DEFERRED] = (
        MarketTrackStatus.RESERVED_DEFERRED
    )
    cn_reservation_reason: NonEmptyStr
    alpaca_smoke_evidence_hash: Sha256Hex | None = None
    alpaca_smoke_outcome: ProviderSmokeOutcome | None = None
    alpaca_feed_capability: AlpacaFeedClass | None = None
    us_symbols: tuple[Literal["SPY", "QQQ"], ...] = ("SPY", "QQQ")
    cn_reserved_symbols: tuple[Literal["510300", "159915"], ...] = (
        "510300",
        "159915",
    )
    us_ready_for_human_review: bool
    remaining_us_blockers: tuple[NonEmptyStr, ...]
    human_approval_required: Literal[True] = True
    paper_governance_approved: Literal[False] = False
    paper_activation_authorized: Literal[False] = False
    paper_enabled: Literal[False] = False
    live_enabled: Literal[False] = False


def load_sanitized_alpaca_smoke_evidence(
    path: Path,
) -> SanitizedAlpacaSmokeEvidence:
    """Load and tamper-verify a serialized SanitizedAlpacaSmokeEvidence JSON."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("M6_10_ALPACA_EVIDENCE_INVALID_JSON")
    recorded_hash = raw.get("content_hash")
    if not isinstance(recorded_hash, str) or len(recorded_hash) != 64:
        raise ValueError("M6_10_ALPACA_EVIDENCE_HASH_MISSING")
    payload = {key: value for key, value in raw.items() if key != "content_hash"}
    evidence = SanitizedAlpacaSmokeEvidence.model_validate(payload)
    if evidence.content_hash != recorded_hash:
        raise ValueError("M6_10_ALPACA_EVIDENCE_TAMPERED")
    return evidence


def build_us_paper_review_packet(
    *,
    assessment: UsFirstPaperReadinessAssessment,
    alpaca_smoke: SanitizedAlpacaSmokeEvidence | None,
    generated_at: datetime | None = None,
) -> UsPaperGovernanceReviewPacket:
    """Create a deterministic US-only human governance review packet."""
    ts = generated_at if generated_at is not None else datetime.now(timezone.utc)
    return UsPaperGovernanceReviewPacket(
        generated_at=ts,
        us_track_status=assessment.us_track_status,
        cn_reservation_reason=assessment.cn_reservation_reason,
        alpaca_smoke_evidence_hash=(
            alpaca_smoke.content_hash if alpaca_smoke is not None else None
        ),
        alpaca_smoke_outcome=(
            alpaca_smoke.outcome if alpaca_smoke is not None else None
        ),
        alpaca_feed_capability=(
            alpaca_smoke.feed_capability if alpaca_smoke is not None else None
        ),
        us_ready_for_human_review=assessment.us_ready_for_human_review,
        remaining_us_blockers=assessment.us_blocker_codes,
    )
