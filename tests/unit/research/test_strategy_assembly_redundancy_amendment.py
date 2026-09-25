"""Synthetic M2-04 redundancy amendment and governance tests."""

from __future__ import annotations

import inspect
import json
from decimal import Decimal
from pathlib import Path

import pytest

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.m1_engineering_closure_models import M1ToM2Handoff
from quantos.research.m1_program_closure_models import (
    M1ResearchProgramClosure,
    M1ResearchProgramSynthesis,
)
from quantos.research.strategy_assembly_architecture_models import (
    StrategyAssemblyArchitectureDecision,
    StrategyAssemblySemanticSpecification,
)
from quantos.research.strategy_assembly_development_protocol_models import (
    AssemblyCandidateAssessment,
    StrategyAssemblyDevelopmentProtocol,
)
from quantos.research.strategy_assembly_redundancy_amendment_artifacts import (
    StrategyAssemblyRedundancyAmendmentStore,
)
from quantos.research.strategy_assembly_redundancy_amendment_models import (
    StrategyAssemblyDevelopmentBlockedAttempt,
    StrategyAssemblyDevelopmentEffectiveProtocol,
    StrategyAssemblyDevelopmentProtocolAmendment,
    aggregate_c4_redundancy_warning,
    duplicate_suppression_warning,
    excessive_latch_dependence_warning,
    holding_extension_ratio,
    latch_dependence_ratio,
    near_duplicate_h1_h4_warning,
    pathological_holding_extension_warning,
    select_candidate_with_redundancy,
)


def protocol() -> StrategyAssemblyDevelopmentProtocol:
    synthesis = M1ResearchProgramSynthesis.create()
    closure = M1ResearchProgramClosure.create(synthesis)
    handoff = M1ToM2Handoff.create(synthesis, closure)
    decision = StrategyAssemblyArchitectureDecision.create()
    specification = StrategyAssemblySemanticSpecification.create(handoff, decision)
    return StrategyAssemblyDevelopmentProtocol.create(handoff, decision, specification)


def artifacts() -> tuple[
    StrategyAssemblyDevelopmentBlockedAttempt,
    StrategyAssemblyDevelopmentProtocolAmendment,
    StrategyAssemblyDevelopmentEffectiveProtocol,
]:
    original = protocol()
    blocked = StrategyAssemblyDevelopmentBlockedAttempt.create(original)
    amendment = StrategyAssemblyDevelopmentProtocolAmendment.create(original, blocked)
    effective = StrategyAssemblyDevelopmentEffectiveProtocol.create(original, amendment)
    return blocked, amendment, effective


def assessments(
    c2: bool, c3: bool, c4: bool
) -> tuple[AssemblyCandidateAssessment, ...]:
    return (
        AssemblyCandidateAssessment(configuration="C2", interaction_acceptable=c2),
        AssemblyCandidateAssessment(configuration="C3", interaction_acceptable=c3),
        AssemblyCandidateAssessment(configuration="C4", interaction_acceptable=c4),
    )


def test_blocked_attempt_records_exact_zero_exposure() -> None:
    blocked, _, _ = artifacts()
    assert blocked.failure_stage == "PRE_EXECUTION_REDUNDANCY_RULE_GATE"
    assert (
        blocked.failure_state
        == "ASSEMBLY_SELECTION_BLOCKED_BY_UNDERSPECIFIED_REDUNDANCY_RULE"
    )
    assert (
        blocked.exposure_classification
        == "NO_RESULT_BEARING_ASSEMBLY_DEVELOPMENT_EXPOSURE"
    )
    assert (
        blocked.amendment_eligibility
        == "ELIGIBLE_FOR_PRE_OBSERVATION_PROTOCOL_AMENDMENT"
    )
    assert (
        blocked.runtime_created,
        blocked.strategy_version_created,
        blocked.development_bars_loaded,
        blocked.strategy_path_generated,
        blocked.backtest_executed,
        blocked.diagnostics_computed,
        blocked.performance_computed,
        blocked.result_object_exists,
        blocked.metrics_exist,
        blocked.development_data_accessed,
    ) == (False,) * 10
    assert (
        blocked.formal_runs,
        blocked.economic_result_exposure,
        blocked.logical_observations,
        blocked.validation_access,
        blocked.future_2027_access,
    ) == (0, 0, 0, 0, 0)


