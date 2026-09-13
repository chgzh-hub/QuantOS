"""Synthetic-only M1-22 evidence synthesis and readiness tests."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import pytest

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.signal_persistence_development_models import (
    EconomicMetrics,
    MechanismMetrics,
)
from quantos.research.signal_persistence_evidence_synthesis_artifacts import (
    SignalPersistenceEvidenceSynthesisStore,
)
from quantos.research.signal_persistence_evidence_synthesis_models import (
    DEVELOPMENT_EVALUATION_HASH,
    DEVELOPMENT_PROTOCOL_HASH,
    HYPOTHESIS_HASH,
    VALIDATION_EVALUATION_HASH,
    VALIDATION_PROTOCOL_HASH,
    VALIDATION_SEAL_HASH,
    ContaminationStatus,
    CostBurdenEvidence,
    EconomicEvidenceAssessment,
    EvidenceSynthesisGuard,
    Instrument,
    MechanismDirectionEvidence,
    MechanismReplicationAssessment,
    MechanismReplicationRow,
    Period,
    PeriodInstrumentEvidence,
    ReadinessDimension,
    SecondaryMechanismEvidence,
    StrictHoldoutReadinessAssessment,
    SynthesisSideEffects,
    determine_readiness,
    finalize_synthesis,
)
from quantos.research.signal_persistence_validation_models import (
    CANDIDATE_3_PARAMETER_HASH,
    COMPARATOR_PARAMETER_HASH,
    SELECTED_PARAMETER_HASH,
    STRATEGY_VERSION_ID,
)

INSTRUMENTS: tuple[Instrument, Instrument, Instrument] = ("SPY", "QQQ", "IWM")
PERIODS: tuple[Period, Period] = ("DEVELOPMENT", "VALIDATION")


def _mechanism() -> MechanismMetrics:
    return MechanismMetrics(
        regime_transitions=10,
        short_cycle_count=2,
        short_cycle_ratio=Decimal("0.2"),
        round_trip_count=4,
        average_holding_duration=Decimal("10"),
        turnover=Decimal("2"),
        execution_cost=Decimal("20"),
        time_invested=Decimal("0.5"),
        average_capital_deployed=Decimal("0.49"),
    )


def _economic(return_: str, *, benchmark: bool = False) -> EconomicMetrics:
    return EconomicMetrics(
        total_return=Decimal("0.5") if benchmark else Decimal(return_),
        cagr=Decimal(return_),
        max_drawdown=Decimal("-0.1"),
        annualized_volatility=Decimal("0.15"),
        sharpe_ratio=Decimal("0.5"),
        dividend_income=Decimal("50"),
        ending_equity=Decimal("11000"),
    )


def _replication() -> MechanismReplicationAssessment:
    rows = []
    for instrument in INSTRUMENTS:
        directions = []
        for period in PERIODS:
            directions.append(
                MechanismDirectionEvidence(
                    period=period,
                    instrument=instrument,
                    regime_transitions_delta=-2,
                    short_cycle_ratio_delta=Decimal("-0.1"),
                    turnover_delta=Decimal("-1"),
                    execution_cost_delta=Decimal("-5"),
                    transitions_nonincrease=True,
                    short_cycle_ratio_nonincrease=True,
                    turnover_nonincrease=True,
                    execution_cost_nonincrease=True,
                    supported=True,
                )
            )
        rows.append(
            MechanismReplicationRow(
                instrument=instrument,
                development=directions[0],
                validation=directions[1],
                replicated=True,
            )
        )
    return MechanismReplicationAssessment.create(cast(Any, tuple(rows)))


def _economic_assessment() -> EconomicEvidenceAssessment:
    layers = []
    for index, (period, instrument) in enumerate(
        (period, instrument) for period in PERIODS for instrument in INSTRUMENTS
    ):
        candidate_return = "0.2" if index % 2 == 0 else "0.0"
        layers.append(
            PeriodInstrumentEvidence(
                period=period,
                instrument=instrument,
                candidate=_economic(candidate_return),
                comparator=_economic("0.1"),
                benchmark=_economic("0.5", benchmark=True),
                candidate_mechanism=_mechanism(),
                comparator_mechanism=_mechanism(),
            )
        )
    return EconomicEvidenceAssessment.create(cast(Any, tuple(layers)))


def _dimensions() -> tuple[ReadinessDimension, ...]:
    names = (
        "MECHANISM_REPLICATION",
        "CROSS_INSTRUMENT_CONSISTENCY",
        "DEVELOPMENT_VALIDATION_INDEPENDENCE",
        "PARAMETER_FREEZE_INTEGRITY",
        "ECONOMIC_EVIDENCE_CONSISTENCY",
        "TRANSACTION_COST_BURDEN",
        "BENCHMARK_GAP",
        "MODEL_SIMPLICITY",
        "DATA_ACCOUNTING_INTEGRITY",
        "REMAINING_DEGREES_OF_FREEDOM",
        "YEAR_2027_CONTAMINATION_STATUS",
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
    economic = _economic_assessment()
    readiness = StrictHoldoutReadinessAssessment.create(
        dimensions=_dimensions(),
        mechanism_state=replication.state,
        economic_state=economic.state,
        integrity_verified=True,
        year_2027_state="NOT_FETCHED / NOT_OBSERVED",
        year_2027_metadata_count=0,
    )
    costs = tuple(
        CostBurdenEvidence(
            period=period,
            instrument=instrument,
            turnover=Decimal("2"),
            execution_cost=Decimal("20"),
            cost_to_initial_capital=Decimal("0.002"),
        )
        for period in PERIODS
        for instrument in INSTRUMENTS
    )
    secondary = tuple(
        SecondaryMechanismEvidence(
            period=period,
            instrument=instrument,
            average_holding_duration_delta=Decimal("2"),
            time_invested_delta=Decimal("0.01"),
            average_capital_deployed_delta=Decimal("0.01"),
            dividend_income_delta=Decimal("5"),
        )
        for period in PERIODS
        for instrument in INSTRUMENTS
    )
    return finalize_synthesis(
        {
            "hypothesis_hash": HYPOTHESIS_HASH,
            "development_protocol_hash": DEVELOPMENT_PROTOCOL_HASH,
            "development_evaluation_hash": DEVELOPMENT_EVALUATION_HASH,
            "validation_protocol_hash": VALIDATION_PROTOCOL_HASH,
            "validation_seal_hash": VALIDATION_SEAL_HASH,
            "validation_evaluation_hash": VALIDATION_EVALUATION_HASH,
            "strategy_version_id": STRATEGY_VERSION_ID,
            "strategy_version_status": "TESTING",
            "selected_candidate": 2,
            "selected_parameter_hash": SELECTED_PARAMETER_HASH,
            "comparator_candidate": 1,
            "comparator_parameter_hash": COMPARATOR_PARAMETER_HASH,
            "candidate_3_parameter_hash": CANDIDATE_3_PARAMETER_HASH,
            "candidate_3_status": "NOT_AUTHORIZED",
            "development_observation_state": (
                "OBSERVED_FOR_SIGNAL_PERSISTENCE_DEVELOPMENT"
            ),
            "validation_observation_state": (
                "OBSERVED_FOR_SIGNAL_PERSISTENCE_VALIDATION"
            ),
            "mechanism_replication": replication,
            "economic_evidence": economic,
            "benchmark_context": "DESCRIPTIVE_ONLY",
            "transaction_cost_evidence": costs,
            "secondary_mechanism_evidence": secondary,
            "contamination_map": (
                ContaminationStatus(interval="2010-2017", state="OBSERVED", role="DEV"),
                ContaminationStatus(interval="2018-2021", state="OBSERVED", role="VAL"),
                ContaminationStatus(interval="2025", state="EVALUATED", role="MOTIVE"),
                ContaminationStatus(interval="2026", state="CONTAMINATED", role="NONE"),
                ContaminationStatus(
                    interval="2027", state="NOT_FETCHED / NOT_OBSERVED", role="FUTURE"
                ),
            ),
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "readiness": readiness,
            "prohibited_next_actions": ("combined optimization",),
            "allowed_next_action": (
                "END_HYPOTHESIS_1_OR_REVIEW_HYPOTHESIS_2_READINESS"
            ),
            "side_effects": SynthesisSideEffects(),
            "code_provenance": "git:test",
        }
    )


def test_authority_hash_constants_are_exact() -> None:
    assert DEVELOPMENT_PROTOCOL_HASH == (
        "9923c1b60d79ac9cbc5c0156e31d7e9b29719b856f8de003cc71e0bb09337ccf"
    )
    assert DEVELOPMENT_EVALUATION_HASH == (
        "49dfc6fdf3a7b08f9b17088e479beb7e0cc9518a43cc8258828567a8cdc433bf"
    )
    assert VALIDATION_PROTOCOL_HASH == (
        "b3700c3bdca58bde91332107190190a733014652682a5a7c449cfc2c33fe671b"
    )
    assert VALIDATION_SEAL_HASH == (
        "4ce3c1478aa7d00cd0ff1a3736d365537ecbd503846d90e6dc632f4d167b5c40"
    )
    assert VALIDATION_EVALUATION_HASH == (
        "04fe8945ed598d6db52f2f7171528f7036c39a2c3d2100ac8ec7b7a72a450b6d"
    )


def test_mechanism_replication_is_three_of_three() -> None:
    assessment = _replication()
    assert assessment.development_supported_count == 3
    assert assessment.validation_supported_count == 3
    assert assessment.replicated_instrument_count == 3
    assert assessment.state == "REPLICATED"


def test_economic_assessment_is_deterministic_and_mixed() -> None:
    first = _economic_assessment()
    second = _economic_assessment()
    assert first == second
    assert first.state == "ECONOMICALLY_MIXED"
    assert first.benchmark_return_gap_count == 6


@pytest.mark.parametrize(
    ("mechanism", "economic", "integrity", "year", "count", "expected"),
    [
        (
            "NOT_REPLICATED",
            "ECONOMICALLY_CONSISTENT_POSITIVE",
            True,
            "NOT_FETCHED / NOT_OBSERVED",
            0,
            "NOT_READY_FOR_STRICT_HOLDOUT_PREREGISTRATION",
        ),
        (
            "REPLICATED",
            "ECONOMICALLY_CONSISTENT_POSITIVE",
            True,
            "CONTAMINATED / PARTIALLY_EVALUATED",
            1,
            "NOT_READY_FOR_STRICT_HOLDOUT_PREREGISTRATION",
        ),
        (
            "REPLICATED",
            "ECONOMICALLY_CONSISTENT_POSITIVE",
            False,
            "NOT_FETCHED / NOT_OBSERVED",
            0,
            "NOT_READY_FOR_STRICT_HOLDOUT_PREREGISTRATION",
        ),
        (
            "REPLICATED",
            "ECONOMICALLY_MIXED",
            True,
            "NOT_FETCHED / NOT_OBSERVED",
            0,
            "DEFER_STRICT_HOLDOUT_PREREGISTRATION",
        ),
    ],
)
def test_readiness_fail_closed_and_defer_rules(
    mechanism: Any,
    economic: Any,
    integrity: bool,
    year: str,
    count: int,
    expected: str,
) -> None:
    assert determine_readiness(
        mechanism_state=mechanism,
        economic_state=economic,
        integrity_verified=integrity,
        year_2027_state=year,
        year_2027_metadata_count=count,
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
        "COMBINED_OPTIMIZATION",
        "CANDIDATE_3_RUN",
    ],
)
def test_prohibited_operations_fail_closed(action: str) -> None:
    with pytest.raises(ValueError, match="frozen-artifact"):
        EvidenceSynthesisGuard.reject_prohibited_action(action)


def test_any_2027_access_fails_closed() -> None:
    with pytest.raises(ValueError, match="frozen-artifact"):
        EvidenceSynthesisGuard.reject_prohibited_action("UNKNOWN", year=2027)


def test_synthesis_identity_observed_states_and_zero_side_effects() -> None:
    synthesis = _synthesis()
    assert synthesis.candidate_3_status == "NOT_AUTHORIZED"
    assert synthesis.development_observation_state.endswith("DEVELOPMENT")
    assert synthesis.validation_observation_state.endswith("VALIDATION")
    assert synthesis.year_2027_state == "NOT_FETCHED / NOT_OBSERVED"
    assert synthesis.readiness.decision == "DEFER_STRICT_HOLDOUT_PREREGISTRATION"
    assert synthesis.side_effects == SynthesisSideEffects()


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
    assert "machine_path" not in document
    store = SignalPersistenceEvidenceSynthesisStore(tmp_path)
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
