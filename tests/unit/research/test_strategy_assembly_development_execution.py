"""Synthetic M2-05 Assembly Development execution governance tests."""

from __future__ import annotations

import hashlib
import inspect
import json
from decimal import Decimal
from pathlib import Path
from typing import Literal, cast
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.strategy_assembly_development_evaluation_artifacts import (
    StrategyAssemblyDevelopmentEvaluationStore,
)
from quantos.research.strategy_assembly_development_evaluation_models import (
    CONFIGURATION_HASHES,
    AssemblyConfigurationAcceptability,
    AssemblyEconomicMetrics,
    AssemblyEquivalenceEvidence,
    AssemblyIntegrityMetrics,
    AssemblyRedundancyAssessment,
    AssemblyStrategyRunFacts,
    AssemblyTransitionDiagnostics,
    ConfigurationCode,
    Instrument,
    InstrumentRedundancyMetrics,
    StrategyAssemblyDevelopmentEvaluation,
    finalize_evaluation,
    finalize_replay,
)
from quantos.strategy.assembly_semantics import (
    AssemblyFeatureFlags,
    AssemblyState,
    Regime,
    baseline_raw_regime,
    evaluate_visible_bar,
    hysteresis_regime,
)
from quantos.strategy.research import register_research_strategies
from quantos.strategy.research.assembly import (
    ASSEMBLY_RUNTIME_CODE,
    ASSEMBLY_RUNTIME_VERSION,
    StrategyAssemblyParameters,
    configuration_flags,
)
from quantos.strategy.runtime import StrategyRuntimeRegistry
from scripts.execute_strategy_assembly_development import (
    ACCEPTABILITY_CONFIGURATIONS,
    COMPARISONS,
    CONFIGURATIONS,
    DEVELOPMENT_SNAPSHOT_HASH,
    EXPECTED_AMENDMENT_HASH,
    EXPECTED_BLOCKED_HASH,
    EXPECTED_DECISION_HASH,
    EXPECTED_EFFECTIVE_HASH,
    EXPECTED_HANDOFF_HASH,
    EXPECTED_PROTOCOL_HASH,
    EXPECTED_SPECIFICATION_HASH,
    INSTRUMENTS,
    _acceptability,
    _average_holding_duration,
    _comparison,
    _integrity_delta,
    _interaction_conclusions,
    _redundancy,
    _selection,
    _transition_locations,
)

SMA = Decimal("100")
ZERO_HASH = "0" * 64


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _diagnostics(
    instrument: Instrument,
    configuration: ConfigurationCode,
) -> AssemblyTransitionDiagnostics:
    state_identity = (
        f"{instrument}-{configuration}"
        if configuration != "C2"
        else f"{instrument}-C2-distinct-from-C1"
    )
    return AssemblyTransitionDiagnostics(
        raw_transition_count=4,
        h4_transition_count=3,
        h1_confirmed_transition_count=2 if configuration in {"C2", "C4"} else 0,
        h2_blocked_exit_count=1 if configuration in {"C3", "C4"} else 0,
        latched_exit_count=1 if configuration in {"C3", "C4"} else 0,
        latched_exit_execution_count=0,
        cancelled_latched_exit_count=1 if configuration in {"C3", "C4"} else 0,
        final_exit_transition_count=2,
        final_strategy_transition_count=4,
        average_holding_duration=Decimal("10"),
        time_invested=Decimal("0.5"),
        turnover=Decimal("2"),
        execution_cost=Decimal("3"),
        final_state_sequence_hash=_hash(f"state-{state_identity}"),
        target_sequence_hash=_hash(f"target-{state_identity}"),
        transition_locations_hash=_hash(f"locations-{state_identity}"),
        final_state="OFF",
    )


def _run(
    instrument: Instrument,
    exchange: Literal["ARCX", "XNAS"],
    configuration: ConfigurationCode,
    *,
    duplicate_count: int = 0,
) -> AssemblyStrategyRunFacts:
    return AssemblyStrategyRunFacts(
        instrument=instrument,
        exchange=exchange,
        configuration=configuration,
        configuration_hash=CONFIGURATION_HASHES[configuration],
        runtime_parameter_hash=_hash(f"parameter-{configuration}"),
        input_hash=_hash(f"input-{instrument}-{configuration}"),
        result_hash=_hash(f"result-{instrument}-{configuration}"),
        metrics_hash=_hash(f"metrics-{instrument}-{configuration}"),
        diagnostics=_diagnostics(instrument, configuration),
        integrity=AssemblyIntegrityMetrics(
            impossible_transition_count=0,
            stale_latch_count=0,
            invalid_holding_age_transition_count=0,
            duplicate_transition_request_count=duplicate_count,
            target_state_desync_count=0,
            state_reset_anomaly_count=0,
        ),
        economic=AssemblyEconomicMetrics(
            total_return=Decimal("0.1"),
            cagr=Decimal("0.01"),
            max_drawdown=Decimal("-0.2"),
            annualized_volatility=Decimal("0.15"),
            sharpe_ratio=Decimal("0.4"),
            ending_equity=Decimal("11000"),
            dividend_income=Decimal("100"),
        ),
    )