@pytest.mark.parametrize(
    ("latched", "exits", "ratio", "warning"),
    (
        (0, 0, Decimal("0"), False),
        (0, 2, Decimal("0"), False),
        (1, 2, Decimal("0.5"), False),
        (2, 3, Decimal(2) / Decimal(3), True),
    ),
)
def test_latch_warning_boundaries(
    latched: int, exits: int, ratio: Decimal, warning: bool
) -> None:
    assert latch_dependence_ratio(latched, exits) == ratio
    assert excessive_latch_dependence_warning(latched, exits) is warning


def test_latch_counts_fail_closed_when_inconsistent() -> None:
    with pytest.raises(ValueError, match="inconsistent"):
        latch_dependence_ratio(2, 1)


@pytest.mark.parametrize(("count", "warning"), ((0, False), (1, True)))
def test_duplicate_warning_boundary(count: int, warning: bool) -> None:
    assert duplicate_suppression_warning(count) is warning


@pytest.mark.parametrize(
    ("identities", "warning"),
    (
        ((True, True, True), True),
        ((True, True, False), False),
        ((False, False, False), False),
    ),
)
def test_near_duplicate_requires_exact_three_of_three(
    identities: tuple[bool, bool, bool], warning: bool
) -> None:
    assert near_duplicate_h1_h4_warning(identities) is warning


@pytest.mark.parametrize(
    ("c4", "c2", "c3", "ratio", "warning"),
    (
        ("0", "0", "0", Decimal("1"), False),
        ("10", "10", "8", Decimal("1"), False),
        ("20", "10", "8", Decimal("2"), False),
        ("21", "10", "8", Decimal("2.1"), True),
        ("1", "0", "0", Decimal("Infinity"), True),
    ),
)
def test_holding_extension_boundaries_and_zero_denominator(
    c4: str, c2: str, c3: str, ratio: Decimal, warning: bool
) -> None:
    values = tuple(Decimal(item) for item in (c4, c2, c3))
    assert holding_extension_ratio(*values) == ratio
    assert pathological_holding_extension_warning(*values) is warning


def test_warning_aggregation_is_any_not_majority() -> None:
    all_no = (False, False, False)
    one_yes = (False, True, False)
    assert not aggregate_c4_redundancy_warning(all_no, all_no, False, all_no)
    assert aggregate_c4_redundancy_warning(one_yes, all_no, False, all_no)
    assert aggregate_c4_redundancy_warning(all_no, all_no, True, all_no)
    assert aggregate_c4_redundancy_warning(all_no, all_no, False, one_yes)


def test_selection_clarification_and_integrity_priority() -> None:
    acceptable = assessments(True, True, True)
    assert (
        select_candidate_with_redundancy(
            acceptable,
            c4_redundancy_warning=False,
            c4_integrity_invalid=False,
        )
        == "C4"
    )
    assert (
        select_candidate_with_redundancy(
            acceptable,
            c4_redundancy_warning=True,
            c4_integrity_invalid=False,
        )
        == "ASSEMBLY_REDESIGN_REQUIRED"
    )
    assert (
        select_candidate_with_redundancy(
            acceptable,
            c4_redundancy_warning=True,
            c4_integrity_invalid=True,
        )
        == "ASSEMBLY_CANDIDATE_INVALID"
    )


@pytest.mark.parametrize(
    ("candidate_assessments", "expected"),
    (
        (assessments(True, True, False), "ASSEMBLY_REDESIGN_REQUIRED"),
        (assessments(True, False, False), "C2"),
        (assessments(False, True, False), "C3"),
        (assessments(False, False, False), "NONE"),
    ),
)
def test_original_other_selection_cases_are_preserved(
    candidate_assessments: tuple[AssemblyCandidateAssessment, ...],
    expected: str,
) -> None:
    assert (
        select_candidate_with_redundancy(
            candidate_assessments,
            c4_redundancy_warning=False,
            c4_integrity_invalid=False,
        )
        == expected
    )


