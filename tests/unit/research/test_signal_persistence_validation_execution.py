"""Synthetic M1-21 authorization, decision, and artifact safety tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Literal, cast

import pytest
from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.hypothesis_development_protocol import ProtocolRange
from quantos.research.signal_persistence_development_models import (
    EconomicMetrics,
    MechanismMetrics,
)
from quantos.research.signal_persistence_validation_execution_artifacts import (
    SignalPersistenceValidationExecutionStore,
)
from quantos.research.signal_persistence_validation_execution_models import (
    ValidationBenchmarkRunFacts,
    ValidationEvaluationAttempt,
    ValidationObservationRecord,
    ValidationStrategyRunFacts,
    compare_validation_runs,
    finalize_validation_evaluation,
    finalize_validation_replay,
)
from quantos.research.signal_persistence_validation_models import (
    COMPARATOR_PARAMETER_HASH,
    SELECTED_PARAMETER_HASH,
    VALIDATION_SNAPSHOT_HASH,
    SignalPersistenceValidationAccessGuard,
    SignalPersistenceValidationProtocol,
    ValidationExecutionAuthorization,
    ValidationInstrument,
    ValidationProtocolSeal,
)

SHA = "a" * 64
UTC = timezone.utc
NOW = datetime(2026, 9, 13, 9, 0, tzinfo=UTC)
INSTRUMENTS = (("SPY", "ARCX"), ("QQQ", "XNAS"), ("IWM", "ARCX"))


def _protocol() -> SignalPersistenceValidationProtocol:
    return SignalPersistenceValidationProtocol.create(code_provenance="git:test")


def _authority() -> tuple[
    SignalPersistenceValidationProtocol,
    ValidationProtocolSeal,
    ValidationExecutionAuthorization,
]:
    protocol = _protocol()
    seal = ValidationProtocolSeal.create(protocol, sealed_at=NOW)
    authorization = ValidationExecutionAuthorization.create(
        protocol,
        seal,
        created_at=NOW + timedelta(seconds=1),
        code_provenance="git:test",
    )
    return protocol, seal, authorization


def _mechanism(*, transitions: int = 8, ratio: str = "0.2") -> MechanismMetrics:
    return MechanismMetrics(
        regime_transitions=transitions,
        short_cycle_count=2,
        short_cycle_ratio=Decimal(ratio),
        round_trip_count=4,
        average_holding_duration=Decimal("10"),
        turnover=Decimal("2"),
        execution_cost=Decimal("20"),
        time_invested=Decimal("0.5"),
        average_capital_deployed=Decimal("0.49"),
    )


def _economic(*, return_: str = "0.1") -> EconomicMetrics:
    return EconomicMetrics(
        total_return=Decimal(return_),
        cagr=Decimal("0.02"),
        max_drawdown=Decimal("-0.1"),
        annualized_volatility=Decimal("0.2"),
        sharpe_ratio=Decimal("0.1"),
        dividend_income=Decimal("50"),
        ending_equity=Decimal("11000"),
    )


def _run(
    symbol: str,
    exchange: str,
    role: Literal["SELECTED_CANDIDATE", "FIXED_BASELINE_COMPARATOR"],
    *,
    mechanism: MechanismMetrics | None = None,
    return_: str = "0.1",
) -> ValidationStrategyRunFacts:
    selected = role == "SELECTED_CANDIDATE"
    return ValidationStrategyRunFacts(
        instrument=cast(Literal["SPY", "QQQ", "IWM"], symbol),
        exchange=cast(Literal["ARCX", "XNAS"], exchange),
        role=role,
        confirmation_bars=2 if selected else 1,
        parameter_hash=(
            SELECTED_PARAMETER_HASH if selected else COMPARATOR_PARAMETER_HASH
        ),
        runtime_parameter_hash=SHA,
        input_hash=SHA,
        result_hash=SHA,
        metrics_hash=SHA,
        mechanism=mechanism or _mechanism(),
        economic=_economic(return_=return_),
    )


def _evaluation_values(*, supported: int = 3) -> dict[str, object]:
    protocol, seal, authorization = _authority()
    selected = tuple(
        _run(
            symbol,
            exchange,
            "SELECTED_CANDIDATE",
            mechanism=_mechanism(transitions=8 if index < supported else 11),
        )
        for index, (symbol, exchange) in enumerate(INSTRUMENTS)
    )
    comparator = tuple(
        _run(
            symbol,
            exchange,
            "FIXED_BASELINE_COMPARATOR",
            mechanism=_mechanism(transitions=10),
        )
        for symbol, exchange in INSTRUMENTS
    )
    support = tuple(
        compare_validation_runs(selected=left, comparator=right)
        for left, right in zip(selected, comparator, strict=True)
    )
    benchmarks = tuple(
        ValidationBenchmarkRunFacts(
            instrument=cast(Literal["SPY", "QQQ", "IWM"], symbol),
            exchange=cast(Literal["ARCX", "XNAS"], exchange),
            runtime_parameter_hash=SHA,
            input_hash=SHA,
            result_hash=SHA,
            metrics_hash=SHA,
            economic=_economic(),
        )
        for symbol, exchange in INSTRUMENTS
    )
    count = sum(item.supported for item in support)
    return {
        "hypothesis_hash": protocol.hypothesis_hash,
        "development_protocol_hash": protocol.development_protocol_hash,
        "development_evaluation_hash": protocol.development_evaluation_hash,
        "validation_protocol_hash": protocol.protocol_hash,
        "validation_seal_hash": seal.seal_hash,
        "authorization_hash": authorization.authorization_hash,
        "foundation_binding_hash": protocol.foundation_binding_hash,
        "validation_snapshot_hash": protocol.validation_snapshot_hash,
        "strategy_version_id": protocol.strategy_version_id,
        "selected_parameter_hash": protocol.selected_parameter_hash,
        "comparator_parameter_hash": protocol.comparator_parameter_hash,
        "candidate_3_parameter_hash": protocol.candidate_3_parameter_hash,
        "universe": protocol.universe,
        "evaluation_start": datetime(2018, 1, 1, tzinfo=UTC),
        "evaluation_end": datetime(2022, 1, 1, tzinfo=UTC),
        "formal_selected_runs": selected,
        "formal_comparator_runs": comparator,
        "formal_benchmark_runs": benchmarks,
        "instrument_support": support,
        "supported_count": count,
        "final_mechanism_decision": (
            "MECHANISM_CONFIRMED" if count >= 2 else "MECHANISM_NOT_CONFIRMED"
        ),
        "economic_evidence_state": "DESCRIPTIVE_ONLY",
        "candidate_3_formal_runs": 0,
        "candidate_3_replay_runs": 0,
        "validation_observation_state": (
            "OBSERVED_FOR_SIGNAL_PERSISTENCE_VALIDATION"
        ),
        "logical_validation_observations": 1,
        "provider_calls": 0,
        "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
        "year_2027_metadata_count": 0,
        "code_provenance": "git:test",
    }


def test_authorization_hash_is_deterministic_and_excludes_random_fields() -> None:
    protocol = _protocol()
    seal = ValidationProtocolSeal.create(protocol, sealed_at=NOW)
    first = ValidationExecutionAuthorization.create(
        protocol, seal, created_at=NOW, code_provenance="git:test"
    )
    second = ValidationExecutionAuthorization.create(
        protocol,
        seal,
        created_at=NOW + timedelta(minutes=1),
        code_provenance="git:test",
    )
    assert first.authorization_id != second.authorization_id
    assert first.authorization_hash == second.authorization_hash


@pytest.mark.parametrize(
    "field",
    [
        "validation_protocol_hash",
        "validation_seal_hash",
        "validation_snapshot_hash",
        "selected_parameter_hash",
    ],
)
def test_wrong_authorization_identity_is_rejected(field: str) -> None:
    protocol, seal, authorization = _authority()
    changed = authorization.model_copy(update={field: "0" * 64})
    with pytest.raises(ResearchProtocolError):
        SignalPersistenceValidationAccessGuard.require_validation_access(
            protocol=protocol,
            seal=seal,
            authorization=changed,
            snapshot_hash=VALIDATION_SNAPSHOT_HASH,
            range_=protocol.validation_range,
            confirmation_bars=2,
            role="SELECTED_VALIDATION",
            instrument=protocol.universe[0],
            access_source="SNAPSHOT_ONLY",
        )


def test_exact_protocol_and_seal_are_accepted_and_tampering_is_rejected() -> None:
    protocol, seal, authorization = _authority()
    SignalPersistenceValidationAccessGuard.require_validation_access(
        protocol=protocol,
        seal=seal,
        authorization=authorization,
        snapshot_hash=VALIDATION_SNAPSHOT_HASH,
        range_=protocol.validation_range,
        confirmation_bars=2,
        role="SELECTED_VALIDATION",
        instrument=protocol.universe[0],
        access_source="SNAPSHOT_ONLY",
    )
    wrong_protocol = protocol.model_copy(update={"protocol_hash": "0" * 64})
    with pytest.raises(ResearchProtocolError, match="differs"):
        SignalPersistenceValidationAccessGuard.require_validation_access(
            protocol=wrong_protocol,
            seal=seal,
            authorization=authorization,
            snapshot_hash=VALIDATION_SNAPSHOT_HASH,
            range_=protocol.validation_range,
            confirmation_bars=2,
            role="SELECTED_VALIDATION",
            instrument=protocol.universe[0],
            access_source="SNAPSHOT_ONLY",
        )
    wrong_seal = seal.model_copy(update={"seal_hash": "0" * 64})
    with pytest.raises(ResearchProtocolError, match="differs"):
        SignalPersistenceValidationAccessGuard.require_validation_access(
            protocol=protocol,
            seal=wrong_seal,
            authorization=authorization,
            snapshot_hash=VALIDATION_SNAPSHOT_HASH,
            range_=protocol.validation_range,
            confirmation_bars=2,
            role="SELECTED_VALIDATION",
            instrument=protocol.universe[0],
            access_source="SNAPSHOT_ONLY",
        )


def test_2027_and_modified_authorization_are_rejected() -> None:
    protocol, seal, authorization = _authority()
    year_2027 = ProtocolRange(
        start=datetime(2027, 1, 1, tzinfo=UTC).date(),
        end_exclusive=datetime(2028, 1, 1, tzinfo=UTC).date(),
    )
    with pytest.raises(ResearchProtocolError, match="range"):
        SignalPersistenceValidationAccessGuard.require_validation_access(
            protocol=protocol,
            seal=seal,
            authorization=authorization,
            snapshot_hash=VALIDATION_SNAPSHOT_HASH,
            range_=year_2027,
            confirmation_bars=2,
            role="SELECTED_VALIDATION",
            instrument=protocol.universe[0],
            access_source="SNAPSHOT_ONLY",
        )
    changed = authorization.model_copy(update={"year_2027_access": "ALLOWED"})
    with pytest.raises(ResearchProtocolError, match="authorization"):
        SignalPersistenceValidationAccessGuard.require_validation_access(
            protocol=protocol,
            seal=seal,
            authorization=changed,
            snapshot_hash=VALIDATION_SNAPSHOT_HASH,
            range_=protocol.validation_range,
            confirmation_bars=2,
            role="SELECTED_VALIDATION",
            instrument=protocol.universe[0],
            access_source="SNAPSHOT_ONLY",
        )


def test_comparator_is_allowed_only_in_comparator_role() -> None:
    protocol, seal, authorization = _authority()
    SignalPersistenceValidationAccessGuard.require_validation_access(
        protocol=protocol,
        seal=seal,
        authorization=authorization,
        snapshot_hash=protocol.validation_snapshot_hash,
        range_=protocol.validation_range,
        confirmation_bars=1,
        role="FIXED_BASELINE_COMPARATOR",
        instrument=protocol.universe[0],
        access_source="SNAPSHOT_ONLY",
    )
    with pytest.raises(ResearchProtocolError, match="role"):
        SignalPersistenceValidationAccessGuard.require_validation_access(
            protocol=protocol,
            seal=seal,
            authorization=authorization,
            snapshot_hash=protocol.validation_snapshot_hash,
            range_=protocol.validation_range,
            confirmation_bars=1,
            role="SELECTED_VALIDATION",
            instrument=protocol.universe[0],
            access_source="SNAPSHOT_ONLY",
        )


def test_provider_wrong_range_universe_and_candidate_3_are_rejected() -> None:
    protocol, seal, authorization = _authority()

    def require(
        *,
        access_source: str = "SNAPSHOT_ONLY",
        range_: ProtocolRange = protocol.validation_range,
        instrument: ValidationInstrument = protocol.universe[0],
        confirmation_bars: int = 2,
    ) -> None:
        SignalPersistenceValidationAccessGuard.require_validation_access(
            protocol=protocol,
            seal=seal,
            authorization=authorization,
            snapshot_hash=protocol.validation_snapshot_hash,
            range_=range_,
            confirmation_bars=confirmation_bars,
            role="SELECTED_VALIDATION",
            instrument=instrument,
            access_source=access_source,
        )

    with pytest.raises(ResearchProtocolError, match="Provider"):
        require(access_source="PROVIDER")
    with pytest.raises(ResearchProtocolError, match="range"):
        require(range_=protocol.technical_context_range)
    wrong = ValidationInstrument(symbol="SPY", exchange="XNAS")
    with pytest.raises(ResearchProtocolError, match="universe"):
        require(instrument=wrong)
    with pytest.raises(ResearchProtocolError, match="Candidate 3"):
        require(confirmation_bars=3)


@pytest.mark.parametrize(
    ("supported", "decision"),
    [
        (3, "MECHANISM_CONFIRMED"),
        (2, "MECHANISM_CONFIRMED"),
        (1, "MECHANISM_NOT_CONFIRMED"),
        (0, "MECHANISM_NOT_CONFIRMED"),
    ],
)
def test_exact_cross_instrument_decisions(supported: int, decision: str) -> None:
    evaluation = finalize_validation_evaluation(
        _evaluation_values(supported=supported)
    )
    assert evaluation.supported_count == supported
    assert evaluation.final_mechanism_decision == decision


def test_equality_is_supported_at_full_precision() -> None:
    selected = _run("SPY", "ARCX", "SELECTED_CANDIDATE")
    comparator = _run("SPY", "ARCX", "FIXED_BASELINE_COMPARATOR")
    assert compare_validation_runs(
        selected=selected, comparator=comparator
    ).supported


def test_economic_results_cannot_rescue_or_negate_mechanism() -> None:
    bad_mechanism = _run(
        "SPY",
        "ARCX",
        "SELECTED_CANDIDATE",
        mechanism=_mechanism(transitions=11),
        return_="9",
    )
    baseline = _run(
        "SPY", "ARCX", "FIXED_BASELINE_COMPARATOR", return_="-0.9"
    )
    assert not compare_validation_runs(
        selected=bad_mechanism, comparator=baseline
    ).supported
    good_mechanism = _run(
        "SPY", "ARCX", "SELECTED_CANDIDATE", return_="-0.9"
    )
    rich_baseline = _run(
        "SPY", "ARCX", "FIXED_BASELINE_COMPARATOR", return_="9"
    )
    assert compare_validation_runs(
        selected=good_mechanism, comparator=rich_baseline
    ).supported


def test_evaluation_hash_is_deterministic_and_random_id_excluded() -> None:
    first = finalize_validation_evaluation(_evaluation_values())
    second = finalize_validation_evaluation(_evaluation_values())
    assert first.evaluation_id == second.evaluation_id
    assert first.evaluation_hash == second.evaluation_hash
    assert "created_at" not in first.model_dump(mode="json")


def test_evaluation_rejects_candidate_3_and_historical_hash_change() -> None:
    values = _evaluation_values()
    values["candidate_3_formal_runs"] = 1
    with pytest.raises(ValidationError):
        finalize_validation_evaluation(values)
    changed = _evaluation_values()
    changed["development_evaluation_hash"] = "0" * 64
    with pytest.raises(ValidationError, match="identity"):
        finalize_validation_evaluation(changed)


def test_artifact_reload_tamper_replay_and_one_observation(tmp_path: Path) -> None:
    protocol, seal, authorization = _authority()
    evaluation = finalize_validation_evaluation(_evaluation_values())
    attempt = ValidationEvaluationAttempt(
        started_at=NOW,
        authorization_hash=authorization.authorization_hash,
        validation_protocol_hash=protocol.protocol_hash,
        validation_seal_hash=seal.seal_hash,
        validation_snapshot_hash=protocol.validation_snapshot_hash,
        state="VALIDATION_EVALUATION_ATTEMPTED",
        fail_closed_observation_rule=(
            "must never revert to unopened after possible first Bar consumption"
        ),
    )
    observation = ValidationObservationRecord.create(evaluation, observed_at=NOW)
    replay = finalize_validation_replay(
        {
            "formal_evaluation_hash": evaluation.evaluation_hash,
            "replayed_evaluation_hash": evaluation.evaluation_hash,
            "replay_selected_runs": evaluation.formal_selected_runs,
            "replay_comparator_runs": evaluation.formal_comparator_runs,
            "replay_benchmark_runs": evaluation.formal_benchmark_runs,
            "instrument_support": evaluation.instrument_support,
            "final_mechanism_decision": evaluation.final_mechanism_decision,
            "logical_observation_delta": 0,
            "candidate_3_runs": 0,
        }
    )
    store = SignalPersistenceValidationExecutionStore(tmp_path)
    store.write_authorization(authorization)
    store.write_attempt(attempt)
    store.write_evaluation(evaluation)
    store.write_observation(observation)
    store.write_replay(replay)
    assert store.is_complete()
    assert store.load_evaluation() == evaluation
    assert store.load_replay() == replay
    assert store.observation_count() == 1
    store.evaluation_path.write_text(
        store.evaluation_path.read_text().replace(
            '"supported_count": 3', '"supported_count": 1'
        )
    )
    with pytest.raises(ResearchProtocolError, match="integrity"):
        store.load_evaluation()
