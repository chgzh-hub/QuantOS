"""Synthetic-only M1-41 Economic Carry semantic resolution tests."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any, Literal

import pytest
from pydantic import ValidationError

from quantos.research.economic_carry_semantic_artifacts import (
    EconomicCarrySemanticArtifactStore,
)
from quantos.research.economic_carry_semantic_models import (
    ACCOUNTING_DEPENDENCY,
    ACCOUNTING_SEQUENCE,
    BASELINE_EQUIVALENCE,
    CHANGED_DIMENSION,
    CONTROLLED_LAYER,
    CORPORATE_ACTION_BINDING_HASH,
    CORPORATE_ACTION_QUALIFICATION_HASH,
    ENTRY_SEMANTICS,
    EXIT_SEMANTICS,
    FORBIDDEN_CORPORATE_ACTION_INPUTS,
    HYPOTHESIS_5_HASH,
    LEDGER_HASH,
    LOOKAHEAD_PROTECTION,
    M1_39_SYNTHESIS_HASH,
    M1_40_H4_CLOSURE_HASH,
    M1_40_READINESS_HASH,
    MECHANISM_TYPE,
    ORIGINAL_FALSIFIABLE_PREDICTION,
    ORIGINAL_HYPOTHESIS_STATEMENT,
    PRIMARY_MECHANISM_CRITERION,
    RESOLVED_SEMANTIC_FIELDS,
    RUNTIME_ALLOWED_INPUTS,
    SEMANTIC_SUPPLEMENT_PROVENANCE,
    TIME_DEPENDENCE,
    EconomicCarryReadinessAmendment,
    EconomicCarrySemanticSpecification,
    ExitContinuityGraceValue,
    M141ResearchGuard,
    M141SideEffects,
    entitlement_continuity_supports_mechanism,
    finalize_amendment,
)
from quantos.research.exceptions import ResearchProtocolError
from scripts.amend_economic_carry_readiness import _amendment, _specification

StrategyState = Literal["ON", "OFF"]
RawState = Literal["RAW_ON", "RAW_OFF"]


def _hypothesis() -> Any:
    return SimpleNamespace(
        mechanism=SimpleNamespace(value="Economic Carry"),
        hypothesis_hash=HYPOTHESIS_5_HASH,
        status=SimpleNamespace(value="PROPOSED"),
        statement=ORIGINAL_HYPOTHESIS_STATEMENT,
        falsifiable_prediction=ORIGINAL_FALSIFIABLE_PREDICTION,
    )


def _qualification() -> Any:
    sources = (
        (
            "SPY",
            "ARCX",
            "28c467c3e704388fe2701b491c8f3dd9b4cbffa18a37d0091c3d8da83213ab09",
        ),
        (
            "QQQ",
            "XNAS",
            "0f71a71a7619aa35f749f91a9e74f9154c1b66d74d8c2ec27120b8b56000ae09",
        ),
        (
            "IWM",
            "ARCX",
            "2335a4135d43390a0cb9a287faec90d92d2be0fad4790a3b5e8037940f423de6",
        ),
    )
    return SimpleNamespace(
        qualification_hash=CORPORATE_ACTION_QUALIFICATION_HASH,
        corporate_actions=tuple(
            SimpleNamespace(
                instrument=SimpleNamespace(symbol=symbol, exchange=exchange),
                source="tiingo:eod:v1",
                content_hash=content_hash,
                accounting_expressible=True,
            )
            for symbol, exchange, content_hash in sources
        ),
    )


def _artifacts() -> tuple[
    EconomicCarrySemanticSpecification,
    EconomicCarryReadinessAmendment,
]:
    specification = _specification(
        _hypothesis(), _qualification(), code_provenance="synthetic-code"
    )
    amendment = _amendment(specification, code_provenance="synthetic-code")
    return specification, amendment


def _strategy_sequence(
    raw_sequence: tuple[RawState, ...], grace_bars: int
) -> tuple[StrategyState, ...]:
    if grace_bars < 0:
        raise ValueError("grace must be non-negative")
    state: StrategyState = "OFF"
    consecutive_raw_off_count = 0
    result: list[StrategyState] = []
    for raw in raw_sequence:
        if state == "OFF":
            if raw == "RAW_ON":
                state = "ON"
            consecutive_raw_off_count = 0
        elif raw == "RAW_ON":
            consecutive_raw_off_count = 0
        else:
            consecutive_raw_off_count += 1
            if consecutive_raw_off_count > grace_bars:
                state = "OFF"
                consecutive_raw_off_count = 0
        result.append(state)
    return tuple(result)


def test_exact_h5_and_authority_identities() -> None:
    specification, amendment = _artifacts()
    assert specification.hypothesis_name == "Economic Carry"
    assert specification.hypothesis_hash == HYPOTHESIS_5_HASH
    assert specification.ledger_hash == LEDGER_HASH
    assert specification.ledger_status == "PROPOSED"
    assert specification.original_priority == 5
    assert specification.previous_readiness_hash == M1_40_READINESS_HASH
    assert specification.h4_closure_hash == M1_40_H4_CLOSURE_HASH
    assert specification.h4_synthesis_hash == M1_39_SYNTHESIS_HASH
    assert amendment.hypothesis_hash == HYPOTHESIS_5_HASH


def test_original_ledger_text_is_preserved_verbatim() -> None:
    specification, _ = _artifacts()
    assert specification.original_ledger_statement == ORIGINAL_HYPOTHESIS_STATEMENT
    assert (
        specification.original_falsifiable_prediction
        == ORIGINAL_FALSIFIABLE_PREDICTION
    )


def test_semantic_supplement_provenance_is_explicit() -> None:
    specification, _ = _artifacts()
    assert specification.semantic_supplement_provenance == (
        SEMANTIC_SUPPLEMENT_PROVENANCE
    )


def test_mechanism_dimension_and_layer_are_exact() -> None:
    specification, _ = _artifacts()
    assert specification.mechanism_type == MECHANISM_TYPE
    assert specification.changed_dimension == CHANGED_DIMENSION
    assert specification.controlled_layer == CONTROLLED_LAYER
    assert specification.explicit_time_dependence == TIME_DEPENDENCE


def test_grace_value_contract_is_non_negative_and_baseline_is_zero() -> None:
    specification, _ = _artifacts()
    assert specification.baseline_value_bars == 0
    assert ExitContinuityGraceValue(role="BASELINE", bars=0).bars == 0
    assert ExitContinuityGraceValue(
        role="FUTURE_POSITIVE_CANDIDATE", bars=1
    ).bars == 1
    with pytest.raises(ValidationError, match="baseline grace must equal zero"):
        ExitContinuityGraceValue(role="BASELINE", bars=1)
    with pytest.raises(ValidationError, match="must be positive"):
        ExitContinuityGraceValue(role="FUTURE_POSITIVE_CANDIDATE", bars=0)
    with pytest.raises(ValidationError):
        ExitContinuityGraceValue(role="FUTURE_POSITIVE_CANDIDATE", bars=-1)


def test_grace_zero_reproduces_complete_baseline_sequence() -> None:
    specification, _ = _artifacts()
    raw: tuple[RawState, ...] = (
        "RAW_OFF",
        "RAW_ON",
        "RAW_ON",
        "RAW_OFF",
        "RAW_OFF",
        "RAW_ON",
        "RAW_OFF",
    )
    baseline = tuple("ON" if item == "RAW_ON" else "OFF" for item in raw)
    assert specification.baseline_equivalence == BASELINE_EQUIVALENCE
    assert _strategy_sequence(raw, 0) == baseline


def test_entry_is_immediate_and_has_no_grace() -> None:
    specification, _ = _artifacts()
    assert specification.entry_semantics == ENTRY_SEMANTICS
    assert _strategy_sequence(("RAW_OFF", "RAW_ON"), 100) == ("OFF", "ON")
    assert specification.entry_confirmation == "DISABLED"


def test_exit_occurs_only_after_count_exceeds_grace() -> None:
    specification, _ = _artifacts()
    assert specification.exit_semantics == EXIT_SEMANTICS
    assert _strategy_sequence(("RAW_ON", "RAW_OFF", "RAW_OFF"), 1) == (
        "ON",
        "ON",
        "OFF",
    )
    assert specification.exit_condition == (
        "consecutive_raw_off_count > exit_continuity_grace_bars"
    )


def test_raw_on_resets_pending_exit_count() -> None:
    specification, _ = _artifacts()
    assert _strategy_sequence(
        ("RAW_ON", "RAW_OFF", "RAW_ON", "RAW_OFF"), 1
    ) == ("ON", "ON", "ON", "ON")
    assert specification.raw_on_semantics == "RESET_COUNT_TO_ZERO_AND_KEEP_ON"


def test_h5_has_no_position_age_or_prior_hypothesis_runtime() -> None:
    specification, _ = _artifacts()
    assert specification.holding_age_dependency == "NONE"
    assert specification.signal_persistence_runtime == "DISABLED"
    assert specification.minimum_holding_period == "DISABLED"
    assert specification.hysteresis_band == "DISABLED"
    assert specification.partial_exposure_floor == "DISABLED"
    assert specification.independent_from_signal_persistence
    assert specification.independent_from_holding_constraint
    assert specification.independent_from_exposure_control
    assert specification.independent_from_turnover_control
    assert specification.combination_authorized is False


def test_target_mapping_is_unchanged() -> None:
    specification, _ = _artifacts()
    assert specification.target_mapping == "UNCHANGED_ON_1_OFF_0"
    assert specification.on_target_percent == 1
    assert specification.off_target_percent == 0


def test_runtime_inputs_are_allowlisted_and_dividend_inputs_forbidden() -> None:
    specification, _ = _artifacts()
    assert specification.runtime_allowed_inputs == RUNTIME_ALLOWED_INPUTS
    assert specification.forbidden_corporate_action_inputs == (
        FORBIDDEN_CORPORATE_ACTION_INPUTS
    )
    assert specification.lookahead_protection == LOOKAHEAD_PROTECTION
    assert "ex_date" not in specification.runtime_allowed_inputs
    assert "dividend_amount" not in specification.runtime_allowed_inputs


def test_ex_date_targeting_and_dividend_aware_decisions_are_prohibited() -> None:
    specification, _ = _artifacts()
    assert specification.ex_date_targeting == "PROHIBITED"
    assert specification.dividend_aware_entry == "PROHIBITED"
    assert specification.dividend_aware_exit == "PROHIBITED"
    assert specification.dividend_aware_candidate_selection == "PROHIBITED"


def test_corporate_action_accounting_is_strictly_post_strategy() -> None:
    specification, _ = _artifacts()
    assert specification.accounting_dependency == ACCOUNTING_DEPENDENCY
    assert specification.accounting_sequence == ACCOUNTING_SEQUENCE
    assert specification.accounting_sequence.index("frozen_position_history") < (
        specification.accounting_sequence.index(
            "corporate_action_entitlement_accounting"
        )
    )


def test_entitlement_metric_uses_strict_increase_and_equality_fails() -> None:
    specification, _ = _artifacts()
    assert specification.primary_mechanism_metric == (
        "dividend_entitlement_event_count"
    )
    assert specification.primary_mechanism_criterion == PRIMARY_MECHANISM_CRITERION
    assert entitlement_continuity_supports_mechanism(
        candidate_event_count=3, baseline_event_count=2
    )
    assert not entitlement_continuity_supports_mechanism(
        candidate_event_count=2, baseline_event_count=2
    )
    assert specification.equality_outcome == (
        "NO_INCREASE_IN_ENTITLEMENT_CONTINUITY"
    )


def test_dividend_income_and_economic_metrics_cannot_override_mechanism() -> None:
    specification, _ = _artifacts()
    assert specification.dividend_income_role == "DESCRIPTIVE_ONLY"
    assert specification.economic_metrics_can_override_mechanism is False
    assert "dividend_income" in specification.economic_metrics


def test_candidate_values_are_none() -> None:
    specification, amendment = _artifacts()
    assert specification.candidate_values_selected is False
    assert specification.candidate_values_frozen is False
    assert specification.candidate_values == ()
    assert amendment.candidate_values_selected is False
    assert amendment.candidate_values_frozen is False
    assert amendment.candidate_values == ()


def test_frozen_corporate_action_identity_is_exact() -> None:
    specification, amendment = _artifacts()
    assert specification.corporate_action_qualification_hash == (
        CORPORATE_ACTION_QUALIFICATION_HASH
    )
    assert specification.corporate_action_binding_hash == (
        CORPORATE_ACTION_BINDING_HASH
    )
    assert tuple(item.symbol for item in specification.corporate_action_sources) == (
        "SPY",
        "QQQ",
        "IWM",
    )
    assert all(
        item.accounting_expressible
        for item in specification.corporate_action_sources
    )
    assert amendment.frozen_corporate_action_identity_confirmed


def test_previous_not_ready_is_preserved() -> None:
    specification, amendment = _artifacts()
    assert specification.previous_readiness_state == "NOT_READY"
    assert amendment.previous_readiness_hash == M1_40_READINESS_HASH
    assert amendment.previous_readiness_state == "NOT_READY"
    assert amendment.historical_readiness_preserved is True


def test_all_semantic_fields_are_resolved_exactly() -> None:
    _, amendment = _artifacts()
    resolved = tuple(
        (item.field_name, item.resolved_value)
        for item in amendment.resolved_semantic_fields
    )
    assert resolved == RESOLVED_SEMANTIC_FIELDS
    assert amendment.unresolved_semantic_fields == ()


def test_readiness_is_computed_ready_not_hard_coded() -> None:
    _, amendment = _artifacts()
    assert amendment.new_readiness_state == "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"
    assert amendment.required_next_step == (
        "M1-42_ECONOMIC_CARRY_DEVELOPMENT_PROTOCOL_FREEZE"
    )


def test_missing_corporate_action_identity_computes_not_ready() -> None:
    _, amendment = _artifacts()
    values = dict(amendment.__dict__)
    for field in (
        "amendment_id",
        "amendment_hash",
        "new_readiness_state",
        "required_next_step",
    ):
        values.pop(field)
    values["frozen_corporate_action_identity_confirmed"] = False
    changed = finalize_amendment(values)
    assert changed.new_readiness_state == "NOT_READY"
    assert changed.required_next_step == "M1-41_SEMANTIC_RESOLUTION_REMAINS_BLOCKED"


def test_unsatisfied_condition_computes_not_ready() -> None:
    _, amendment = _artifacts()
    conditions = list(amendment.readiness_conditions)
    conditions[0] = conditions[0].model_copy(update={"satisfied": False})
    values = dict(amendment.__dict__)
    for field in (
        "amendment_id",
        "amendment_hash",
        "new_readiness_state",
        "required_next_step",
    ):
        values.pop(field)
    values["readiness_conditions"] = tuple(conditions)
    changed = finalize_amendment(values)
    assert changed.new_readiness_state == "NOT_READY"


def test_contamination_and_2027_protection_are_exact() -> None:
    specification, amendment = _artifacts()
    states = {item.interval: item.state for item in specification.contamination_map}
    assert states == {
        "2010-2017": "OBSERVED_BY_HYPOTHESES_1_2_3_4",
        "2018-2021": "OBSERVED_BY_HYPOTHESES_1_2_4",
        "2025": "EVALUATED / STRICT_HOLDOUT_CONSUMED",
        "2026": "CONTAMINATED / PARTIALLY_EVALUATED",
        "2027": "NOT_FETCHED / NOT_OBSERVED",
    }
    assert specification.year_2027_metadata_count == 0
    assert amendment.year_2027_metadata_count == 0


def test_zero_execution_gate() -> None:
    specification, amendment = _artifacts()
    assert specification.provider_calls == 0
    assert specification.formal_runtime_created is False
    assert amendment.real_research_executed is False
    assert amendment.side_effects == M141SideEffects()


@pytest.mark.parametrize(
    "action",
    (
        "STRATEGY_RUN",
        "BENCHMARK_RUN",
        "BACKTEST_RUN",
        "REPLAY_RUN",
        "METRICS_RUN",
        "PROVIDER_ACCESS",
        "SNAPSHOT_CREATION",
        "CANDIDATE_SELECTION",
        "PROTOCOL_FREEZE",
        "RUNTIME_CREATION",
        "STRATEGY_VERSION_CREATION",
        "APPROVAL",
    ),
)
def test_research_guard_rejects_prohibited_actions(action: str) -> None:
    with pytest.raises(ResearchProtocolError, match="M1-41 prohibits"):
        M141ResearchGuard.reject(action)


def test_research_guard_rejects_future_2027() -> None:
    with pytest.raises(ResearchProtocolError, match="M1-41 prohibits"):
        M141ResearchGuard.reject("MARKET_DATA", year=2027)


def test_specification_and_amendment_are_deterministic() -> None:
    first = _artifacts()
    second = _artifacts()
    assert first == second
    assert first[0].specification_hash == second[0].specification_hash
    assert first[1].amendment_hash == second[1].amendment_hash


def test_artifacts_reload_and_cross_reference(tmp_path: Path) -> None:
    specification, amendment = _artifacts()
    store = EconomicCarrySemanticArtifactStore(tmp_path)
    store.write_specification(specification)
    store.write_amendment(amendment)
    assert store.load_specification() == specification
    assert store.load_amendment() == amendment


def test_artifact_tampering_is_detected(tmp_path: Path) -> None:
    specification, amendment = _artifacts()
    store = EconomicCarrySemanticArtifactStore(tmp_path)
    store.write_specification(specification)
    store.write_amendment(amendment)
    store.specification_path.write_text(
        store.specification_path.read_text().replace(
            '"baseline_value_bars": 0', '"baseline_value_bars": 1'
        )
    )
    with pytest.raises(ResearchProtocolError, match="integrity"):
        store.load_specification()


def test_artifact_identity_conflict_is_rejected(tmp_path: Path) -> None:
    first = _specification(
        _hypothesis(), _qualification(), code_provenance="first-code"
    )
    second = _specification(
        _hypothesis(), _qualification(), code_provenance="second-code"
    )
    store = EconomicCarrySemanticArtifactStore(tmp_path)
    store.write_specification(first)
    with pytest.raises(ResearchProtocolError, match="identity conflict"):
        store.write_specification(second)


def test_m1_40_history_is_not_overwritten(tmp_path: Path) -> None:
    historical = tmp_path / "m1-40" / "economic_carry_readiness.json"
    historical.parent.mkdir()
    historical.write_text("historical-not-ready")
    specification, amendment = _artifacts()
    store = EconomicCarrySemanticArtifactStore(tmp_path / "m1-41")
    store.write_specification(specification)
    store.write_amendment(amendment)
    assert historical.read_text() == "historical-not-ready"