def test_warning_rules_have_no_economic_inputs() -> None:
    _, amendment, _ = artifacts()
    forbidden = {
        "total_return",
        "CAGR",
        "Sharpe",
        "max_drawdown",
        "ending_equity",
        "dividend_income",
        "benchmark_return",
        "profit_loss",
        "turnover",
        "execution_cost",
    }
    assert set(amendment.forbidden_warning_inputs) == forbidden
    functions = (
        excessive_latch_dependence_warning,
        duplicate_suppression_warning,
        near_duplicate_h1_h4_warning,
        pathological_holding_extension_warning,
        aggregate_c4_redundancy_warning,
        select_candidate_with_redundancy,
    )
    assert all(
        not forbidden.intersection(inspect.signature(function).parameters)
        for function in functions
    )


def test_original_protocol_is_not_mutated() -> None:
    original = protocol()
    before = original.model_dump_json()
    blocked = StrategyAssemblyDevelopmentBlockedAttempt.create(original)
    StrategyAssemblyDevelopmentProtocolAmendment.create(original, blocked)
    assert original.model_dump_json() == before
    assert tuple(item.code for item in original.configurations) == (
        "C0",
        "C1",
        "C2",
        "C3",
        "C4",
    )


def test_amendment_and_effective_protocol_are_deterministic() -> None:
    first = artifacts()
    second = artifacts()
    assert tuple(item.model_dump_json() for item in first) == tuple(
        item.model_dump_json() for item in second
    )
    blocked, amendment, effective = first
    assert amendment.original_protocol_hash == blocked.original_protocol_hash
    assert effective.original_protocol_hash == amendment.original_protocol_hash
    assert effective.amendment_hash == amendment.amendment_hash
    assert (
        effective.effective_protocol_state
        == "ASSEMBLY_DEVELOPMENT_RESERVED_WITH_REDUNDANCY_AMENDMENT"
    )


def test_amendment_zero_execution_and_protection() -> None:
    _, amendment, _ = artifacts()
    assert (
        amendment.strategy_runs,
        amendment.backtests,
        amendment.replay_runs,
        amendment.metrics_runs,
        amendment.provider_calls,
        amendment.snapshot_delta,
        amendment.strategy_version_delta,
        amendment.approval_delta,
        amendment.paper_live_delta,
        amendment.logical_observations,
        amendment.validation_performance_access,
        amendment.future_2027_access,
    ) == (0,) * 12
    assert amendment.future_2027_state == "NOT_FETCHED / NOT_OBSERVED"


def test_artifact_reload_and_idempotent_write(tmp_path: Path) -> None:
    blocked, amendment, effective = artifacts()
    store = StrategyAssemblyRedundancyAmendmentStore(tmp_path)
    store.write_blocked_attempt(blocked)
    store.write_amendment(amendment)
    store.write_effective_protocol(effective)
    store.write_effective_protocol(effective)
    assert store.is_complete()
    assert store.load_blocked_attempt() == blocked
    assert store.load_amendment() == amendment
    assert store.load_effective_protocol() == effective


def test_artifact_tamper_fails_closed(tmp_path: Path) -> None:
    blocked, amendment, effective = artifacts()
    store = StrategyAssemblyRedundancyAmendmentStore(tmp_path)
    store.write_blocked_attempt(blocked)
    store.write_amendment(amendment)
    store.write_effective_protocol(effective)
    payload = json.loads(store.amendment_path.read_text())
    payload["future_2027_access"] = 1
    store.amendment_path.write_text(json.dumps(payload))
    with pytest.raises(ResearchProtocolError, match="integrity"):
        store.load_amendment()


def test_artifact_identity_conflict_fails_closed(tmp_path: Path) -> None:
    blocked, _, _ = artifacts()
    store = StrategyAssemblyRedundancyAmendmentStore(tmp_path)
    store.write_blocked_attempt(blocked)
    store.blocked_attempt_path.write_text("{}")
    with pytest.raises(ResearchProtocolError, match="identity conflict"):
        store.write_blocked_attempt(blocked)