def _runs() -> tuple[AssemblyStrategyRunFacts, ...]:
    return tuple(
        _run(symbol, exchange, configuration)
        for symbol, exchange in INSTRUMENTS
        for configuration in CONFIGURATIONS
    )


def _equivalence(
    configuration: Literal["C0", "C1"],
) -> tuple[
    AssemblyEquivalenceEvidence,
    AssemblyEquivalenceEvidence,
    AssemblyEquivalenceEvidence,
]:
    return cast(
        tuple[
            AssemblyEquivalenceEvidence,
            AssemblyEquivalenceEvidence,
            AssemblyEquivalenceEvidence,
        ],
        tuple(
            AssemblyEquivalenceEvidence(
                instrument=symbol,
                configuration=configuration,
                expected_state_sequence_hash=_hash(
                    f"{symbol}-{configuration}-expected-state"
                ),
                actual_state_sequence_hash=_hash(
                    f"{symbol}-{configuration}-expected-state"
                ),
                expected_target_sequence_hash=_hash(
                    f"{symbol}-{configuration}-expected-target"
                ),
                actual_target_sequence_hash=_hash(
                    f"{symbol}-{configuration}-expected-target"
                ),
                expected_transition_locations_hash=_hash(
                    f"{symbol}-{configuration}-expected-locations"
                ),
                actual_transition_locations_hash=_hash(
                    f"{symbol}-{configuration}-expected-locations"
                ),
                expected_transition_count=4,
                actual_transition_count=4,
                expected_final_state="OFF",
                actual_final_state="OFF",
                passed=True,
            )
            for symbol, _ in INSTRUMENTS
        ),
    )


def _evaluation(
    *,
    strategy_version_id: UUID | None = None,
) -> StrategyAssemblyDevelopmentEvaluation:
    runs = _runs()
    by_key = {(item.instrument, item.configuration): item for item in runs}
    comparisons = tuple(
        _comparison(by_key[(symbol, candidate)], by_key[(symbol, comparator)])
        for candidate, comparator in COMPARISONS
        for symbol, _ in INSTRUMENTS
    )
    acceptability = cast(
        tuple[
            AssemblyConfigurationAcceptability,
            AssemblyConfigurationAcceptability,
            AssemblyConfigurationAcceptability,
        ],
        tuple(_acceptability(code, by_key) for code in ACCEPTABILITY_CONFIGURATIONS),
    )
    redundancy = _redundancy(by_key)
    selected, rationale = _selection(acceptability, redundancy, equivalence_passed=True)
    return finalize_evaluation(
        {
            "m1_to_m2_handoff_hash": EXPECTED_HANDOFF_HASH,
            "architecture_decision_hash": EXPECTED_DECISION_HASH,
            "semantic_specification_hash": EXPECTED_SPECIFICATION_HASH,
            "original_protocol_hash": EXPECTED_PROTOCOL_HASH,
            "blocked_attempt_hash": EXPECTED_BLOCKED_HASH,
            "amendment_hash": EXPECTED_AMENDMENT_HASH,
            "effective_protocol_hash": EXPECTED_EFFECTIVE_HASH,
            "code_provenance_hash": _hash("code-provenance"),
            "runtime_identity": ("simple_trend_filter_assembled_target_percent@1.0.0"),
            "strategy_version_id": strategy_version_id or uuid4(),
            "strategy_version_status": "TESTING",
            "strategy_code_hash": _hash("code"),
            "strategy_spec_hash": _hash("spec"),
            "configuration_hashes": tuple(CONFIGURATION_HASHES.values()),
            "development_snapshot_hash": DEVELOPMENT_SNAPSHOT_HASH,
            "dataset_classification": ("MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET"),
            "evidence_classification": "ASSEMBLY_DEVELOPMENT_EVIDENCE",
            "formal_strategy_runs": runs,
            "c0_equivalence": _equivalence("C0"),
            "c1_equivalence": _equivalence("C1"),
            "comparisons": comparisons,
            "interaction_conclusions": _interaction_conclusions(
                acceptability, redundancy
            ),
            "redundancy": redundancy,
            "acceptability": acceptability,
            "selected_candidate": selected,
            "selection_rationale": rationale,
            "economic_metrics_role": "DESCRIPTIVE_ONLY",
            "no_grid_no_rescue": True,
            "formal_strategy_run_count": 15,
            "formal_benchmark_run_count": 0,
            "development_state": "OBSERVED_FOR_ASSEMBLY_DEVELOPMENT",
            "logical_observations": 1,
            "validation_performance_access": 0,
            "validation_strategy_runs": 0,
            "validation_metrics": 0,
            "future_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "future_2027_access": 0,
            "provider_calls": 0,
            "snapshot_delta": 0,
            "bar_mutation_delta": 0,
            "corporate_action_mutation_delta": 0,
            "approval_delta": 0,
            "paper_live_delta": 0,
            "production_side_effect_delta": 0,
        }
    )


