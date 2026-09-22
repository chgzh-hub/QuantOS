"""Synthetic-only M1-39 Turnover Control evidence-synthesis tests."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.turnover_control_development_protocol import (
    TurnoverEconomicMetrics,
    TurnoverMechanismMetrics,
)
from quantos.research.turnover_control_evidence_synthesis_artifacts import (
    TurnoverControlEvidenceSynthesisStore,
)
from quantos.research.turnover_control_evidence_synthesis_models import (
    DEVELOPMENT_EVALUATION_HASH,
    DEVELOPMENT_PROTOCOL_HASH,
    HYPOTHESIS_HASH,
    LEDGER_HASH,
    SEMANTIC_SPECIFICATION_HASH,
    VALIDATION_EVALUATION_HASH,
    VALIDATION_PROTOCOL_HASH,
    VALIDATION_SEAL_HASH,
    CandidateGovernance,
    ContaminationStatus,
    EconomicEvidence,
    Instrument,
    MechanismEvidence,
    Period,
    SynthesisSideEffects,
    TurnoverControlEvidenceSynthesisGuard,
    economic_delta,
    finalize_synthesis,
)

INSTRUMENTS: tuple[Instrument, Instrument, Instrument] = ("SPY", "QQQ", "IWM")


def _mechanism(*, candidate: bool) -> TurnoverMechanismMetrics:
    return TurnoverMechanismMetrics(
        raw_regime_transition_count=8 if candidate else 10,
        off_to_on_transition_count=4 if candidate else 5,
        on_to_off_transition_count=4 if candidate else 5,
        round_trip_count=4 if candidate else 5,
        average_holding_duration=Decimal("8") if candidate else Decimal("6"),
        time_invested=Decimal("0.60"),
        average_capital_deployed=Decimal("0.59"),
        turnover=Decimal("2") if candidate else Decimal("3"),
        execution_cost=Decimal("20") if candidate else Decimal("30"),
    )


def _economic(*, role: str) -> TurnoverEconomicMetrics:
    total_return = {
        "comparator": Decimal("0.10"),
        "candidate": Decimal("0.20"),
        "benchmark": Decimal("0.50"),
    }[role]
    return TurnoverEconomicMetrics(
        total_return=total_return,
        cagr=total_return / Decimal("2"),
        max_drawdown=(Decimal("-0.10") if role == "candidate" else Decimal("-0.15")),
        annualized_volatility=(
            Decimal("0.16") if role == "candidate" else Decimal("0.15")
        ),
        sharpe_ratio=total_return,
        dividend_income=Decimal("60") if role == "candidate" else Decimal("50"),
        ending_equity=Decimal("12000") if role == "candidate" else Decimal("11000"),
    )


def _mechanism_evidence(period: Period, instrument: Instrument) -> MechanismEvidence:
    comparator = _mechanism(candidate=False)
    candidate = _mechanism(candidate=True)
    return MechanismEvidence(
        period=period,
        instrument=instrument,
        comparator=comparator,
        candidate=candidate,
        raw_transition_delta=-2,
        turnover_delta=Decimal("-1"),
        execution_cost_delta=Decimal("-10"),
        transition_sanity=True,
        direction_integrity=True,
        supported=True,
    )


def _economic_evidence(period: Period, instrument: Instrument) -> EconomicEvidence:
    comparator = _economic(role="comparator")
    candidate = _economic(role="candidate")
    benchmark = _economic(role="benchmark")
    return EconomicEvidence(
        period=period,
        instrument=instrument,
        candidate=candidate,
        comparator=comparator,
        benchmark=benchmark,
        candidate_minus_comparator=economic_delta(candidate, comparator),
        candidate_return_above_comparator=True,
        benchmark_return_above_candidate=True,
        role="DESCRIPTIVE_ECONOMIC_EVIDENCE",
    )


def _synthesis() -> Any:
    return finalize_synthesis(
        {
            "hypothesis_name": "Turnover Control",
            "hypothesis_hash": HYPOTHESIS_HASH,
            "ledger_hash": LEDGER_HASH,
            "semantic_specification_hash": SEMANTIC_SPECIFICATION_HASH,
            "development_protocol_hash": DEVELOPMENT_PROTOCOL_HASH,
            "development_evaluation_hash": DEVELOPMENT_EVALUATION_HASH,
            "validation_protocol_hash": VALIDATION_PROTOCOL_HASH,
            "validation_seal_hash": VALIDATION_SEAL_HASH,
            "validation_evaluation_hash": VALIDATION_EVALUATION_HASH,
            "mechanism": "SYMMETRIC_SMA_HYSTERESIS_BAND",
            "selected_candidate_bps": 25,
            "candidate_governance": CandidateGovernance(
                candidate_25_bps="FROZEN_AFTER_DEVELOPMENT_AND_VALIDATION",
                candidate_50_bps=(
                    "DEVELOPMENT_SUPPORTED_NOT_SELECTED_VALIDATION_NOT_AUTHORIZED"
                ),
                candidate_50_development_supported=True,
                candidate_50_validation_strategy_runs=0,
                candidate_50_validation_performance_reads=0,
                candidate_50_validation_metrics=0,
                candidate_50_rescue_prohibited=True,
            ),
            "development_evidence": tuple(
                _mechanism_evidence("DEVELOPMENT", item) for item in INSTRUMENTS
            ),
            "validation_evidence": tuple(
                _mechanism_evidence("VALIDATION", item) for item in INSTRUMENTS
            ),
            "development_supported_count": 3,
            "validation_supported_count": 3,
            "development_mechanism_state": "SUPPORTED",
            "validation_outcome": "MECHANISM_CONFIRMED",
            "validation_classification": "HYPOTHESIS_SPECIFIC_VALIDATION",
            "mechanism_replication_state": "MECHANISM_REPLICATED",
            "development_economic_summary": tuple(
                _economic_evidence("DEVELOPMENT", item) for item in INSTRUMENTS
            ),
            "validation_economic_summary": tuple(
                _economic_evidence("VALIDATION", item) for item in INSTRUMENTS
            ),
            "benchmark_context": (
                "FULLY_INVESTED_BENCHMARK_RETURN_HIGHER_ON_ALL_SIX_COMPARISONS"
            ),
            "economic_evidence_state": (
                "ECONOMICALLY_POSITIVE_VS_BASELINE_BUT_BENCHMARK_LAGGING"
            ),
            "economic_metrics_affect_mechanism_decision": False,
            "contamination_classification": (
                ContaminationStatus(
                    year=2025,
                    state="EVALUATED / STRICT_HOLDOUT_CONSUMED",
                    role="HISTORICAL_EVIDENCE_ONLY",
                ),
                ContaminationStatus(
                    year=2026,
                    state="CONTAMINATED / PARTIALLY_EVALUATED",
                    role="NOT_STRICT_HOLDOUT_ELIGIBLE",
                ),
                ContaminationStatus(
                    year=2027,
                    state="NOT_FETCHED / NOT_OBSERVED",
                    role="FUTURE_STRICT_HOLDOUT_CANDIDATE",
                ),
            ),
            "future_strict_holdout_decision": (
                "DEFER_FUTURE_STRICT_HOLDOUT_PREREGISTRATION"
            ),
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "year_2027_protection": "PROTECTED_AND_DEFERRED",
            "overall_research_state": ("MECHANISM_REPLICATED_FUTURE_HOLDOUT_DEFERRED"),
            "side_effects": SynthesisSideEffects(),
            "code_provenance": "base_git:test;sources:{}",
        }
    )


def test_authority_hashes_are_exact() -> None:
    assert HYPOTHESIS_HASH == (
        "a63b046fbf587a0a9f2aa6fbd9214397a2e869b863306bc80017a7a4c06c92e8"
    )
    assert LEDGER_HASH == (
        "5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb"
    )
    assert SEMANTIC_SPECIFICATION_HASH == (
        "128c0e40988fcb88c0a7e25654ac29d2538d868aa01a9bbb3794aaed8aa49cc1"
    )
    assert DEVELOPMENT_PROTOCOL_HASH == (
        "b7813f6549d535e7e3f13dde778fda9694999ceb29286eee0d789c1815b8dd9b"
    )
    assert DEVELOPMENT_EVALUATION_HASH == (
        "bb268dd473fe35816dbe6dc50f65e18505ffc75053004f9bc07545b417844166"
    )
    assert VALIDATION_PROTOCOL_HASH == (
        "0b96383df8ee4e613d059ef3daa7a6f1c6757d27b3b19c48cf923f14a58e01c4"
    )
    assert VALIDATION_SEAL_HASH == (
        "6727545dcedc57e8a1f5962547e219f692707b4d194a3fdade800fecf3232bb8"
    )
    assert VALIDATION_EVALUATION_HASH == (
        "db52fb23a54f3231bf900b55e86d489b9e5e87b04d0fdc5a11c4a07f5b9baeeb"
    )


def test_three_of_three_replication_and_candidate_freeze() -> None:
    synthesis = _synthesis()
    assert synthesis.development_supported_count == 3
    assert synthesis.validation_supported_count == 3
    assert synthesis.mechanism_replication_state == "MECHANISM_REPLICATED"
    assert synthesis.candidate_governance.candidate_25_bps.startswith("FROZEN")


def test_candidate_50_cannot_be_rescued_or_accessed() -> None:
    governance = _synthesis().candidate_governance
    assert governance.candidate_50_bps.endswith("VALIDATION_NOT_AUTHORIZED")
    assert governance.candidate_50_rescue_prohibited
    assert governance.candidate_50_validation_strategy_runs == 0
    assert governance.candidate_50_validation_performance_reads == 0
    assert governance.candidate_50_validation_metrics == 0


def test_economic_evidence_is_descriptive_and_benchmark_cannot_override() -> None:
    synthesis = _synthesis()
    rows = (
        *synthesis.development_economic_summary,
        *synthesis.validation_economic_summary,
    )
    assert all(item.role == "DESCRIPTIVE_ECONOMIC_EVIDENCE" for item in rows)
    assert all(item.candidate_return_above_comparator for item in rows)
    assert all(item.benchmark_return_above_candidate for item in rows)
    assert synthesis.economic_metrics_affect_mechanism_decision is False
    assert synthesis.mechanism_replication_state == "MECHANISM_REPLICATED"


def test_future_holdout_is_deferred_and_2027_untouched() -> None:
    synthesis = _synthesis()
    assert synthesis.future_strict_holdout_decision == (
        "DEFER_FUTURE_STRICT_HOLDOUT_PREREGISTRATION"
    )
    assert synthesis.overall_research_state == (
        "MECHANISM_REPLICATED_FUTURE_HOLDOUT_DEFERRED"
    )
    assert synthesis.year_2027_state == "NOT_FETCHED / NOT_OBSERVED"
    assert synthesis.year_2027_metadata_count == 0


@pytest.mark.parametrize(
    "action",
    [
        "PROVIDER_ACCESS",
        "SNAPSHOT_CREATION",
        "STRATEGY_RUN",
        "BENCHMARK_RUN",
        "BACKTEST_RUN",
        "REPLAY_RUN",
        "METRICS_RUN",
        "CANDIDATE_50_VALIDATION_ACCESS",
        "PARAMETER_ADJUSTMENT",
        "STRATEGY_VERSION_CREATION",
        "APPROVAL",
        "PAPER",
        "LIVE",
    ],
)
def test_zero_execution_gate_fails_closed(action: str) -> None:
    with pytest.raises(ValueError, match="frozen-artifact"):
        TurnoverControlEvidenceSynthesisGuard.reject_prohibited_action(action)


def test_any_2027_access_fails_closed() -> None:
    with pytest.raises(ValueError, match="frozen-artifact"):
        TurnoverControlEvidenceSynthesisGuard.reject_prohibited_action(
            "UNKNOWN", year=2027
        )


def test_synthesis_has_zero_side_effects() -> None:
    assert _synthesis().side_effects == SynthesisSideEffects()


def test_synthesis_is_deterministic_reloadable_and_tamper_evident(
    tmp_path: Path,
) -> None:
    first = _synthesis()
    second = _synthesis()
    assert first.synthesis_id == second.synthesis_id
    assert first.synthesis_hash == second.synthesis_hash
    document = first.model_dump(mode="json")
    assert "timestamp" not in document
    assert "operator" not in document
    assert "absolute_path" not in document
    store = TurnoverControlEvidenceSynthesisStore(tmp_path)
    store.write(first)
    assert store.load() == first
    store.path.write_text(
        store.path.read_text().replace(
            '"year_2027_metadata_count": 0',
            '"year_2027_metadata_count": 1',
        )
    )
    with pytest.raises(ResearchProtocolError, match="integrity"):
        store.load()
