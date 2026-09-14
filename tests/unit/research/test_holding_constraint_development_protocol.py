"""Synthetic-only M1-24 protocol identity and boundary tests."""

import json
from pathlib import Path
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.holding_constraint_development_artifacts import (
    HoldingConstraintDevelopmentProtocolStore,
)
from quantos.research.holding_constraint_development_protocol import (
    DEVELOPMENT_SNAPSHOT_HASH,
    ECONOMIC_METRICS,
    HOLDING_CANDIDATES,
    HOLDING_CONSTRAINT_DEVELOPMENT_PROTOCOL_VERSION,
    HOLDING_CONSTRAINT_HYPOTHESIS_HASH,
    HOLDING_CONSTRAINT_READINESS_HASH,
    HYPOTHESIS_1_CLOSURE_HASH,
    M1_16_LEDGER_HASH,
    PRIMARY_MECHANISM_METRICS,
    VALIDATION_SNAPSHOT_HASH,
    HoldingCandidateLock,
    HoldingConstraintDevelopmentProtocol,
    holding_parameter_hash,
)
from quantos.strategy.research import (
    HOLDING_CONSTRAINT_CODE,
    HOLDING_CONSTRAINT_VERSION,
    holding_constraint_specification,
    register_research_strategies,
)
from quantos.strategy.runtime import StrategyParameterBinder, StrategyRuntimeRegistry

VERSION_ID = UUID("00000000-0000-0000-0000-000000002400")
STRATEGY_ID = UUID("00000000-0000-0000-0000-000000002401")


def protocol() -> HoldingConstraintDevelopmentProtocol:
    return HoldingConstraintDevelopmentProtocol.create(
        strategy_version_id=VERSION_ID,
        strategy_spec_hash="a" * 64,
        strategy_code_hash="b" * 64,
        strategy_git_commit="c" * 40,
        code_provenance="synthetic",
    )


def test_authority_and_candidate_freeze_are_exact() -> None:
    item = protocol()
    assert item.protocol_version == HOLDING_CONSTRAINT_DEVELOPMENT_PROTOCOL_VERSION
    assert item.hypothesis_1_closure_hash == HYPOTHESIS_1_CLOSURE_HASH
    assert item.readiness_hash == HOLDING_CONSTRAINT_READINESS_HASH
    assert item.hypothesis_hash == HOLDING_CONSTRAINT_HYPOTHESIS_HASH
    assert item.ledger_hash == M1_16_LEDGER_HASH
    assert tuple(candidate.minimum_holding_bars for candidate in item.candidates) == (
        HOLDING_CANDIDATES
    )
    assert item.strategy_version_status == "TESTING"
    assert item.approval_count == 0


def test_parameter_hashes_match_runtime_binder_identity() -> None:
    specification = holding_constraint_specification(strategy_id=STRATEGY_ID)
    registry = register_research_strategies(StrategyRuntimeRegistry())
    definition = registry.get(HOLDING_CONSTRAINT_CODE, HOLDING_CONSTRAINT_VERSION)
    binder = StrategyParameterBinder()
    for candidate in HOLDING_CANDIDATES:
        bound = binder.bind(
            specification,
            definition,
            overrides={"minimum_holding_bars": candidate},
        )
        assert bound.parameter_hash == holding_parameter_hash(candidate)


@pytest.mark.parametrize("candidate", (-1, 1, 4, 5, 20, 2.0, "2"))
def test_candidate_lock_rejects_values_outside_zero_two_three(
    candidate: object,
) -> None:
    with pytest.raises((ValidationError, ValueError)):
        HoldingCandidateLock.model_validate(
            {
                "minimum_holding_bars": candidate,
                "parameter_hash": "0" * 64,
            }
        )
    with pytest.raises(ValueError):
        holding_parameter_hash(candidate)  # type: ignore[arg-type]


def test_protocol_is_deterministic_and_excludes_ephemeral_fields() -> None:
    first = protocol()
    second = protocol()
    assert first == second
    document = first.model_dump(mode="json")
    encoded = json.dumps(document)
    assert "created_at" not in document
    assert "operator" not in document
    assert "run_id" not in encoded
    assert first.executable is False


def test_protocol_tampering_fails_closed() -> None:
    item = protocol()
    with pytest.raises(ValidationError):
        HoldingConstraintDevelopmentProtocol.model_validate(
            {**item.model_dump(), "protocol_hash": "0" * 64}
        )
    with pytest.raises(ValidationError):
        HoldingConstraintDevelopmentProtocol.model_validate(
            {
                **item.model_dump(),
                "development_dataset_status": "GLOBALLY_UNSEEN",
            }
        )


def test_artifact_round_trip_and_conflict_detection(tmp_path: Path) -> None:
    store = HoldingConstraintDevelopmentProtocolStore(tmp_path)
    expected = protocol()
    store.write(expected)
    assert store.load() == expected
    store.path.write_text(store.path.read_text().replace("SPY", "DIA"))
    with pytest.raises(ResearchProtocolError, match="integrity validation"):
        store.load()


def test_counter_exit_and_no_persistence_semantics_are_frozen() -> None:
    item = protocol()
    counter = item.counter_semantics
    assert counter.starts_on == (
        "FIRST_FORMAL_EVALUATION_BAR_AFTER_ENTRY_EXECUTION_COMPLETES"
    )
    assert counter.entry_execution_bar_counts is False
    assert counter.warmup_bars_count is False
    assert counter.calendar_days_count is False
    assert item.suppressed_exits_queued is False
    assert item.counter_resets_after_filled_exit is True
    assert item.signal_persistence_enabled is False
    assert item.only_independent_variable == "minimum_holding_bars"


def test_dataset_contamination_and_2027_are_truthful() -> None:
    item = protocol()
    assert item.development_snapshot_hash == DEVELOPMENT_SNAPSHOT_HASH
    assert item.development_dataset_status == "REUSED_OBSERVED_RESEARCH_DATASET"
    assert item.validation_snapshot_hash == VALIDATION_SNAPSHOT_HASH
    assert item.validation_status == "NOT_EXECUTED_FOR_HOLDING_CONSTRAINT"
    assert item.year_2027_state == "NOT_FETCHED / NOT_OBSERVED"
    assert item.year_2027_metadata_count == 0
    assert any(
        "not globally unseen" in value.lower()
        for value in item.contamination_disclosure
    )


def test_metrics_and_selection_rules_do_not_allow_economic_override() -> None:
    item = protocol()
    assert item.primary_mechanism_metrics == PRIMARY_MECHANISM_METRICS
    assert item.economic_metrics == ECONOMIC_METRICS
    assert item.minimum_supporting_instruments == 2
    assert item.economic_override_allowed is False
    assert "suppressed_exit_count" in item.primary_mechanism_metrics
    assert "raw_regime_transition_count" in item.primary_mechanism_metrics
    assert "eligible_position_transition_count" in item.primary_mechanism_metrics
    assert any("smaller change" in rule for rule in item.selection_rules)


def test_candidate_exclusions_and_anti_combination_are_mechanistic() -> None:
    item = protocol()
    assert "E1" in item.candidate_1_exclusion_reason
    assert "<=5-bar" in item.candidate_5_exclusion_reason
    assert item.anti_combination_rule == (
        "SIGNAL_PERSISTENCE_COMBINATION_REQUIRES_NEW_PREREGISTERED_HYPOTHESIS"
    )