def _acceptable(
    configuration: Literal["C2", "C3", "C4"], accepted: bool
) -> AssemblyConfigurationAcceptability:
    return AssemblyConfigurationAcceptability(
        configuration=configuration,
        instrument_integrity_pass=(True, True, True),
        frozen_semantics_preserved=accepted,
        forbidden_dependency_count=0,
        target_state_synchronized=True,
        deterministic_replay_required=True,
        state=(
            "ASSEMBLY_INTERACTION_ACCEPTABLE"
            if accepted
            else "ASSEMBLY_INTERACTION_NOT_ACCEPTABLE"
        ),
    )


def _redundancy_state(*, warning: bool) -> AssemblyRedundancyAssessment:
    instruments = cast(
        tuple[
            InstrumentRedundancyMetrics,
            InstrumentRedundancyMetrics,
            InstrumentRedundancyMetrics,
        ],
        tuple(
            InstrumentRedundancyMetrics(
                instrument=symbol,
                latch_dependence_ratio=Decimal("0"),
                excessive_latch_dependence_warning=False,
                duplicate_suppression_warning=False,
                holding_extension_ratio=Decimal("1"),
                pathological_holding_extension_warning=False,
            )
            for symbol, _ in INSTRUMENTS
        ),
    )
    return AssemblyRedundancyAssessment(
        instrument_metrics=instruments,
        h1_h4_exact_identity_count=3 if warning else 0,
        near_duplicate_h1_h4_warning=warning,
        c4_redundancy_warning=warning,
    )


def test_runtime_registry_and_exact_configuration_surface() -> None:
    registry = register_research_strategies(StrategyRuntimeRegistry())
    assert registry.contains(ASSEMBLY_RUNTIME_CODE, ASSEMBLY_RUNTIME_VERSION)
    assert set(StrategyAssemblyParameters.model_fields) == {
        "sma_period",
        "configuration_code",
    }
    assert tuple(CONFIGURATION_HASHES) == CONFIGURATIONS
    with pytest.raises(ValidationError):
        StrategyAssemblyParameters.model_validate(
            {"sma_period": 5, "configuration_code": "C4", "h3": True}
        )
    with pytest.raises(ValidationError):
        StrategyAssemblyParameters.model_validate(
            {"sma_period": 6, "configuration_code": "C4"}
        )


def test_configuration_flags_are_exact_and_exclude_h3_h5() -> None:
    expected = {
        "C0": AssemblyFeatureFlags(False, False, False),
        "C1": AssemblyFeatureFlags(False, False, True),
        "C2": AssemblyFeatureFlags(True, False, True),
        "C3": AssemblyFeatureFlags(False, True, True),
        "C4": AssemblyFeatureFlags(True, True, True),
    }
    assert {code: configuration_flags(code) for code in CONFIGURATIONS} == expected
    assert all(
        not hasattr(flags, "h3") and not hasattr(flags, "h5")
        for flags in expected.values()
    )


def test_c0_c1_equivalence_and_all_integrity_counters_on_synthetic_path() -> None:
    closes = tuple(
        Decimal(value)
        for value in ("100", "100.30", "100.30", "99.70", "99.70", "100.30")
    )
    states = {code: AssemblyState() for code in CONFIGURATIONS}
    actual: dict[ConfigurationCode, list[Regime]] = {
        code: [] for code in CONFIGURATIONS
    }
    deltas: dict[ConfigurationCode, list[int]] = {
        code: [0] * 6 for code in CONFIGURATIONS
    }
    h4_state: Regime = "OFF"
    expected_h4: list[Regime] = []
    for close in closes:
        h4_state = (
            baseline_raw_regime(close, SMA)
            if not expected_h4
            else hysteresis_regime(h4_state, close, SMA)
        )
        expected_h4.append(h4_state)
        for code in CONFIGURATIONS:
            previous = states[code]
            step = evaluate_visible_bar(
                previous,
                close=close,
                visible_sma5=SMA,
                flags=configuration_flags(code),
            )
            states[code] = step.state
            assert step.state.final_strategy_state is not None
            actual[code].append(step.state.final_strategy_state)
            for index, value in enumerate(_integrity_delta(previous, step)):
                deltas[code][index] += value
    expected_raw = tuple(baseline_raw_regime(close, SMA) for close in closes)
    assert tuple(actual["C0"]) == expected_raw
    assert tuple(actual["C1"]) == tuple(expected_h4)
    assert all(values == [0] * 6 for values in deltas.values())


