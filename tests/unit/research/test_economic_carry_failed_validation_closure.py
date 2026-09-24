"""Synthetic governance tests for M1-46 Economic Carry closure."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import cast

import pytest

from quantos.research.economic_carry_development_protocol import (
    EconomicCarryEconomicMetrics,
)
from quantos.research.economic_carry_failed_validation_closure_artifacts import (
    EconomicCarryFailedValidationClosureStore,
)
from quantos.research.economic_carry_failed_validation_closure_models import (
    AUTHORIZATION_HASH,
    DEVELOPMENT_EVALUATION_HASH,
    EXPOSURE_AUDIT_HASH,
    FAILED_ATTEMPT_HASH,
    RECOVERY_DECISION_HASH,
    DevelopmentInstrumentEvidence,
    EconomicCarryFailedValidationEvidenceSynthesis,
    EconomicCarryResearchClosure,
    Instrument,
)
from quantos.research.exceptions import ResearchProtocolError


def economic(value: str) -> EconomicCarryEconomicMetrics:
    return EconomicCarryEconomicMetrics(
        total_return=Decimal(value),
        cagr=Decimal("0.01"),
        max_drawdown=Decimal("-0.10"),
        annualized_volatility=Decimal("0.12"),
        sharpe_ratio=Decimal("0.40"),
        turnover=Decimal("1.00"),
        execution_cost=Decimal("10"),
        ending_equity=Decimal("10100"),
    )


def evidence() -> tuple[
    DevelopmentInstrumentEvidence,
    DevelopmentInstrumentEvidence,
    DevelopmentInstrumentEvidence,
]:
    counts: tuple[
        tuple[Instrument, int, int],
        tuple[Instrument, int, int],
        tuple[Instrument, int, int],
    ] = (("SPY", 22, 28), ("QQQ", 22, 27), ("IWM", 21, 23))
    return cast(
        tuple[
            DevelopmentInstrumentEvidence,
            DevelopmentInstrumentEvidence,
            DevelopmentInstrumentEvidence,
        ],
        tuple(
            DevelopmentInstrumentEvidence(
                instrument=symbol,
                grace_0_entitlement_events=baseline,
                grace_1_entitlement_events=candidate,
                entitlement_event_increase=candidate - baseline,
                claim="ECONOMIC_CARRY_CLAIM_SUPPORTED",
                grace_0_economic=economic("0.05"),
                grace_1_economic=economic("0.06"),
                economic_role="DESCRIPTIVE_ONLY",
            )
            for symbol, baseline, candidate in counts
        ),
    )


def artifacts() -> tuple[
    EconomicCarryFailedValidationEvidenceSynthesis,
    EconomicCarryResearchClosure,
]:
    synthesis = EconomicCarryFailedValidationEvidenceSynthesis.create(evidence())
    return synthesis, EconomicCarryResearchClosure.create(synthesis)


def test_exact_development_authority_and_selected_candidate() -> None:
    synthesis, _ = artifacts()
    assert synthesis.development_evaluation_hash == DEVELOPMENT_EVALUATION_HASH
    assert synthesis.development_selected_candidate == 1
    assert synthesis.candidate_1_development_support == 3
    assert synthesis.candidate_2_development_support == 3


def test_development_entitlement_evidence_is_exact_three_of_three() -> None:
    synthesis, _ = artifacts()
    assert tuple(
        (
            item.instrument,
            item.grace_0_entitlement_events,
            item.grace_1_entitlement_events,
        )
        for item in synthesis.development_evidence
    ) == (("SPY", 22, 28), ("QQQ", 22, 27), ("IWM", 21, 23))
    assert all(
        item.claim == "ECONOMIC_CARRY_CLAIM_SUPPORTED"
        for item in synthesis.development_evidence
    )


def test_development_state_is_support_not_replication() -> None:
    synthesis, closure = artifacts()
    assert synthesis.development_state == "SUPPORTED_ON_DEVELOPMENT_DATA"
    assert synthesis.mechanism_evidence_state == (
        "DEVELOPMENT_SUPPORTED_VALIDATION_INVALIDATED"
    )
    assert "NO_REPLICATION" in closure.scientific_conclusion_boundary


def test_failed_validation_authorities_are_exact() -> None:
    synthesis, _ = artifacts()
    assert synthesis.authorization_hash == AUTHORIZATION_HASH
    assert synthesis.failed_attempt_hash == FAILED_ATTEMPT_HASH
    assert synthesis.exposure_audit_hash == EXPOSURE_AUDIT_HASH
    assert synthesis.recovery_decision_hash == RECOVERY_DECISION_HASH
    assert synthesis.authorization_state == "CONSUMED_FAILED_ATTEMPT"


def test_validation_is_case_two_with_no_research_conclusion() -> None:
    synthesis, _ = artifacts()
    assert synthesis.exposure_classification == (
        "RESULT_BEARING_VALIDATION_EXPOSURE_OCCURRED"
    )
    assert synthesis.validation_research_conclusion == "NONE"
    assert synthesis.validation_evidence_classification.startswith(
        "VALIDATION_ATTEMPT_INVALIDATED"
    )


def test_no_clean_retry_and_no_hidden_result_recovery() -> None:
    synthesis, closure = artifacts()
    assert synthesis.no_clean_retry_state == (
        "NO_CLEAN_RETRY_ON_2018_2021_VALIDATION_DATASET"
    )
    assert synthesis.hidden_validation_result_state == "UNUSED_AND_NOT_RECOVERED"
    assert closure.clean_retry_allowed is False
    assert closure.hidden_validation_result_state == "UNUSED_AND_NOT_RECOVERED"


def test_grace_two_cannot_rescue_h5() -> None:
    synthesis, closure = artifacts()
    assert synthesis.grace_2_governance == (
        "DEVELOPMENT_SUPPORTED_NOT_SELECTED_VALIDATION_NOT_AUTHORIZED"
    )
    assert closure.grace_2_rescue_allowed is False


def test_current_h5_cycle_is_closed() -> None:
    _, closure = artifacts()
    assert closure.current_cycle_decision == "CLOSE_CURRENT_H5_RESEARCH_CYCLE"
    assert closure.current_cycle_closure_state == (
        "DEVELOPMENT_SUPPORTED_VALIDATION_EXPOSED_AND_INVALIDATED_"
        "FUTURE_HOLDOUT_PROTECTED"
    )
    assert closure.m1_research_ledger_status == "H5_CURRENT_RESEARCH_CYCLE_CLOSED"


def test_2027_remains_protected() -> None:
    synthesis, closure = artifacts()
    assert synthesis.year_2027_state == "NOT_FETCHED / NOT_OBSERVED"
    assert synthesis.future_holdout_decision == "DO_NOT_USE_FUTURE_2027_TO_RESCUE_H5"
    assert closure.year_2027_state == "NOT_FETCHED / NOT_OBSERVED"


def test_zero_execution_and_provider_protection() -> None:
    synthesis, _ = artifacts()
    assert synthesis.strategy_runs == 0
    assert synthesis.accounting_runs == 0
    assert synthesis.backtests == 0
    assert synthesis.replay_runs == 0
    assert synthesis.metrics_runs == 0
    assert synthesis.provider_calls == 0
    assert synthesis.snapshot_delta == 0


def test_no_confirmed_or_not_confirmed_state_is_present() -> None:
    synthesis, closure = artifacts()
    payload = synthesis.model_dump_json() + closure.model_dump_json()
    assert "MECHANISM_CONFIRMED" not in payload
    assert "MECHANISM_NOT_CONFIRMED" not in payload


def test_synthesis_and_closure_are_deterministic() -> None:
    first = artifacts()
    second = artifacts()
    assert first == second
    assert first[0].synthesis_hash == second[0].synthesis_hash
    assert first[1].closure_hash == second[1].closure_hash


def test_store_reload_and_identity_chain(tmp_path: Path) -> None:
    synthesis, closure = artifacts()
    store = EconomicCarryFailedValidationClosureStore(tmp_path)
    store.write_synthesis(synthesis)
    store.write_closure(closure)
    assert store.is_complete()
    assert store.load_synthesis() == synthesis
    assert store.load_closure() == closure


def test_store_rejects_tamper_and_identity_conflict(tmp_path: Path) -> None:
    synthesis, _ = artifacts()
    store = EconomicCarryFailedValidationClosureStore(tmp_path)
    store.write_synthesis(synthesis)
    payload = store.synthesis_path.read_text().replace(
        "SUPPORTED_ON_DEVELOPMENT_DATA", "MECHANISM_CONFIRMED"
    )
    store.synthesis_path.write_text(payload)
    with pytest.raises(ResearchProtocolError):
        store.load_synthesis()
    with pytest.raises(ResearchProtocolError):
        store.write_synthesis(synthesis)


def test_future_research_requires_new_preregistration() -> None:
    _, closure = artifacts()
    assert closure.future_research_rule == (
        "NEW_HYPOTHESIS_AND_PREREGISTRATION_WITH_NEW_DATA_GOVERNANCE_REQUIRED"
    )
    assert closure.next_step == "M1_47_RESEARCH_PROGRAM_SYNTHESIS_AND_M1_CLOSURE"
