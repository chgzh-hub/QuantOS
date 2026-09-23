"""Synthetic governance tests for M1-43 Economic Carry Development."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal, cast
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.research.economic_carry_development_evaluation_artifacts import (
    EconomicCarryDevelopmentEvaluationStore,
)
from quantos.research.economic_carry_development_evaluation_models import (
    DEVELOPMENT_EXECUTION_CA_COMPONENT_HASHES,
    CorporateActionBlindAudit,
    EconomicCarryDevelopmentAccessGuard,
    EconomicCarryDevelopmentEvaluation,
    EconomicCarryReplayVerification,
    GraceZeroRealDataIdentity,
    MechanismAccountingSanity,
    StrategyRunFacts,
    compare_to_baseline,
    finalize_evaluation,
    finalize_replay,
    sequence_hash,
)
from quantos.research.economic_carry_development_protocol import (
    CORPORATE_ACTION_BINDING_HASH,
    CORPORATE_ACTION_COMPONENT_HASHES,
    CORPORATE_ACTION_QUALIFICATION_HASH,
    DEVELOPMENT_SNAPSHOT_HASH,
    HYPOTHESIS_5_HASH,
    M1_16_LEDGER_HASH,
    M1_41_READINESS_AMENDMENT_HASH,
    M1_41_SEMANTIC_SPECIFICATION_HASH,
    VALIDATION_SNAPSHOT_HASH,
    EconomicCarryCandidateClaimDecision,
    EconomicCarryEconomicMetrics,
    EconomicCarryEntitlementMetrics,
    EconomicCarryInstrumentClaimDecision,
    EconomicCarryMechanismDiagnostics,
    economic_carry_parameter_hash,
    select_development_candidate,
)
from quantos.research.exceptions import ResearchProtocolError

Instrument = Literal["SPY", "QQQ", "IWM"]
Exchange = Literal["ARCX", "XNAS"]
INSTRUMENTS: tuple[
    tuple[Instrument, Exchange],
    tuple[Instrument, Exchange],
    tuple[Instrument, Exchange],
] = (("SPY", "ARCX"), ("QQQ", "XNAS"), ("IWM", "ARCX"))
CANDIDATES: tuple[Literal[0], Literal[1], Literal[2]] = (0, 1, 2)
NONBASELINE: tuple[Literal[1], Literal[2]] = (1, 2)
PROTOCOL_HASH = "3aea90eb7eb5f50f72be645ecf9947980a1e7f54fa6c560b89ceb628e9720b7d"


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def diagnostics(candidate: int) -> EconomicCarryMechanismDiagnostics:
    return EconomicCarryMechanismDiagnostics(
        raw_regime_transition_count=10,
        executed_state_transition_count=10 - candidate * 2,
        executed_off_transition_count=5 - candidate,
        exit_deferral_count=candidate * 2,
        deferred_exit_bar_count=candidate * 4,
        continuous_invested_bar_count=100 + candidate * 5,
        time_invested=Decimal("0.50") + Decimal(candidate) / Decimal("100"),
        average_holding_duration=Decimal("10") + Decimal(candidate),
    )


def entitlement(events: int, *, income: str = "10") -> EconomicCarryEntitlementMetrics:
    return EconomicCarryEntitlementMetrics(
        dividend_entitlement_event_count=events,
        dividend_entitled_share_quantity=Decimal(events * 10),
        dividend_income=Decimal(income),
    )


def economic(candidate: int) -> EconomicCarryEconomicMetrics:
    return EconomicCarryEconomicMetrics(
        total_return=Decimal("0.10") - Decimal(candidate) / Decimal("100"),
        cagr=Decimal("0.02"),
        max_drawdown=Decimal("-0.15"),
        annualized_volatility=Decimal("0.12"),
        sharpe_ratio=Decimal("0.5") - Decimal(candidate) / Decimal("10"),
        turnover=Decimal("1") - Decimal(candidate) / Decimal("10"),
        execution_cost=Decimal("10") - Decimal(candidate),
        ending_equity=Decimal("11000") - Decimal(candidate * 100),
    )


def strategy_run(
    symbol: Instrument,
    exchange: Exchange,
    candidate: int,
    *,
    events: int | None = None,
) -> StrategyRunFacts:
    component = dict(
        zip(
            ("SPY", "QQQ", "IWM"),
            DEVELOPMENT_EXECUTION_CA_COMPONENT_HASHES,
            strict=True,
        )
    )[symbol]
    event_count = events if events is not None else 10 + int(candidate > 0)
    return StrategyRunFacts.model_validate(
        {
            "instrument": symbol,
            "exchange": exchange,
            "candidate": candidate,
            "candidate_parameter_hash": economic_carry_parameter_hash(candidate),
            "runtime_parameter_hash": economic_carry_parameter_hash(candidate),
            "input_hash": digest(f"input:{symbol}:{candidate}"),
            "result_hash": digest(f"result:{symbol}:{candidate}"),
            "metrics_hash": digest(f"metrics:{symbol}:{candidate}"),
            "corporate_action_component_hash": component,
            "corporate_action_accounting_version": 1,
            "corporate_action_source": "tiingo:eod:v1",
            "strategy_corporate_action_reads": 0,
            "position_path_frozen_before_accounting": True,
            "diagnostics": diagnostics(candidate),
            "entitlement": entitlement(event_count, income=str(100 - candidate)),
            "economic": economic(candidate),
        }
    )


def identity(symbol: Instrument) -> GraceZeroRealDataIdentity:
    states: tuple[Literal["ON", "OFF"], ...] = ("OFF", "ON", "ON", "OFF")
    value = sequence_hash(states)
    return GraceZeroRealDataIdentity(
        instrument=symbol,
        evaluation_bar_count=4,
        equality_bar_count=1,
        baseline_sequence_hash=value,
        candidate_zero_sequence_hash=value,
        baseline_transition_count=2,
        candidate_zero_transition_count=2,
        first_evaluation_state="OFF",
        final_state="OFF",
        equality_semantics_verified=True,
        complete_sequence_equal=True,
        passed=True,
    )


def blind_audit() -> CorporateActionBlindAudit:
    return CorporateActionBlindAudit(
        strategy_corporate_action_reads=0,
        runtime_parameter_fields=("exit_continuity_grace_bars", "sma_period"),
        forbidden_runtime_inputs_absent=True,
        position_path_frozen_before_accounting=True,
        accounting_sequence_verified=True,
        same_corporate_action_identity_across_candidates=True,
        passed=True,
    )


def build_evaluation(
    *, entitlement_override: dict[tuple[Instrument, int], int] | None = None
) -> EconomicCarryDevelopmentEvaluation:
    overrides = entitlement_override or {}
    runs = tuple(
        strategy_run(
            symbol,
            exchange,
            candidate,
            events=overrides.get((symbol, candidate)),
        )
        for symbol, exchange in INSTRUMENTS
        for candidate in CANDIDATES
    )
    by_key = {(item.instrument, item.candidate): item for item in runs}
    deltas = tuple(
        compare_to_baseline(by_key[(symbol, 0)], by_key[(symbol, candidate)])
        for candidate in NONBASELINE
        for symbol, _ in INSTRUMENTS
    )
    sanity = tuple(
        MechanismAccountingSanity.create(
            instrument=symbol,
            candidate=candidate,
            baseline=by_key[(symbol, 0)],
            candidate_run=by_key[(symbol, candidate)],
        )
        for candidate in NONBASELINE
        for symbol, _ in INSTRUMENTS
    )
    sanity_by_key = {(item.instrument, item.candidate): item for item in sanity}
    decisions = tuple(
        EconomicCarryInstrumentClaimDecision.create(
            instrument=symbol,
            candidate=candidate,
            baseline_diagnostics=by_key[(symbol, 0)].diagnostics,
            candidate_diagnostics=by_key[(symbol, candidate)].diagnostics,
            baseline_entitlement=by_key[(symbol, 0)].entitlement,
            candidate_entitlement=by_key[(symbol, candidate)].entitlement,
            baseline_economic=by_key[(symbol, 0)].economic,
            candidate_economic=by_key[(symbol, candidate)].economic,
            corporate_action_runtime_blind=True,
            accounting_identity_consistent=(
                sanity_by_key[(symbol, candidate)].state
                == "MECHANISM_AND_ACCOUNTING_SANITY_PASS"
            ),
        )
        for candidate in NONBASELINE
        for symbol, _ in INSTRUMENTS
    )
    summaries = tuple(
        EconomicCarryCandidateClaimDecision.create(
            candidate,
            cast(
                Any,
                tuple(item for item in decisions if item.candidate == candidate),
            ),
        )
        for candidate in NONBASELINE
    )
    selected = select_development_candidate(*cast(Any, summaries))
    anomaly = selected == "MECHANISM_IMPLEMENTATION_ANOMALY"
    return finalize_evaluation(
        {
            "hypothesis_hash": HYPOTHESIS_5_HASH,
            "ledger_hash": M1_16_LEDGER_HASH,
            "semantic_specification_hash": M1_41_SEMANTIC_SPECIFICATION_HASH,
            "readiness_amendment_hash": M1_41_READINESS_AMENDMENT_HASH,
            "development_protocol_hash": PROTOCOL_HASH,
            "development_snapshot_hash": DEVELOPMENT_SNAPSHOT_HASH,
            "corporate_action_qualification_hash": (
                CORPORATE_ACTION_QUALIFICATION_HASH
            ),
            "corporate_action_binding_hash": CORPORATE_ACTION_BINDING_HASH,
            "corporate_action_component_hashes": CORPORATE_ACTION_COMPONENT_HASHES,
            "execution_corporate_action_component_hashes": (
                DEVELOPMENT_EXECUTION_CA_COMPONENT_HASHES
            ),
            "corporate_action_accounting": "Corporate Action Accounting v1",
            "strategy_version_id": UUID(int=43),
            "strategy_version_status": "TESTING",
            "runtime_identity": (
                "simple_trend_filter_exit_continuity_grace_target_percent@1.0.0"
            ),
            "candidate_parameter_hashes": tuple(
                economic_carry_parameter_hash(value) for value in CANDIDATES
            ),
            "universe": ("SPY", "QQQ", "IWM"),
            "formal_strategy_runs": runs,
            "formal_benchmark_run_count": 0,
            "grace_zero_identity": tuple(identity(symbol) for symbol, _ in INSTRUMENTS),
            "corporate_action_blind_audit": blind_audit(),
            "candidate_deltas": deltas,
            "mechanism_accounting_sanity": sanity,
            "instrument_claim_decisions": decisions,
            "candidate_claim_decisions": summaries,
            "anomaly_state": (
                "ACCOUNTING_OR_MECHANISM_IMPLEMENTATION_ANOMALY"
                if anomaly
                else "NO_IMPLEMENTATION_OR_ACCOUNTING_ANOMALY"
            ),
            "selected_candidate": (
                "DEVELOPMENT_BLOCKED_BY_MECHANISM_IMPLEMENTATION_ANOMALY"
                if anomaly
                else selected
            ),
            "selection_rationale": "Frozen synthetic selection.",
            "no_post_hoc_candidate_expansion": True,
            "entitlement_metric_role": "SOLE_PRIMARY_CLAIM_CRITERION",
            "economic_metrics_role": "DESCRIPTIVE_ONLY",
            "contamination_disclosure": (
                "2010-2017 is multi-hypothesis observed Development data.",
            ),
            "development_state": "OBSERVED_FOR_ECONOMIC_CARRY_DEVELOPMENT",
            "logical_observations": 1,
            "validation_state": "NOT_EXECUTED_FOR_ECONOMIC_CARRY",
            "validation_bars_access": 0,
            "validation_strategy_runs": 0,
            "validation_accounting_runs": 0,
            "validation_entitlement_metrics": 0,
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "provider_calls": 0,
            "code_provenance": "base_git:test;sources:{}",
        }
    )


def replay(
    evaluation: EconomicCarryDevelopmentEvaluation,
) -> EconomicCarryReplayVerification:
    return finalize_replay(
        {
            "evaluation_hash": evaluation.evaluation_hash,
            "formal_strategy_runs": evaluation.formal_strategy_runs,
            "replay_strategy_runs": evaluation.formal_strategy_runs,
            "replayed_evaluation_hash": evaluation.evaluation_hash,
            "strategy_result_hashes_equal": True,
            "strategy_metrics_hashes_equal": True,
            "diagnostics_equal": True,
            "entitlement_metrics_equal": True,
            "economic_metrics_equal": True,
            "decisions_equal": True,
            "selection_equal": True,
            "logical_observation_delta": 0,
        }
    )


def test_exact_nine_run_matrix_no_benchmark_and_candidates_frozen() -> None:
    result = build_evaluation()
    assert len(result.formal_strategy_runs) == 9
    assert result.formal_benchmark_run_count == 0
    assert {item.candidate for item in result.formal_strategy_runs} == {0, 1, 2}
    document = result.formal_strategy_runs[0].model_dump()
    document["candidate"] = 3
    with pytest.raises((ValidationError, ValueError)):
        StrategyRunFacts.model_validate(document)


def test_grace_zero_complete_real_stream_identity_is_frozen() -> None:
    item = identity("SPY")
    assert item.complete_sequence_equal is True
    assert item.equality_semantics_verified is True
    assert item.passed is True


def test_ca_blind_audit_and_accounting_order_are_frozen() -> None:
    result = build_evaluation()
    assert result.corporate_action_blind_audit.strategy_corporate_action_reads == 0
    assert result.corporate_action_blind_audit.passed is True
    assert all(
        item.position_path_frozen_before_accounting
        for item in result.formal_strategy_runs
    )


def test_equal_entitlement_is_normal_non_support() -> None:
    result = build_evaluation(
        entitlement_override={("SPY", 1): 10, ("QQQ", 1): 10, ("IWM", 1): 10}
    )
    candidate = result.candidate_claim_decisions[0]
    assert candidate.supported_instrument_count == 0
    assert candidate.state == "MULTI_INSTRUMENT_CLAIM_CRITERION_FAIL"
    assert result.anomaly_state == "NO_IMPLEMENTATION_OR_ACCOUNTING_ANOMALY"


def test_entitlement_below_baseline_blocks_as_anomaly() -> None:
    result = build_evaluation(entitlement_override={("SPY", 1): 9})
    assert result.anomaly_state == "ACCOUNTING_OR_MECHANISM_IMPLEMENTATION_ANOMALY"
    assert result.selected_candidate == (
        "DEVELOPMENT_BLOCKED_BY_MECHANISM_IMPLEMENTATION_ANOMALY"
    )


def test_two_of_three_passes_and_both_candidates_select_smaller_change() -> None:
    result = build_evaluation()
    assert tuple(
        item.supported_instrument_count for item in result.candidate_claim_decisions
    ) == (3, 3)
    assert result.selected_candidate == 1


def test_income_return_and_entitlement_magnitude_do_not_override() -> None:
    result = build_evaluation()
    assert result.selected_candidate == 1
    assert result.economic_metrics_role == "DESCRIPTIVE_ONLY"
    assert result.entitlement_metric_role == "SOLE_PRIMARY_CLAIM_CRITERION"
    assert result.formal_strategy_runs[1].economic.total_return < (
        result.formal_strategy_runs[0].economic.total_return
    )


def test_access_guard_blocks_validation_other_snapshot_and_wrong_range() -> None:
    with pytest.raises(ResearchProtocolError, match="Validation"):
        EconomicCarryDevelopmentAccessGuard.require_access(
            snapshot_hash=VALIDATION_SNAPSHOT_HASH,
            start=date(2018, 1, 1),
            end_exclusive=date(2022, 1, 1),
        )
    with pytest.raises(ResearchProtocolError, match="Only the frozen"):
        EconomicCarryDevelopmentAccessGuard.require_access(
            snapshot_hash="0" * 64,
            start=date(2010, 1, 1),
            end_exclusive=date(2018, 1, 1),
        )
    with pytest.raises(ResearchProtocolError, match="interval"):
        EconomicCarryDevelopmentAccessGuard.require_access(
            snapshot_hash=DEVELOPMENT_SNAPSHOT_HASH,
            start=date(2011, 1, 1),
            end_exclusive=date(2018, 1, 1),
        )


def test_replay_exact_equality_and_one_logical_observation() -> None:
    evaluation = build_evaluation()
    result = replay(evaluation)
    assert result.logical_observation_delta == 0
    assert result.replayed_evaluation_hash == evaluation.evaluation_hash
    document = result.model_dump()
    rows = list(document["replay_strategy_runs"])
    rows[0] = {**rows[0], "result_hash": digest("different")}
    document["replay_strategy_runs"] = rows
    with pytest.raises(ValidationError, match="replay differs"):
        EconomicCarryReplayVerification.model_validate(document)


def test_artifact_freeze_reload_tamper_and_replay_binding(tmp_path: Path) -> None:
    evaluation = build_evaluation()
    replay_result = replay(evaluation)
    store = EconomicCarryDevelopmentEvaluationStore(tmp_path)
    store.write_evaluation(evaluation)
    assert store.load_evaluation() == evaluation
    store.write_replay(evaluation, replay_result)
    assert store.load_replay(evaluation) == replay_result
    original = store.evaluation_path.read_bytes()
    with pytest.raises(ResearchProtocolError, match="identity conflict"):
        store.write_evaluation(
            evaluation.model_copy(update={"selection_rationale": "changed"})
        )
    assert store.evaluation_path.read_bytes() == original
    document = json.loads(store.replay_path.read_text())
    document["logical_observation_delta"] = 1
    store.replay_path.write_text(json.dumps(document))
    with pytest.raises(ResearchProtocolError, match="integrity"):
        store.load_replay(evaluation)


def test_protection_and_zero_side_effect_literals_are_frozen() -> None:
    result = build_evaluation()
    assert result.strategy_version_status == "TESTING"
    assert result.provider_calls == 0
    assert result.validation_bars_access == 0
    assert result.validation_strategy_runs == 0
    assert result.validation_accounting_runs == 0
    assert result.validation_entitlement_metrics == 0
    assert result.validation_state == "NOT_EXECUTED_FOR_ECONOMIC_CARRY"
    assert result.year_2027_state == "NOT_FETCHED / NOT_OBSERVED"
    assert result.year_2027_metadata_count == 0
    assert result.logical_observations == 1