def test_warmup_equality_latch_cancellation_and_reset_are_safe() -> None:
    warmup = evaluate_visible_bar(
        AssemblyState(), close=SMA, visible_sma5=None, flags=configuration_flags("C4")
    )
    assert warmup.transition == "WARMUP"
    assert warmup.target_percent is None

    initial_off = evaluate_visible_bar(
        AssemblyState(), close=SMA, visible_sma5=SMA, flags=configuration_flags("C2")
    )
    pending = evaluate_visible_bar(
        initial_off.state,
        close=Decimal("100.30"),
        visible_sma5=SMA,
        flags=configuration_flags("C2"),
    )
    assert pending.state.persistence_pending_state == "ON"
    assert _integrity_delta(initial_off.state, pending) == (0, 0, 0, 0, 0, 0)

    initial_on = evaluate_visible_bar(
        AssemblyState(),
        close=Decimal("101"),
        visible_sma5=SMA,
        flags=configuration_flags("C3"),
    )
    latched = evaluate_visible_bar(
        initial_on.state,
        close=Decimal("99"),
        visible_sma5=SMA,
        flags=configuration_flags("C3"),
    )
    cancelled = evaluate_visible_bar(
        latched.state,
        close=Decimal("101"),
        visible_sma5=SMA,
        flags=configuration_flags("C3"),
    )
    assert latched.transition == "EXIT_LATCHED"
    assert cancelled.transition == "EXIT_LATCH_CANCELLED"
    assert cancelled.state.latched_exit_request is False
    assert _integrity_delta(latched.state, cancelled) == (0, 0, 0, 0, 0, 0)


@pytest.mark.parametrize(
    ("states", "warning", "expected"),
    (
        ((True, True, True), False, "C4"),
        ((True, True, True), True, "ASSEMBLY_REDESIGN_REQUIRED"),
        ((True, True, False), False, "ASSEMBLY_REDESIGN_REQUIRED"),
        ((True, False, False), False, "C2"),
        ((False, True, False), False, "C3"),
        ((False, False, False), False, "NONE"),
    ),
)
def test_frozen_selection_cases(
    states: tuple[bool, bool, bool], warning: bool, expected: str
) -> None:
    acceptability = cast(
        tuple[
            AssemblyConfigurationAcceptability,
            AssemblyConfigurationAcceptability,
            AssemblyConfigurationAcceptability,
        ],
        tuple(
            _acceptable(cast(Literal["C2", "C3", "C4"], code), state)
            for code, state in zip(ACCEPTABILITY_CONFIGURATIONS, states, strict=True)
        ),
    )
    selected, _ = _selection(
        acceptability,
        _redundancy_state(warning=warning),
        equivalence_passed=True,
    )
    assert selected == expected


def test_hard_invalidity_precedes_warning_and_economics_are_absent() -> None:
    invalid = AssemblyConfigurationAcceptability(
        configuration="C2",
        instrument_integrity_pass=(False, True, True),
        frozen_semantics_preserved=True,
        forbidden_dependency_count=0,
        target_state_synchronized=True,
        deterministic_replay_required=True,
        state="ASSEMBLY_CANDIDATE_INVALID",
    )
    acceptability = (
        invalid,
        _acceptable("C3", True),
        _acceptable("C4", True),
    )
    selected, _ = _selection(
        acceptability,
        _redundancy_state(warning=True),
        equivalence_passed=True,
    )
    assert selected == "ASSEMBLY_IMPLEMENTATION_ANOMALY"
    forbidden = {
        "total_return",
        "cagr",
        "sharpe",
        "max_drawdown",
        "ending_equity",
        "dividend_income",
    }
    assert not forbidden.intersection(inspect.signature(_selection).parameters)


