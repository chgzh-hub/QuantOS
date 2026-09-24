"""Synthetic governance tests for M1-45 Economic Carry Validation."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal, cast

import pytest
from pydantic import ValidationError

from quantos.research.economic_carry_development_evaluation_models import (
    CorporateActionBlindAudit,
    GraceZeroRealDataIdentity,
    MechanismAccountingSanity,
    StrategyRunFacts,
    compare_to_baseline,
    sequence_hash,
)
from quantos.research.economic_carry_development_protocol import (
    EconomicCarryEconomicMetrics,
    EconomicCarryEntitlementMetrics,
    EconomicCarryMechanismDiagnostics,
    economic_carry_parameter_hash,
)
from quantos.research.economic_carry_validation_execution_artifacts import (
    EconomicCarryValidationExecutionStore,
)
from quantos.research.economic_carry_validation_execution_models import (
    EconomicCarryValidationAccessGuard,
    EconomicCarryValidationAuthorization,
    EconomicCarryValidationAuthorizationConsumption,
    EconomicCarryValidationInstrumentDecision,
    EconomicCarryValidationObservation,
    finalize_evaluation,
    finalize_replay,
    validation_outcome,
)
from quantos.research.economic_carry_validation_models import (
    COMPARATOR_PARAMETER_HASH,
    DEVELOPMENT_EVALUATION_HASH,
    DEVELOPMENT_PROTOCOL_HASH,
    FORBIDDEN_PARAMETER_HASH,
    HYPOTHESIS_HASH,
    LEDGER_HASH,
    READINESS_AMENDMENT_HASH,
    SELECTED_PARAMETER_HASH,
    SEMANTIC_SPECIFICATION_HASH,
    STRATEGY_VERSION_ID,
    VALIDATION_SNAPSHOT_HASH,
    VALIDATION_SNAPSHOT_ID,
    VALIDATION_UNIVERSE,
    EconomicCarryValidationProtocol,
    EconomicCarryValidationSeal,
)
from quantos.research.exceptions import ResearchProtocolError

UTC = timezone.utc
HEAD = "b" * 40
CODE_HASH = hashlib.sha256(b"economic-carry-validation-code").hexdigest()
Instrument = Literal["SPY", "QQQ", "IWM"]
Exchange = Literal["ARCX", "XNAS"]
INSTRUMENTS: tuple[tuple[Instrument, Exchange], ...] = (
    ("SPY", "ARCX"),
    ("QQQ", "XNAS"),
    ("IWM", "ARCX"),
)
CANDIDATES: tuple[Literal[0], Literal[1]] = (0, 1)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def authority() -> tuple[
    EconomicCarryValidationProtocol,
    EconomicCarryValidationSeal,
    EconomicCarryValidationAuthorization,
    EconomicCarryValidationAuthorizationConsumption,
]:
    protocol = EconomicCarryValidationProtocol.create(code_provenance="synthetic")
    seal = EconomicCarryValidationSeal.create(
        protocol, sealed_at=datetime(2026, 9, 22, tzinfo=UTC)
    )
    authorization = EconomicCarryValidationAuthorization.create(
        protocol,
        seal,
        issued_at=datetime(2026, 9, 23, tzinfo=UTC),
        validation_code_provenance_hash=CODE_HASH,
        initial_git_head=HEAD,
    )
    consumption = EconomicCarryValidationAuthorizationConsumption.create(
        authorization, consumed_at=datetime(2026, 9, 23, 1, tzinfo=UTC)
    )
    return protocol, seal, authorization, consumption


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


def entitlement(events: int) -> EconomicCarryEntitlementMetrics:
    return EconomicCarryEntitlementMetrics(
        dividend_entitlement_event_count=events,
        dividend_entitled_share_quantity=Decimal(events * 10),
        dividend_income=Decimal(events),
    )


def economic(candidate: int) -> EconomicCarryEconomicMetrics:
    return EconomicCarryEconomicMetrics(
        total_return=Decimal("0.10") - Decimal(candidate) / Decimal("100"),
        cagr=Decimal("0.02"),
        max_drawdown=Decimal("-0.15"),
        annualized_volatility=Decimal("0.12"),
        sharpe_ratio=Decimal("0.5"),
        turnover=Decimal("1") - Decimal(candidate) / Decimal("10"),
        execution_cost=Decimal("10") - Decimal(candidate),
        ending_equity=Decimal("11000") - Decimal(candidate * 100),
    )


def strategy_run(
    symbol: Instrument,
    exchange: Exchange,
    candidate: Literal[0, 1],
    *,
    events: int | None = None,
    component_hash: str | None = None,
) -> StrategyRunFacts:
    parameter_hash = (
        COMPARATOR_PARAMETER_HASH if candidate == 0 else SELECTED_PARAMETER_HASH
    )
    event_count = events if events is not None else 10 + candidate
    component = component_hash or digest(f"ca:{symbol}")
    return StrategyRunFacts(
        instrument=symbol,
        exchange=exchange,
        candidate=candidate,
        candidate_parameter_hash=parameter_hash,
        runtime_parameter_hash=parameter_hash,
        input_hash=digest(f"input:{symbol}:{candidate}"),
        result_hash=digest(f"result:{symbol}:{candidate}"),
        metrics_hash=digest(f"metrics:{symbol}:{candidate}"),
        corporate_action_component_hash=component,
        corporate_action_accounting_version=1,
        corporate_action_source="tiingo:eod:v1",
        strategy_corporate_action_reads=0,
        position_path_frozen_before_accounting=True,
        diagnostics=diagnostics(candidate),
        entitlement=entitlement(event_count),
        economic=economic(candidate),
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
    *, entitlement_overrides: dict[tuple[Instrument, int], int] | None = None
) -> Any:
    protocol, seal, authorization, consumption = authority()
    overrides = entitlement_overrides or {}
    runs = cast(
        Any,
        tuple(
            strategy_run(
                symbol,
                exchange,
                candidate,
                events=overrides.get((symbol, candidate)),
            )
            for symbol, exchange in INSTRUMENTS
            for candidate in CANDIDATES
        ),
    )
    by_key = {(item.instrument, item.candidate): item for item in runs}
    sanity = tuple(
        MechanismAccountingSanity.create(
            instrument=symbol,
            candidate=1,
            baseline=by_key[(symbol, 0)],
            candidate_run=by_key[(symbol, 1)],
        )
        for symbol, _ in INSTRUMENTS
    )
    decisions = cast(
        Any,
        tuple(
            EconomicCarryValidationInstrumentDecision.create(
                instrument=symbol,
                comparator=by_key[(symbol, 0)],
                candidate=by_key[(symbol, 1)],
                accounting_identity_consistent=(
                    sanity[index].state == "MECHANISM_AND_ACCOUNTING_SANITY_PASS"
                ),
            )
            for index, (symbol, _) in enumerate(INSTRUMENTS)
        ),
    )
    supported = sum(
        item.claim == "ECONOMIC_CARRY_VALIDATION_CLAIM_SUPPORTED"
        for item in decisions
    )
    outcome = validation_outcome(decisions)
    criterion = (
        "VALIDATION_BLOCKED_BY_MECHANISM_OR_ACCOUNTING_ANOMALY"
        if outcome.startswith("VALIDATION_BLOCKED")
        else "ECONOMIC_CARRY_VALIDATION_CRITERION_PASS"
        if supported >= 2
        else "ECONOMIC_CARRY_VALIDATION_CRITERION_FAIL"
    )
    return finalize_evaluation(
        {
            "hypothesis_hash": HYPOTHESIS_HASH,
            "ledger_hash": LEDGER_HASH,
            "semantic_specification_hash": SEMANTIC_SPECIFICATION_HASH,
            "readiness_amendment_hash": READINESS_AMENDMENT_HASH,
            "development_protocol_hash": DEVELOPMENT_PROTOCOL_HASH,
            "development_evaluation_hash": DEVELOPMENT_EVALUATION_HASH,
            "validation_protocol_hash": protocol.protocol_hash,
            "validation_seal_hash": seal.seal_hash,
            "authorization_hash": authorization.authorization_hash,
            "authorization_consumption_hash": consumption.consumption_hash,
            "validation_code_provenance_hash": CODE_HASH,
            "comparator_parameter_hash": COMPARATOR_PARAMETER_HASH,
            "selected_parameter_hash": SELECTED_PARAMETER_HASH,
            "forbidden_parameter_hash": FORBIDDEN_PARAMETER_HASH,
            "forbidden_candidate_status": "NOT_AUTHORIZED_FOR_VALIDATION",
            "strategy_version_id": STRATEGY_VERSION_ID,
            "runtime": (
                "simple_trend_filter_exit_continuity_grace_target_percent@1.0.0"
            ),
            "validation_snapshot_id": VALIDATION_SNAPSHOT_ID,
            "validation_snapshot_hash": VALIDATION_SNAPSHOT_HASH,
            "corporate_action_qualification_hash": (
                protocol.corporate_action_qualification_hash
            ),
            "corporate_action_binding_hash": protocol.corporate_action_binding_hash,
            "validation_revision_binding_hash": (
                protocol.validation_revision_binding_hash
            ),
            "corporate_action_component_hashes": (
                protocol.corporate_action_component_hashes
            ),
            "execution_corporate_action_component_hashes": tuple(
                digest(f"ca:{symbol}") for symbol, _ in INSTRUMENTS
            ),
            "corporate_action_accounting": "Corporate Action Accounting v1",
            "validation_dataset_status": (
                "MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET"
            ),
            "validation_classification": "HYPOTHESIS_SPECIFIC_VALIDATION",
            "fixed_variables": tuple(f"fixed-{index}" for index in range(8)),
            "formal_strategy_runs": runs,
            "formal_benchmark_run_count": 0,
            "grace_zero_identity": tuple(identity(item[0]) for item in INSTRUMENTS),
            "corporate_action_blind_audit": blind_audit(),
            "candidate_deltas": tuple(
                compare_to_baseline(by_key[(symbol, 0)], by_key[(symbol, 1)])
                for symbol, _ in INSTRUMENTS
            ),
            "mechanism_accounting_sanity": sanity,
            "instrument_decisions": decisions,
            "supported_instrument_count": supported,
            "validation_criterion": criterion,
            "validation_outcome": outcome,
            "economic_metrics_role": "DESCRIPTIVE_ONLY",
            "no_rescue_statement": (
                "GRACE2_UNOBSERVED_AND_NOT_USED_FOR_VALIDATION_RESCUE"
            ),
            "grace_2_strategy_runs": 0,
            "grace_2_accounting_runs": 0,
            "grace_2_entitlement_metrics": 0,
            "grace_2_performance_reads": 0,
            "grace_2_rescue_uses": 0,
            "provider_calls": 0,
            "observation_state": "OBSERVED_FOR_ECONOMIC_CARRY_VALIDATION",
            "logical_observation_count": 1,
            "contamination_status": (
                "2018_2021_MULTI_HYPOTHESIS_OBSERVED_"
                "HYPOTHESIS_SPECIFIC_VALIDATION"
            ),
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
        }
    )


def build_replay(evaluation: Any) -> Any:
    return finalize_replay(
        {
            "formal_evaluation_hash": evaluation.evaluation_hash,
            "replayed_evaluation_hash": evaluation.evaluation_hash,
            "replay_strategy_runs": evaluation.formal_strategy_runs,
            "result_hashes_equal": True,
            "metrics_hashes_equal": True,
            "diagnostics_equal": True,
            "entitlement_metrics_equal": True,
            "economic_metrics_equal": True,
            "ca_audit_equal": True,
            "decisions_equal": True,
            "outcome_equal": True,
            "evaluation_hash_equal": True,
            "authorization_replay_uses": 0,
            "logical_observation_delta": 0,
            "grace_2_runs": 0,
        }
    )


def test_authorization_is_deterministic_and_exact() -> None:
    protocol, seal, authorization, _ = authority()
    second = EconomicCarryValidationAuthorization.create(
        protocol,
        seal,
        issued_at=datetime(2026, 9, 24, tzinfo=UTC),
        validation_code_provenance_hash=CODE_HASH,
        initial_git_head=HEAD,
    )
    assert second.authorization_hash == authorization.authorization_hash
    assert authorization.validation_snapshot_hash == VALIDATION_SNAPSHOT_HASH
    assert len(authorization.strategy_matrix) == 6
    assert authorization.forbidden_candidate_status == "NOT_AUTHORIZED_FOR_VALIDATION"


def test_authorization_gate_rejects_code_or_head_mutation() -> None:
    protocol, seal, authorization, _ = authority()
    for code_hash, head in ((digest("changed"), HEAD), (CODE_HASH, "c" * 40)):
        with pytest.raises(ResearchProtocolError):
            EconomicCarryValidationAccessGuard.require_authorization_gate(
                protocol=protocol,
                seal=seal,
                authorization=authorization,
                current_code_provenance_hash=code_hash,
                current_git_head=head,
            )


def test_grace_two_access_is_always_rejected() -> None:
    protocol, seal, authorization, consumption = authority()
    with pytest.raises(ResearchProtocolError, match="Grace 2"):
        EconomicCarryValidationAccessGuard.require_strategy_access(
            protocol=protocol,
            seal=seal,
            authorization=authorization,
            consumption=consumption,
            instrument=VALIDATION_UNIVERSE[0],
            parameter_hash=FORBIDDEN_PARAMETER_HASH,
            role="DEVELOPMENT_SELECTED_VALIDATION_CANDIDATE",
            current_code_provenance_hash=CODE_HASH,
        )


def test_exact_matrix_has_six_runs_and_zero_benchmark() -> None:
    protocol, _, authorization, _ = authority()
    assert protocol.future_benchmark_runs == 0
    assert len(authorization.strategy_matrix) == 6
    candidates = {
        item.exit_continuity_grace_bars for item in authorization.strategy_matrix
    }
    assert candidates == {
        0,
        1,
    }


def test_strict_increase_supports_and_equality_is_normal_non_support() -> None:
    baseline = strategy_run("SPY", "ARCX", 0, events=10)
    supported = EconomicCarryValidationInstrumentDecision.create(
        instrument="SPY",
        comparator=baseline,
        candidate=strategy_run("SPY", "ARCX", 1, events=11),
    )
    equal = EconomicCarryValidationInstrumentDecision.create(
        instrument="SPY",
        comparator=baseline,
        candidate=strategy_run("SPY", "ARCX", 1, events=10),
    )
    assert supported.claim == "ECONOMIC_CARRY_VALIDATION_CLAIM_SUPPORTED"
    assert equal.claim == "ECONOMIC_CARRY_VALIDATION_CLAIM_NOT_SUPPORTED"
    assert equal.anomaly == "NONE"


def test_lower_entitlement_is_anomaly() -> None:
    decision = EconomicCarryValidationInstrumentDecision.create(
        instrument="SPY",
        comparator=strategy_run("SPY", "ARCX", 0, events=10),
        candidate=strategy_run("SPY", "ARCX", 1, events=9),
    )
    assert decision.claim == "ACCOUNTING_OR_MECHANISM_IMPLEMENTATION_ANOMALY"


def test_two_of_three_support_confirms_mechanism() -> None:
    evaluation = build_evaluation(
        entitlement_overrides={
            ("SPY", 1): 11,
            ("QQQ", 1): 11,
            ("IWM", 1): 10,
        }
    )
    assert evaluation.supported_instrument_count == 2
    assert evaluation.validation_outcome == "MECHANISM_CONFIRMED"


def test_one_of_three_support_does_not_confirm() -> None:
    evaluation = build_evaluation(
        entitlement_overrides={
            ("SPY", 1): 11,
            ("QQQ", 1): 10,
            ("IWM", 1): 10,
        }
    )
    assert evaluation.validation_outcome == "MECHANISM_NOT_CONFIRMED"


def test_authorization_reload_tamper_and_single_consumption(tmp_path: Path) -> None:
    _, _, authorization, consumption = authority()
    store = EconomicCarryValidationExecutionStore(tmp_path)
    store.write_authorization(authorization)
    store.write_consumption(consumption)
    assert store.load_authorization() == authorization
    assert store.load_consumption().formal_observation_uses == 1
    assert store.load_consumption().replay_uses == 0
    payload = store.authorization_path.read_text().replace(CODE_HASH, "0" * 64)
    store.authorization_path.write_text(payload)
    with pytest.raises(ResearchProtocolError):
        store.load_authorization()


def test_append_only_store_freezes_full_chain(tmp_path: Path) -> None:
    _, _, authorization, consumption = authority()
    evaluation = build_evaluation()
    observation = EconomicCarryValidationObservation.create(
        evaluation, observed_at=datetime(2026, 9, 23, 2, tzinfo=UTC)
    )
    replay = build_replay(evaluation)
    store = EconomicCarryValidationExecutionStore(tmp_path)
    store.write_authorization(authorization)
    store.write_consumption(consumption)
    store.write_evaluation(evaluation)
    store.write_observation(observation)
    store.write_replay(replay)
    assert store.is_complete()
    assert store.observation_count() == 1
    assert store.load_evaluation() == evaluation
    assert store.load_replay() == replay


def test_evaluation_rejects_grace_two_or_wrong_matrix() -> None:
    evaluation = build_evaluation()
    document = evaluation.model_dump(mode="json")
    document["formal_strategy_runs"][1]["candidate"] = 2
    document["formal_strategy_runs"][1]["candidate_parameter_hash"] = (
        economic_carry_parameter_hash(2)
    )
    document["formal_strategy_runs"][1]["runtime_parameter_hash"] = (
        economic_carry_parameter_hash(2)
    )
    with pytest.raises((ValidationError, ValueError)):
        type(evaluation).model_validate(document)


def test_replay_is_same_evaluation_and_uses_no_second_authorization() -> None:
    evaluation = build_evaluation()
    replay = build_replay(evaluation)
    assert replay.formal_evaluation_hash == replay.replayed_evaluation_hash
    assert replay.authorization_replay_uses == 0
    assert replay.logical_observation_delta == 0
    assert replay.grace_2_runs == 0


def test_economic_metrics_do_not_change_primary_decision() -> None:
    comparator = strategy_run("SPY", "ARCX", 0, events=10)
    candidate = strategy_run("SPY", "ARCX", 1, events=11)
    changed = candidate.model_copy(
        update={"economic": economic(0)}, deep=True
    )
    first = EconomicCarryValidationInstrumentDecision.create(
        instrument="SPY", comparator=comparator, candidate=candidate
    )
    second = EconomicCarryValidationInstrumentDecision.create(
        instrument="SPY", comparator=comparator, candidate=changed
    )
    assert first == second
