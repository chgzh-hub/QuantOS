"""M1-14 exact authorization, seal, result, lifecycle, and tamper contracts."""

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.holdout_dataset_models import (
    BoundHoldoutDataset,
    HoldoutDatasetQualification,
)
from quantos.research.holdout_execution_artifacts import (
    StrictHoldoutExecutionArtifactStore,
)
from quantos.research.holdout_execution_models import (
    BoundHoldoutExecutionAuthorization,
    CapitalAllocationFacts,
    HoldoutEvaluationAttempt,
    HoldoutEvaluationCompletion,
    HoldoutEvaluationLifecycle,
    HoldoutExecutionRound,
    StrictHoldoutEvaluationResult,
    StrictHoldoutExecutionSeal,
    StrictHoldoutObservationRecord,
    StrictHoldoutRunFacts,
    compare_holdout_runs,
)
from quantos.research.holdout_models import StrictHoldoutResearchProtocol
from tests.unit.research.test_holdout_dataset import qualification
from tests.unit.research.test_holdout_protocol import protocol

UTC = timezone.utc


def identities() -> tuple[
    StrictHoldoutResearchProtocol,
    HoldoutDatasetQualification,
    BoundHoldoutDataset,
    BoundHoldoutExecutionAuthorization,
]:
    locked_protocol = protocol()
    qualified = qualification(protocol_hash=locked_protocol.protocol_hash)
    binding = BoundHoldoutDataset.create(
        qualification=qualified,
        created_at=datetime(2026, 1, 2, tzinfo=UTC),
        created_by="test-suite",
    )
    authorization = BoundHoldoutExecutionAuthorization.create(
        protocol=locked_protocol,
        qualification=qualified,
        binding=binding,
        created_at=datetime(2026, 1, 3, tzinfo=UTC),
    )
    return locked_protocol, qualified, binding, authorization


def seal() -> tuple[
    StrictHoldoutResearchProtocol,
    HoldoutDatasetQualification,
    BoundHoldoutDataset,
    BoundHoldoutExecutionAuthorization,
    StrictHoldoutExecutionSeal,
]:
    locked_protocol, qualified, binding, authorization = identities()
    value = StrictHoldoutExecutionSeal.create(
        protocol=locked_protocol,
        qualification=qualified,
        binding=binding,
        authorization=authorization,
        sealed_at=datetime(2026, 1, 3, tzinfo=UTC),
    )
    return locked_protocol, qualified, binding, authorization, value


def run_facts(
    *, run_id: UUID | None = None, offset: Decimal = Decimal("0")
) -> StrictHoldoutRunFacts:
    return StrictHoldoutRunFacts(
        run_id=run_id or uuid4(),
        started_at=datetime(2026, 1, 4, tzinfo=UTC),
        finished_at=datetime(2026, 1, 5, tzinfo=UTC),
        input_hash=("1" if offset == 0 else "2") * 64,
        result_hash=("3" if offset == 0 else "4") * 64,
        metrics_hash=("5" if offset == 0 else "6") * 64,
        processed_bars=250,
        trades=1,
        ending_equity=Decimal("10100") + offset,
        total_return=Decimal("0.01") + offset / Decimal("10000"),
        annualized_return=Decimal("0.01") + offset / Decimal("10000"),
        max_drawdown=Decimal("-0.02"),
        annualized_volatility=Decimal("0.10"),
        sharpe_ratio=Decimal("0.1"),
        turnover=Decimal("0.99"),
        total_commission=Decimal("5"),
        total_slippage_cost=Decimal("5"),
        total_execution_cost=Decimal("10"),
        dividend_income=Decimal("50"),
        corporate_action_schedule_count=4,
        corporate_actions_applied=4,
        dividends_applied=4,
        splits_applied=0,
        realized_pnl=Decimal("0"),
        unrealized_pnl=Decimal("50") + offset,
        initial_cash=Decimal("10000"),
        ending_cash=Decimal("100"),
        market_value=Decimal("10000") + offset,
        capital_allocation=CapitalAllocationFacts(
            initial_allocation_target=Decimal("1"),
            first_sized_quantity=Decimal("10"),
            first_execution_notional=Decimal("9900"),
            post_entry_cash=Decimal("90"),
            deployed_capital_ratio=Decimal("0.99"),
            minimum_cash=Decimal("90"),
            lot_size=Decimal("1"),
        ),
    )


def test_authorization_is_exact_scoped_and_deterministic() -> None:
    locked_protocol, qualified, binding, first = identities()
    second = BoundHoldoutExecutionAuthorization.create(
        protocol=locked_protocol,
        qualification=qualified,
        binding=binding,
        created_at=datetime(2026, 2, 3, tzinfo=UTC),
    )

    assert first.authorization_id != second.authorization_id
    assert first.authorization_hash == second.authorization_hash
    first.require_exact_binding(locked_protocol, qualified, binding)


@pytest.mark.parametrize(
    "field",
    [
        "protocol_hash",
        "bound_dataset_hash",
        "qualification_hash",
        "snapshot_hash",
    ],
)
def test_authorization_cannot_be_reused_for_another_identity(field: str) -> None:
    locked_protocol, qualified, binding, authorization = identities()
    tampered = authorization.model_copy(update={field: "f" * 64})

    with pytest.raises(ValueError, match="exact frozen binding"):
        tampered.require_exact_binding(locked_protocol, qualified, binding)


