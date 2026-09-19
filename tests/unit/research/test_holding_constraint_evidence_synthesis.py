"""Synthetic-only M1-28 evidence-synthesis and readiness tests."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import pytest

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.holding_constraint_development_models import (
    EconomicMetrics,
    MechanismMetrics,
)
from quantos.research.holding_constraint_evidence_synthesis_artifacts import (
    HoldingConstraintEvidenceSynthesisStore,
)
from quantos.research.holding_constraint_evidence_synthesis_models import (
    DEVELOPMENT_EVALUATION_HASH,
    DEVELOPMENT_PROTOCOL_HASH,
    HYPOTHESIS_HASH,
    READINESS_HASH,
    VALIDATION_EVALUATION_HASH,
    VALIDATION_PROTOCOL_HASH,
    VALIDATION_SEAL_HASH,
    ContaminationStatus,
    ExposureEvidence,
    FutureStrictHoldoutReadinessAssessment,
    HoldingConstraintEconomicEvidenceAssessment,
    HoldingConstraintEvidenceSynthesisGuard,
    HoldingConstraintMechanismDirectionEvidence,
    HoldingConstraintMechanismReplicationAssessment,
    HoldingConstraintMechanismReplicationRow,
    Instrument,
    Period,
    PeriodInstrumentEvidence,
    ReadinessDimension,
    SynthesisSideEffects,
    TransactionCostBurden,
    determine_readiness,
    finalize_synthesis,
)
from quantos.research.holding_constraint_validation_models import (
    CANDIDATE_3_PARAMETER_HASH,
    COMPARATOR_PARAMETER_HASH,
    SELECTED_PARAMETER_HASH,
    STRATEGY_VERSION_ID,
)

INSTRUMENTS: tuple[Instrument, Instrument, Instrument] = ("SPY", "QQQ", "IWM")
PERIODS: tuple[Period, Period] = ("DEVELOPMENT", "VALIDATION")


def _mechanism(*, candidate: bool = True) -> MechanismMetrics:
    return MechanismMetrics(
        short_cycle_count=2 if candidate else 4,
        short_cycle_ratio=Decimal("0.1") if candidate else Decimal("0.2"),
        round_trip_count=3,
        average_holding_duration=Decimal("8") if candidate else Decimal("6"),
        turnover=Decimal("2") if candidate else Decimal("3"),
        execution_cost=Decimal("20") if candidate else Decimal("30"),
        raw_regime_transition_count=10,
        eligible_position_transition_count=6 if candidate else 8,
        time_invested=Decimal("0.55") if candidate else Decimal("0.50"),
        average_capital_deployed=(
            Decimal("0.54") if candidate else Decimal("0.49")
        ),
        suppressed_exit_count=3 if candidate else 0,
    )


def _economic(value: str, *, benchmark: bool = False) -> EconomicMetrics:
    total_return = Decimal("0.5") if benchmark else Decimal(value)
    return EconomicMetrics(
        total_return=total_return,
        cagr=Decimal(value),
        max_drawdown=Decimal("-0.1"),
        annualized_volatility=Decimal("0.15"),
        sharpe_ratio=Decimal("0.5"),
        dividend_income=Decimal("50"),
        ending_equity=Decimal("11000"),
    )


def _direction(period: Period, instrument: Instrument) -> Any:
    return HoldingConstraintMechanismDirectionEvidence(
        period=period,
        instrument=instrument,
        raw_transition_candidate=10,
        raw_transition_comparator=10,
        raw_transition_equal=True,
        short_cycle_count_delta=-2,
        short_cycle_ratio_delta=Decimal("-0.1"),
        turnover_delta=Decimal("-1"),
        execution_cost_delta=Decimal("-10"),
        average_holding_duration_delta=Decimal("2"),
        eligible_position_transition_delta=-2,
        suppressed_exit_count=3,
        supported=True,
    )


def _replication() -> HoldingConstraintMechanismReplicationAssessment:
    rows = tuple(
        HoldingConstraintMechanismReplicationRow(
            instrument=instrument,
            development=_direction("DEVELOPMENT", instrument),
            validation=_direction("VALIDATION", instrument),
            replicated=True,
        )
        for instrument in INSTRUMENTS
    )
    return HoldingConstraintMechanismReplicationAssessment.create(cast(Any, rows))


def _economics() -> HoldingConstraintEconomicEvidenceAssessment:
    layers = []
    for index, (period, instrument) in enumerate(
        (period, instrument) for period in PERIODS for instrument in INSTRUMENTS
    ):
        layers.append(
            PeriodInstrumentEvidence(
                period=period,
                instrument=instrument,
                candidate=_economic("0.2" if index % 2 == 0 else "0.0"),
                comparator=_economic("0.1"),
                benchmark=_economic("0.5", benchmark=True),
                candidate_mechanism=_mechanism(),
                comparator_mechanism=_mechanism(candidate=False),
            )
        )
    return HoldingConstraintEconomicEvidenceAssessment.create(
        cast(Any, tuple(layers))
    )


def _dimensions() -> tuple[ReadinessDimension, ...]:
    names = (
        "MECHANISM_REPLICATION",
        "CROSS_INSTRUMENT_CONSISTENCY",
        "DEVELOPMENT_VALIDATION_INDEPENDENCE",
        "CANDIDATE_FREEZE_INTEGRITY",
        "ECONOMIC_EVIDENCE_CONSISTENCY",
        "TRANSACTION_COST_BURDEN",
        "BENCHMARK_GAP",
        "MODEL_SIMPLICITY",
        "IMPLEMENTATION_INTEGRITY",
        "DATA_ACCOUNTING_INTEGRITY",
        "REMAINING_DEGREES_OF_FREEDOM",
        "CROSS_HYPOTHESIS_CONTAMINATION",
        "FUTURE_HOLDOUT_AVAILABILITY",
        "GOVERNANCE_READINESS",
    )
    return tuple(
        ReadinessDimension(
            dimension=cast(Any, name), state="SATISFIED", evidence="synthetic"
        )
        for name in names
    )


def _synthesis() -> Any:
    replication = _replication()
    economics = _economics()
    readiness = FutureStrictHoldoutReadinessAssessment.create(
        dimensions=_dimensions(),
        mechanism_state=replication.state,
        economic_state=economics.state,
        implementation_integrity_verified=True,
        candidate_freeze_integrity_verified=True,
        future_holdout_state="NOT_FETCHED / NOT_OBSERVED",
        future_holdout_metadata_count=0,
    )
    costs = tuple(
        TransactionCostBurden(
            period=period,
            instrument=instrument,
            turnover=Decimal("2"),
            execution_cost=Decimal("20"),
            cost_to_initial_capital=Decimal("0.002"),
        )
        for period in PERIODS
        for instrument in INSTRUMENTS
    )
    exposures = tuple(
        ExposureEvidence(
            period=period,
            instrument=instrument,
            candidate_time_invested=Decimal("0.55"),
            comparator_time_invested=Decimal("0.50"),
            time_invested_delta=Decimal("0.05"),
            candidate_average_capital_deployed=Decimal("0.54"),
            comparator_average_capital_deployed=Decimal("0.49"),
            average_capital_deployed_delta=Decimal("0.05"),
        )
        for period in PERIODS
        for instrument in INSTRUMENTS
    )
    return finalize_synthesis(
        {
            "hypothesis_hash": HYPOTHESIS_HASH,
            "readiness_hash": READINESS_HASH,
            "development_protocol_hash": DEVELOPMENT_PROTOCOL_HASH,
            "development_evaluation_hash": DEVELOPMENT_EVALUATION_HASH,
            "validation_protocol_hash": VALIDATION_PROTOCOL_HASH,
            "validation_seal_hash": VALIDATION_SEAL_HASH,
            "validation_evaluation_hash": VALIDATION_EVALUATION_HASH,
            "strategy_version_id": STRATEGY_VERSION_ID,
            "strategy_version_status": "TESTING",
            "selected_candidate": 2,
            "selected_minimum_holding_bars": 2,
            "selected_parameter_hash": SELECTED_PARAMETER_HASH,
            "comparator_candidate": 0,
            "comparator_minimum_holding_bars": 0,
            "comparator_parameter_hash": COMPARATOR_PARAMETER_HASH,
            "candidate_3_parameter_hash": CANDIDATE_3_PARAMETER_HASH,
            "candidate_3_status": "NOT_AUTHORIZED",
            "candidate_3_runs": 0,
            "development_observation_state": (
                "OBSERVED_FOR_HOLDING_CONSTRAINT_DEVELOPMENT"
            ),
            "validation_observation_state": (
                "OBSERVED_FOR_HOLDING_CONSTRAINT_VALIDATION"
            ),
            "mechanism_replication": replication,
            "economic_evidence": economics,
            "benchmark_context": "DESCRIPTIVE_ONLY",
            "transaction_cost_burden": costs,
            "exposure_evidence": exposures,
            "contamination_map": (
                ContaminationStatus(interval="2010-2017", state="OBSERVED", role="DEV"),
                ContaminationStatus(interval="2018-2021", state="OBSERVED", role="VAL"),
                ContaminationStatus(interval="2025", state="EVALUATED", role="PAST"),
                ContaminationStatus(interval="2026", state="CONTAMINATED", role="NONE"),
                ContaminationStatus(
                    interval="2027",
                    state="NOT_FETCHED / NOT_OBSERVED",
                    role="FUTURE",
                ),
            ),
            "future_holdout_state": "NOT_FETCHED / NOT_OBSERVED",
            "future_holdout_metadata_count": 0,
            "readiness": readiness,
            "candidate_future_tuning_status": (
                "FROZEN_AFTER_DEVELOPMENT_AND_VALIDATION"
            ),
            "prohibited_next_actions": ("candidate tuning",),
            "allowed_next_action": (
                "ARCHIVE_CANDIDATE_2_AND_EVALUATE_HYPOTHESIS_3_READINESS"
            ),
            "side_effects": SynthesisSideEffects(),
            "code_provenance": "git:test",
        }
    )


def test_authority_hashes_and_candidate_identities_are_exact() -> None:
    assert HYPOTHESIS_HASH == (
        "a383114b7db79f2c4bcb95066665b9437087da8f11b23386bf4afedcc784c6a2"
    )
    assert READINESS_HASH == (
        "6edfe58c0f101ad25c9c3f6c414126c62a2191fe7d801ec67cd9119ed523f48f"
    )
    assert DEVELOPMENT_PROTOCOL_HASH == (
        "cbb8f1a69b15548154e1d8f73cf6300ca0a52eb252fe5ebfc4a7f6c7e0c29b3e"
    )
    assert DEVELOPMENT_EVALUATION_HASH == (
        "c5723fe9dd70671e4e2fd05978054c38ef36755cc811fe5ce096d17117593bd0"
    )
    assert VALIDATION_PROTOCOL_HASH == (
        "12476a1528d0f31822873c6bcbba7766d697f93064f348da47478c9c5a9efc7e"
    )
    assert VALIDATION_SEAL_HASH == (
        "94d8969ec54791e86bee52d297cd9f3d1de0945fd691b38e7b6c0145a272118b"
    )
    assert VALIDATION_EVALUATION_HASH == (
        "0677b74a5599d7b6644c9907eea7f9687cb177a58b6b0a471733ff64510ebe48"
    )
    assert SELECTED_PARAMETER_HASH.startswith("bdda49")
    assert COMPARATOR_PARAMETER_HASH.startswith("9d5d3c")


def test_observed_states_candidates_and_zero_side_effects() -> None:
    synthesis = _synthesis()
    assert synthesis.development_observation_state.endswith("DEVELOPMENT")
    assert synthesis.validation_observation_state.endswith("VALIDATION")
    assert (synthesis.selected_candidate, synthesis.selected_minimum_holding_bars) == (
        2,
        2,
    )
    assert (
        synthesis.comparator_candidate,
        synthesis.comparator_minimum_holding_bars,
    ) == (0, 0)
    assert synthesis.candidate_3_status == "NOT_AUTHORIZED"
    assert synthesis.candidate_3_runs == 0
    assert synthesis.side_effects == SynthesisSideEffects()


def test_mechanism_replication_is_deterministic_three_of_three() -> None:
    first = _replication()
    second = _replication()
    assert first == second
    assert first.development_supported_count == 3
    assert first.validation_supported_count == 3
    assert first.replicated_instrument_count == 3
    assert first.state == "REPLICATED"


def test_economics_are_deterministic_mixed_and_benchmark_is_six_of_six() -> None:
    first = _economics()
    second = _economics()
    assert first == second
    assert first.state == "ECONOMICALLY_MIXED"
    assert first.benchmark_higher_return_count == 6


@pytest.mark.parametrize(
    (
        "mechanism",
        "economic",
        "implementation",
        "freeze",
        "future",
        "count",
        "expected",
    ),
    [
        (
            "NOT_REPLICATED",
            "ECONOMICALLY_CONSISTENT_POSITIVE",
            True,
            True,
            "NOT_FETCHED / NOT_OBSERVED",
            0,
            "NOT_READY_FOR_FUTURE_STRICT_HOLDOUT_PREREGISTRATION",
        ),
        (
            "REPLICATED",
            "ECONOMICALLY_CONSISTENT_POSITIVE",
            False,
            True,
            "NOT_FETCHED / NOT_OBSERVED",
            0,
            "NOT_READY_FOR_FUTURE_STRICT_HOLDOUT_PREREGISTRATION",
        ),
        (
            "REPLICATED",
            "ECONOMICALLY_CONSISTENT_POSITIVE",
            True,
            False,
            "NOT_FETCHED / NOT_OBSERVED",
            0,
            "NOT_READY_FOR_FUTURE_STRICT_HOLDOUT_PREREGISTRATION",
        ),
        (
            "REPLICATED",
            "ECONOMICALLY_CONSISTENT_POSITIVE",
            True,
            True,
            "CONTAMINATED / PARTIALLY_EVALUATED",
            1,
            "NOT_READY_FOR_FUTURE_STRICT_HOLDOUT_PREREGISTRATION",
        ),
        (
            "REPLICATED",
            "ECONOMICALLY_MIXED",
            True,
            True,
            "NOT_FETCHED / NOT_OBSERVED",
            0,
            "DEFER_FUTURE_STRICT_HOLDOUT_PREREGISTRATION",
        ),
    ],
)
def test_readiness_is_fail_closed_and_supports_defer(
    mechanism: Any,
    economic: Any,
    implementation: bool,
    freeze: bool,
    future: str,
    count: int,
    expected: str,
) -> None:
    assert determine_readiness(
        mechanism_state=mechanism,
        economic_state=economic,
        implementation_integrity_verified=implementation,
        candidate_freeze_integrity_verified=freeze,
        future_holdout_state=future,
        future_holdout_metadata_count=count,
    ) == expected


@pytest.mark.parametrize(
    "action",
    [
        "PROVIDER_ACCESS",
        "SNAPSHOT_CREATION",
        "PRICE_READ",
        "STRATEGY_RUN",
        "BENCHMARK_RUN",
        "BACKTEST_RUN",
        "METRICS_RUN",
        "REPLAY_RUN",
        "CROSS_HYPOTHESIS_OPTIMIZATION",
        "COMBINATION",
        "CANDIDATE_TUNING",
        "CANDIDATE_3_RUN",
    ],
)
def test_prohibited_operations_fail_closed(action: str) -> None:
    with pytest.raises(ValueError, match="frozen-artifact"):
        HoldingConstraintEvidenceSynthesisGuard.reject_prohibited_action(action)


def test_future_2027_access_fails_closed() -> None:
    with pytest.raises(ValueError, match="frozen-artifact"):
        HoldingConstraintEvidenceSynthesisGuard.reject_prohibited_action(
            "UNKNOWN", year=2027
        )


def test_synthesis_is_deterministic_reloadable_and_tamper_evident(
    tmp_path: Path,
) -> None:
    first = _synthesis()
    second = _synthesis()
    assert first.synthesis_id == second.synthesis_id
    assert first.synthesis_hash == second.synthesis_hash
    document = first.model_dump(mode="json")
    assert "created_at" not in document
    assert "operator" not in document
    assert "local_path" not in document
    store = HoldingConstraintEvidenceSynthesisStore(tmp_path)
    store.write(first)
    assert store.load() == first
    store.path.write_text(
        store.path.read_text().replace(
            '"candidate_3_status": "NOT_AUTHORIZED"',
            '"candidate_3_status": "AUTHORIZED"',
        )
    )
    with pytest.raises(ResearchProtocolError, match="integrity"):
        store.load()