def test_diagnostics_helpers_and_frozen_comparison_matrix() -> None:
    assert _transition_locations(("OFF", "ON", "ON", "OFF")) == (1, 3)
    assert _average_holding_duration(("OFF", "ON", "ON", "OFF")) == Decimal("2")
    assert COMPARISONS == (
        ("C1", "C0"),
        ("C2", "C1"),
        ("C3", "C1"),
        ("C4", "C1"),
        ("C4", "C2"),
        ("C4", "C3"),
    )
    assert len(COMPARISONS) * len(INSTRUMENTS) == 18


def test_evaluation_is_deterministic_and_excludes_random_strategy_version_id() -> None:
    first = _evaluation()
    second = _evaluation()
    assert first.strategy_version_id != second.strategy_version_id
    assert first.evaluation_hash == second.evaluation_hash
    assert first.evaluation_id == second.evaluation_id
    assert first.selected_candidate == "C4"
    assert first.formal_strategy_run_count == 15
    assert first.formal_benchmark_run_count == 0
    assert len(first.formal_strategy_runs) == 15
    assert len(first.comparisons) == 18
    assert (
        first.provider_calls,
        first.validation_strategy_runs,
        first.validation_metrics,
        first.future_2027_access,
        first.approval_delta,
        first.paper_live_delta,
        first.production_side_effect_delta,
    ) == (0,) * 7


def test_evaluation_rejects_selection_or_matrix_tamper() -> None:
    evaluation = _evaluation()
    values = dict(evaluation.__dict__)
    values.pop("evaluation_id")
    values.pop("evaluation_hash")
    values["selected_candidate"] = "NONE"
    with pytest.raises(ValidationError, match="selection"):
        finalize_evaluation(values)

    values = dict(evaluation.__dict__)
    values.pop("evaluation_id")
    values.pop("evaluation_hash")
    values["comparisons"] = values["comparisons"][:-1]
    with pytest.raises(ValidationError, match="comparisons"):
        finalize_evaluation(values)


def test_artifact_reload_tamper_and_replay_equality(tmp_path: Path) -> None:
    evaluation = _evaluation()
    replay = finalize_replay(
        {
            "evaluation_hash": evaluation.evaluation_hash,
            "formal_strategy_runs": evaluation.formal_strategy_runs,
            "replay_strategy_runs": evaluation.formal_strategy_runs,
            "replayed_evaluation_hash": evaluation.evaluation_hash,
            "result_hashes_equal": True,
            "metrics_hashes_equal": True,
            "diagnostics_equal": True,
            "integrity_equal": True,
            "redundancy_equal": True,
            "conclusions_equal": True,
            "acceptability_equal": True,
            "selection_equal": True,
            "logical_observation_delta": 0,
        }
    )
    store = StrategyAssemblyDevelopmentEvaluationStore(tmp_path)
    store.write_evaluation(evaluation)
    store.write_replay(evaluation, replay)
    assert store.load_evaluation() == evaluation
    assert store.load_replay(evaluation) == replay
    assert len(replay.replay_strategy_runs) == 15

    payload = json.loads(store.evaluation_path.read_text())
    payload["future_2027_access"] = 1
    store.evaluation_path.write_text(json.dumps(payload))
    with pytest.raises(ResearchProtocolError, match="integrity"):
        store.load_evaluation()


def test_replay_mismatch_fails_closed() -> None:
    evaluation = _evaluation()
    changed = list(evaluation.formal_strategy_runs)
    changed[0] = changed[0].model_copy(
        update={"result_hash": _hash("different-result")}
    )
    with pytest.raises(ValidationError, match="replay differs"):
        finalize_replay(
            {
                "evaluation_hash": evaluation.evaluation_hash,
                "formal_strategy_runs": evaluation.formal_strategy_runs,
                "replay_strategy_runs": tuple(changed),
                "replayed_evaluation_hash": evaluation.evaluation_hash,
                "result_hashes_equal": False,
                "metrics_hashes_equal": True,
                "diagnostics_equal": True,
                "integrity_equal": True,
                "redundancy_equal": True,
                "conclusions_equal": True,
                "acceptability_equal": True,
                "selection_equal": True,
                "logical_observation_delta": 0,
            }
        )


def test_protected_execution_counts_are_exact() -> None:
    evaluation = _evaluation()
    assert len(evaluation.formal_strategy_runs) == 15
    assert evaluation.formal_benchmark_run_count == 0
    assert evaluation.logical_observations == 1
    assert evaluation.validation_performance_access == 0
    assert evaluation.future_2027_state == "NOT_FETCHED / NOT_OBSERVED"
    assert evaluation.snapshot_delta == 0
    assert evaluation.bar_mutation_delta == 0
    assert evaluation.corporate_action_mutation_delta == 0
    assert ZERO_HASH not in {
        evaluation.evaluation_hash,
        evaluation.code_provenance_hash,
    }