def test_authorization_rejects_another_range_and_symbol() -> None:
    locked_protocol, qualified, binding, authorization = identities()
    wrong_range = authorization.model_copy(
        update={"evaluation_end": datetime(2025, 12, 31, tzinfo=UTC)}
    )
    wrong_symbol = authorization.model_copy(update={"symbol": "QQQ"})

    for candidate in (wrong_range, wrong_symbol):
        with pytest.raises(ValueError, match="exact frozen binding"):
            candidate.require_exact_binding(locked_protocol, qualified, binding)


def test_seal_is_deterministic_and_detects_behavior_drift() -> None:
    locked_protocol, qualified, binding, authorization, first = seal()
    second = StrictHoldoutExecutionSeal.create(
        protocol=locked_protocol,
        qualification=qualified,
        binding=binding,
        authorization=authorization,
        sealed_at=datetime(2026, 2, 3, tzinfo=UTC),
    )
    drifted = locked_protocol.model_copy(update={"execution_cost_hash": "e" * 64})

    assert first.seal_hash == second.seal_hash
    with pytest.raises(ValueError):
        first.require_current(drifted, qualified, binding, authorization)


def test_formal_and_replay_have_same_economic_hash_with_distinct_ids() -> None:
    *_, execution_seal = seal()
    benchmark_one = run_facts()
    strategy_one = run_facts(offset=Decimal("20"))
    benchmark_two = benchmark_one.model_copy(update={"run_id": uuid4()})
    strategy_two = strategy_one.model_copy(update={"run_id": uuid4()})
    formal = StrictHoldoutEvaluationResult.create(
        round_type=HoldoutExecutionRound.FORMAL_HOLDOUT_EXECUTION,
        created_at=datetime(2026, 1, 6, tzinfo=UTC),
        seal=execution_seal,
        benchmark=benchmark_one,
        strategy=strategy_one,
        comparison=compare_holdout_runs(strategy_one, benchmark_one),
    )
    replay = StrictHoldoutEvaluationResult.create(
        round_type=HoldoutExecutionRound.DETERMINISTIC_REPLAY,
        created_at=datetime(2026, 1, 7, tzinfo=UTC),
        seal=execution_seal,
        benchmark=benchmark_two,
        strategy=strategy_two,
        comparison=compare_holdout_runs(strategy_two, benchmark_two),
    )

    assert formal.result_id != replay.result_id
    assert formal.result_hash == replay.result_hash


def test_artifact_lifecycle_is_exactly_once_and_tamper_evident(tmp_path: Path) -> None:
    *_, authorization, execution_seal = seal()
    benchmark = run_facts()
    strategy = run_facts(offset=Decimal("20"))
    result = StrictHoldoutEvaluationResult.create(
        round_type=HoldoutExecutionRound.FORMAL_HOLDOUT_EXECUTION,
        created_at=datetime(2026, 1, 6, tzinfo=UTC),
        seal=execution_seal,
        benchmark=benchmark,
        strategy=strategy,
        comparison=compare_holdout_runs(strategy, benchmark),
    )
    attempt = HoldoutEvaluationAttempt.create(
        authorization_hash=authorization.authorization_hash,
        seal_hash=execution_seal.seal_hash,
        started_at=datetime(2026, 1, 3, tzinfo=UTC),
    )
    observation = StrictHoldoutObservationRecord.create(
        result=result,
        seal=execution_seal,
        observed_at=datetime(2026, 1, 6, tzinfo=UTC),
    )
    completion = HoldoutEvaluationCompletion.create(
        attempt=attempt,
        result=result,
        observation=observation,
        completed_at=datetime(2026, 1, 6, tzinfo=UTC),
    )
    store = StrictHoldoutExecutionArtifactStore(tmp_path)
    store.write_authorization(authorization)
    store.write_seal(execution_seal)
    store.write_attempt(attempt)

    assert (
        store.lifecycle_state()
        is HoldoutEvaluationLifecycle.EVALUATION_ATTEMPTED_INCOMPLETE
    )
    store.write_formal_result(result)
    store.write_observation(observation)
    store.write_completion(completion)
    assert store.lifecycle_state() is HoldoutEvaluationLifecycle.EVALUATED
    assert store.observation_count() == 1

    store.seal_path.write_text("{}", encoding="utf-8")
    with pytest.raises(ResearchProtocolError, match="integrity"):
        store.load_seal()


def test_negative_cash_and_broken_conservation_fail_closed() -> None:
    with pytest.raises(ValidationError):
        CapitalAllocationFacts(
            initial_allocation_target=Decimal("1"),
            first_sized_quantity=Decimal("1"),
            first_execution_notional=Decimal("1"),
            post_entry_cash=Decimal("-1"),
            deployed_capital_ratio=Decimal("1"),
            minimum_cash=Decimal("0"),
            lot_size=Decimal("1"),
        )
    with pytest.raises(ValidationError, match="Portfolio conservation"):
        run_facts().model_copy(update={"unrealized_pnl": Decimal("49")}).model_validate(
            run_facts().model_dump() | {"unrealized_pnl": Decimal("49")}
        )
