"""Synthetic-only M1-34 Turnover Control semantic resolution tests."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Literal

import pytest
from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.turnover_control_semantic_artifacts import (
    TurnoverControlSemanticArtifactStore,
)
from quantos.research.turnover_control_semantic_models import (
    BASELINE_EQUIVALENCE,
    CANDIDATE_DESIGN_CONSTRAINTS,
    CHANGED_DIMENSION,
    CONTROLLED_OBJECT,
    DEADBAND_SEMANTICS,
    EQUALITY_SEMANTICS,
    HYPOTHESIS_4_HASH,
    LAYER_BOUNDARY,
    LEDGER_HASH,
    LOWER_THRESHOLD_FORMULA,
    M1_32_EVALUATION_HASH,
    M1_32_PROVENANCE_AMENDMENT_HASH,
    M1_33_EXPOSURE_CLOSURE_HASH,
    M1_33_READINESS_HASH,
    MECHANISM_TYPE,
    OFF_STATE_RULE,
    ON_STATE_RULE,
    ORIGINAL_FALSIFIABLE_PREDICTION,
    ORIGINAL_HYPOTHESIS_STATEMENT,
    RESOLVED_SEMANTIC_FIELDS,
    SEMANTIC_SUPPLEMENT_PROVENANCE,
    UPPER_THRESHOLD_FORMULA,
    M134ResearchGuard,
    M134SideEffects,
    TurnoverControlReadinessAmendment,
    TurnoverControlSemanticSpecification,
    TurnoverHysteresisBandValue,
    finalize_amendment,
)
from scripts.amend_turnover_control_readiness import (
    _amendment,
    _specification,
)

Regime = Literal["ON", "OFF"]


def _hypothesis() -> Any:
    return SimpleNamespace(
        mechanism=SimpleNamespace(value="Turnover Control"),
        hypothesis_hash=HYPOTHESIS_4_HASH,
        status=SimpleNamespace(value="PROPOSED"),
        statement=ORIGINAL_HYPOTHESIS_STATEMENT,
        falsifiable_prediction=ORIGINAL_FALSIFIABLE_PREDICTION,
    )


def _artifacts() -> tuple[
    TurnoverControlSemanticSpecification,
    TurnoverControlReadinessAmendment,
]:
    specification = _specification(_hypothesis(), "synthetic-code")
    amendment = _amendment(specification, "synthetic-code")
    return specification, amendment


def _semantic_transition(
    previous: Regime,
    close: Decimal,
    sma: Decimal,
    band_bps: int,
) -> Regime:
    ratio = Decimal(band_bps) / Decimal(10000)
    upper = sma * (Decimal(1) + ratio)
    lower = sma * (Decimal(1) - ratio)
    if previous == "OFF":
        return "ON" if close > upper else "OFF"
    return "OFF" if close <= lower else "ON"


def _baseline_regime(close: Decimal, sma: Decimal) -> Regime:
    return "ON" if close > sma else "OFF"


def test_exact_hypothesis_4_and_authority_identities() -> None:
    specification, amendment = _artifacts()
    assert specification.hypothesis_name == "Turnover Control"
    assert specification.hypothesis_hash == HYPOTHESIS_4_HASH
    assert specification.ledger_hash == LEDGER_HASH
    assert specification.ledger_status == "PROPOSED"
    assert specification.original_priority == 4
    assert specification.previous_readiness_hash == M1_33_READINESS_HASH
    assert specification.exposure_control_closure_hash == (M1_33_EXPOSURE_CLOSURE_HASH)
    assert specification.exposure_control_evaluation_hash == M1_32_EVALUATION_HASH
    assert specification.exposure_control_provenance_hash == (
        M1_32_PROVENANCE_AMENDMENT_HASH
    )
    assert amendment.hypothesis_hash == HYPOTHESIS_4_HASH


def test_original_ledger_text_is_preserved_verbatim() -> None:
    specification, _ = _artifacts()
    assert specification.original_ledger_statement == ORIGINAL_HYPOTHESIS_STATEMENT
    assert (
        specification.original_falsifiable_prediction == ORIGINAL_FALSIFIABLE_PREDICTION
    )


def test_semantic_supplement_provenance_is_explicit() -> None:
    specification, _ = _artifacts()
    assert specification.semantic_supplement_provenance == (
        SEMANTIC_SUPPLEMENT_PROVENANCE
    )


def test_mechanism_changed_dimension_and_controlled_object_are_exact() -> None:
    specification, _ = _artifacts()
    assert specification.mechanism_type == MECHANISM_TYPE
    assert specification.changed_dimension == CHANGED_DIMENSION
    assert specification.controlled_object == CONTROLLED_OBJECT
    assert specification.layer_boundary == LAYER_BOUNDARY


def test_baseline_is_zero_integer_basis_points() -> None:
    specification, _ = _artifacts()
    baseline = TurnoverHysteresisBandValue(role="BASELINE", basis_points=0)
    assert specification.variable_type == "NON_NEGATIVE_INTEGER_BASIS_POINTS"
    assert specification.baseline_value_bps == 0
    assert baseline.basis_points == 0


def test_invalid_band_roles_are_rejected() -> None:
    with pytest.raises(ValidationError, match="baseline must equal zero"):
        TurnoverHysteresisBandValue(role="BASELINE", basis_points=1)
    with pytest.raises(ValidationError, match="must exceed zero"):
        TurnoverHysteresisBandValue(role="FUTURE_NONBASELINE", basis_points=0)
    with pytest.raises(ValidationError):
        TurnoverHysteresisBandValue(role="FUTURE_NONBASELINE", basis_points=-1)


def test_threshold_formulas_are_exact_and_decimal_based() -> None:
    specification, _ = _artifacts()
    assert specification.band_ratio_formula == ("turnover_hysteresis_band_bps / 10000")
    assert specification.upper_threshold_formula == UPPER_THRESHOLD_FORMULA
    assert specification.lower_threshold_formula == LOWER_THRESHOLD_FORMULA
    sma = Decimal("100")
    ratio = Decimal(25) / Decimal(10000)
    assert sma * (1 + ratio) == Decimal("100.2500")
    assert sma * (1 - ratio) == Decimal("99.7500")


def test_off_and_on_rules_are_exact() -> None:
    specification, _ = _artifacts()
    assert specification.off_state_rule == OFF_STATE_RULE
    assert specification.on_state_rule == ON_STATE_RULE
    assert _semantic_transition("OFF", Decimal("101"), Decimal("100"), 50) == "ON"
    assert _semantic_transition("ON", Decimal("99.5"), Decimal("100"), 50) == "OFF"


def test_equality_boundary_semantics_are_exact() -> None:
    specification, _ = _artifacts()
    assert specification.equality_semantics == EQUALITY_SEMANTICS
    assert _semantic_transition("OFF", Decimal("100.5"), Decimal("100"), 50) == ("OFF")
    assert _semantic_transition("ON", Decimal("99.5"), Decimal("100"), 50) == ("OFF")


def test_deadband_preserves_previous_regime() -> None:
    specification, _ = _artifacts()
    assert specification.deadband_semantics == DEADBAND_SEMANTICS
    close = Decimal("100")
    sma = Decimal("100")
    assert _semantic_transition("OFF", close, sma, 50) == "OFF"
    assert _semantic_transition("ON", close, sma, 50) == "ON"


def test_initial_state_and_warmup_semantics_are_explicit() -> None:
    specification, _ = _artifacts()
    assert specification.initial_regime_state == "OFF"
    assert specification.first_evaluation_bar_rule == "APPLY_OFF_STATE_RULE"
    assert specification.warmup_semantics == (
        "COMPUTE_SMA_HISTORY_ONLY",
        "NO_FORMAL_REGIME_TRANSITION",
        "NO_POSITION",
        "NO_INTENT",
        "NO_TRADE",
        "NO_STRATEGY_STATE_ADVANCE",
        "NO_FORMAL_METRICS",
    )


def test_zero_band_reproduces_complete_baseline_regime_sequence() -> None:
    specification, _ = _artifacts()
    assert specification.baseline_equivalence == BASELINE_EQUIVALENCE
    bars = (
        (Decimal("100"), Decimal("100")),
        (Decimal("101"), Decimal("100")),
        (Decimal("100"), Decimal("100")),
        (Decimal("99"), Decimal("100")),
        (Decimal("100.01"), Decimal("100")),
        (Decimal("100"), Decimal("100")),
    )
    previous: Regime = "OFF"
    actual: list[Regime] = []
    expected: list[Regime] = []
    for close, sma in bars:
        previous = _semantic_transition(previous, close, sma, 0)
        actual.append(previous)
        expected.append(_baseline_regime(close, sma))
    assert actual == expected


def test_target_mapping_entry_and_exit_semantics_are_exact() -> None:
    specification, _ = _artifacts()
    assert specification.on_target_percent == 1
    assert specification.off_target_percent == 0
    assert specification.entry_semantics == (
        "OFF_TO_ON_ONLY_ABOVE_UPPER_SMA_HYSTERESIS_THRESHOLD"
    )
    assert specification.exit_semantics == (
        "ON_TO_OFF_AT_OR_BELOW_LOWER_SMA_HYSTERESIS_THRESHOLD"
    )


def test_previous_regime_is_the_only_allowed_strategy_state() -> None:
    specification, _ = _artifacts()
    assert specification.previous_regime_state_dependence == (
        "PREVIOUS_REGIME_STATE_DEPENDENCE"
    )
    assert specification.allowed_regime_states == ("ON", "OFF")
    assert specification.explicit_time_dependence == "NONE"
    assert specification.cost_dependence == "NONE"
    assert specification.portfolio_state_dependence == "NONE"


def test_prior_mechanisms_and_adjacent_controls_are_disabled() -> None:
    specification, _ = _artifacts()
    assert specification.signal_persistence == "DISABLED"
    assert specification.holding_constraint == "DISABLED"
    assert specification.exposure_control == "DISABLED"
    assert specification.cooldown == "DISABLED"
    assert specification.rebalance_frequency_control == "DISABLED"
    assert specification.order_size_threshold == "DISABLED"
    assert specification.cost_aware_execution_gate == "DISABLED"
    assert specification.execution_engine_unchanged is True


def test_no_candidate_values_or_performance_thresholds_are_frozen() -> None:
    specification, amendment = _artifacts()
    assert specification.candidate_values_frozen is False
    assert specification.candidate_values == ()
    assert specification.candidate_design_constraints == (CANDIDATE_DESIGN_CONSTRAINTS)
    assert specification.performance_thresholds_created is False
    assert amendment.candidate_values_selected is False
    assert amendment.candidate_values_frozen is False
    assert amendment.candidate_values == ()


def test_previous_not_ready_remains_immutable_history() -> None:
    _, amendment = _artifacts()
    assert amendment.previous_readiness_hash == M1_33_READINESS_HASH
    assert amendment.previous_readiness_state == "NOT_READY"
    assert amendment.historical_readiness_preserved is True


def test_all_nine_semantic_fields_are_resolved_exactly() -> None:
    _, amendment = _artifacts()
    actual = tuple(
        (item.field_name, item.resolved_value)
        for item in amendment.resolved_semantic_fields
    )
    assert actual == RESOLVED_SEMANTIC_FIELDS
    assert amendment.unresolved_semantic_fields == ()


def test_complete_amendment_computes_ready_without_hardcoding() -> None:
    _, amendment = _artifacts()
    assert amendment.new_readiness_state == ("READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE")


def test_unsatisfied_condition_computes_not_ready() -> None:
    specification, amendment = _artifacts()
    conditions = list(amendment.readiness_conditions)
    conditions[0] = conditions[0].model_copy(update={"satisfied": False})
    values = dict(amendment.__dict__)
    for field in ("amendment_id", "amendment_hash", "new_readiness_state"):
        values.pop(field)
    values["semantic_specification_hash"] = specification.specification_hash
    values["readiness_conditions"] = tuple(conditions)
    changed = finalize_amendment(values)
    assert changed.new_readiness_state == "NOT_READY"


def test_dataset_contamination_is_exact_and_h4_is_unexecuted() -> None:
    specification, _ = _artifacts()
    assert specification.development_dataset.state == (
        "MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET"
    )
    assert specification.validation_dataset.state == (
        "MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET"
    )
    states = {item.interval: item.state for item in specification.contamination_map}
    assert states == {
        "2010-2017": "OBSERVED_BY_HYPOTHESES_1_2_3",
        "2018-2021": "OBSERVED_BY_HYPOTHESES_1_2",
        "2025": "EVALUATED / STRICT_HOLDOUT_CONSUMED",
        "2026": "CONTAMINATED / PARTIALLY_EVALUATED",
        "2027": "NOT_FETCHED / NOT_OBSERVED",
    }
    assert all(
        not item.hypothesis_4_executed for item in specification.contamination_map
    )


def test_2027_is_untouched_and_provider_calls_are_zero() -> None:
    specification, amendment = _artifacts()
    assert specification.year_2027_state == "NOT_FETCHED / NOT_OBSERVED"
    assert specification.year_2027_metadata_count == 0
    assert amendment.year_2027_metadata_count == 0
    assert specification.provider_calls == 0


def test_side_effect_deltas_are_all_zero() -> None:
    _, amendment = _artifacts()
    assert amendment.real_research_executed is False
    assert amendment.side_effects == M134SideEffects()


@pytest.mark.parametrize(
    "action",
    (
        "STRATEGY_RUN",
        "BENCHMARK_RUN",
        "BACKTEST_RUN",
        "METRICS_RUN",
        "PROVIDER_ACCESS",
        "CANDIDATE_SELECTION",
        "RUNTIME_CREATION",
        "STRATEGY_VERSION_CREATION",
        "APPROVAL",
    ),
)
def test_research_guard_rejects_prohibited_actions(action: str) -> None:
    with pytest.raises(ResearchProtocolError, match="M1-34 prohibits"):
        M134ResearchGuard.reject(action)


def test_research_guard_rejects_future_2027() -> None:
    with pytest.raises(ResearchProtocolError, match="M1-34 prohibits"):
        M134ResearchGuard.reject("MARKET_DATA", year=2027)


def test_specification_and_amendment_are_deterministic() -> None:
    first = _artifacts()
    second = _artifacts()
    assert first == second
    assert first[0].specification_hash == second[0].specification_hash
    assert first[1].amendment_hash == second[1].amendment_hash


def test_artifacts_reload_and_cross_reference(tmp_path: Path) -> None:
    specification, amendment = _artifacts()
    store = TurnoverControlSemanticArtifactStore(tmp_path)
    store.write_specification(specification)
    store.write_amendment(amendment)
    assert store.load_specification() == specification
    assert store.load_amendment() == amendment


def test_artifact_tampering_is_detected(tmp_path: Path) -> None:
    specification, amendment = _artifacts()
    store = TurnoverControlSemanticArtifactStore(tmp_path)
    store.write_specification(specification)
    store.write_amendment(amendment)
    store.specification_path.write_text(
        store.specification_path.read_text().replace(
            '"baseline_value_bps": 0',
            '"baseline_value_bps": 1',
        )
    )
    with pytest.raises(ResearchProtocolError, match="integrity"):
        store.load_specification()


def test_artifact_identity_conflict_is_rejected(tmp_path: Path) -> None:
    first = _specification(_hypothesis(), "first-code")
    second = _specification(_hypothesis(), "second-code")
    store = TurnoverControlSemanticArtifactStore(tmp_path)
    store.write_specification(first)
    with pytest.raises(ResearchProtocolError, match="identity conflict"):
        store.write_specification(second)


def test_historical_artifact_outside_m1_34_is_not_overwritten(
    tmp_path: Path,
) -> None:
    historical = tmp_path / "m1-33" / "turnover_control_readiness.json"
    historical.parent.mkdir()
    historical.write_text("historical-not-ready")
    specification, amendment = _artifacts()
    store = TurnoverControlSemanticArtifactStore(tmp_path / "m1-34")
    store.write_specification(specification)
    store.write_amendment(amendment)
    assert historical.read_text() == "historical-not-ready"
