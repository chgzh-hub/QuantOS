"""Real PostgreSQL and filesystem tests for M0-19 backtest results."""

import asyncio
from collections.abc import Sequence
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pyarrow.parquet as pq  # type: ignore[import-untyped]
import pytest
from sqlalchemy import func, select

from quantos.backtest import BacktestContext, BacktestEngine, BacktestExecution
from quantos.backtest.analytics import PerformanceAnalyzer, build_equity_curve
from quantos.backtest.artifacts import BacktestArtifactStore
from quantos.backtest.exceptions import (
    BacktestArtifactConflictError,
    BacktestArtifactError,
    BacktestArtifactIntegrityError,
    BacktestDeterminismError,
    BacktestPersistenceConflictError,
)
from quantos.backtest.hashing import compute_backtest_config_hash
from quantos.backtest.models import BacktestRunInput
from quantos.backtest.performance_models import (
    BacktestArtifactMetadata,
    BacktestArtifactType,
    BacktestReproducibilityStatus,
    PersistedBacktestRun,
)
from quantos.backtest.persistence import (
    BacktestQueryService,
    BacktestResultService,
    SQLAlchemyBacktestArtifactRepository,
    SQLAlchemyBacktestMetricsRepository,
    SQLAlchemyBacktestPersistenceUnitOfWork,
    SQLAlchemyBacktestRunRepository,
)
from quantos.config import Settings
from quantos.core.enums import (
    BacktestRunStatus,
    OrderIntentType,
    OrderType,
    Side,
)
from quantos.core.models import Bar, OrderIntent, Strategy, StrategyVersion
from quantos.db import create_database_resources
from quantos.persistence.models import (
    BacktestArtifactORM,
    BacktestMetricsORM,
    BacktestRunORM,
)
from quantos.persistence.repositories import (
    SQLAlchemyStrategyRepository,
    SQLAlchemyStrategyVersionRepository,
)
from tests.unit.backtest.helpers import (
    FIRST_BAR_TIME,
    SECOND_BAR_TIME,
    START,
    FailingStrategy,
    NoOpStrategy,
    create_snapshot_fixture,
    make_config,
    make_run_input,
    make_strategy_version,
)
from tests.unit.backtest.test_engine_execution import bar

PRODUCTION_FACT_TABLES = (
    "signals",
    "order_intents",
    "risk_decisions",
    "orders",
    "trades",
    "positions",
    "portfolio_snapshots",
)


class BuyThenSellStrategy(NoOpStrategy):
    """Synthetic test-only lifecycle; it is not a production strategy."""

    def __init__(self, version: StrategyVersion) -> None:
        self._version = version
        self._seen = 0

    async def on_bar(self, context: BacktestContext, item: Bar) -> None:
        self._seen += 1
        if self._seen not in {1, 2}:
            return
        assert context.current_time is not None
        context.emit_order_intent(
            OrderIntent(
                strategy_id=str(self._version.strategy_id),
                symbol=item.symbol,
                side=Side.BUY if self._seen == 1 else Side.SELL,
                order_type=OrderType.MARKET,
                intent_type=OrderIntentType.QUANTITY,
                quantity=Decimal("1"),
                created_at=context.current_time,
            )
        )


def unique_version() -> StrategyVersion:
    return make_strategy_version().model_copy(
        update={"strategy_id": uuid4(), "strategy_version_id": uuid4()}
    )


async def seed_strategy(settings: Settings, version: StrategyVersion) -> None:
    resources = create_database_resources(settings)
    try:
        await SQLAlchemyStrategyRepository(resources.session_factory).add(
            Strategy(
                strategy_id=version.strategy_id,
                strategy_code=f"m019_{uuid4().hex}",
                name="M0-19 Integration Strategy",
            )
        )
        await SQLAlchemyStrategyVersionRepository(resources.session_factory).add(
            version
        )
    finally:
        await resources.engine.dispose()


async def table_counts(
    settings: Settings, table_names: Sequence[str]
) -> dict[str, int]:
    resources = create_database_resources(settings)
    models = {
        "signals": __import__(
            "quantos.persistence.models", fromlist=["SignalORM"]
        ).SignalORM,
        "order_intents": __import__(
            "quantos.persistence.models", fromlist=["OrderIntentORM"]
        ).OrderIntentORM,
        "risk_decisions": __import__(
            "quantos.persistence.models", fromlist=["RiskDecisionORM"]
        ).RiskDecisionORM,
        "orders": __import__(
            "quantos.persistence.models", fromlist=["OrderORM"]
        ).OrderORM,
        "trades": __import__(
            "quantos.persistence.models", fromlist=["TradeORM"]
        ).TradeORM,
        "positions": __import__(
            "quantos.persistence.models", fromlist=["PositionORM"]
        ).PositionORM,
        "portfolio_snapshots": __import__(
            "quantos.persistence.models", fromlist=["PortfolioSnapshotORM"]
        ).PortfolioSnapshotORM,
    }
    try:
        async with resources.session_factory() as session:
            return {
                name: int(
                    await session.scalar(select(func.count()).select_from(models[name]))
                    or 0
                )
                for name in table_names
            }
    finally:
        await resources.engine.dispose()


def persisted_run(
    execution: BacktestExecution,
    run_input: BacktestRunInput,
    version: StrategyVersion,
) -> PersistedBacktestRun:
    result = execution.result
    return PersistedBacktestRun(
        run_id=result.run_id,
        strategy_id=version.strategy_id,
        strategy_version=version.version,
        strategy_version_id=version.strategy_version_id,
        strategy_spec_hash=run_input.strategy_spec_hash,
        strategy_code_hash=run_input.strategy_code_hash,
        git_commit=run_input.git_commit,
        input_hash_version=run_input.input_hash_version,
        runtime_id=run_input.runtime_id,
        runtime_version=run_input.runtime_version,
        runtime_parameter_hash=run_input.runtime_parameter_hash,
        execution_cost_version=execution.execution_cost_provenance.model_version,
        execution_cost_hash=(execution.execution_cost_provenance.execution_cost_hash),
        commission_model=execution.execution_cost_provenance.commission_model,
        commission_rate=execution.execution_cost_provenance.commission_rate,
        slippage_model=execution.execution_cost_provenance.slippage_model,
        slippage_bps=execution.execution_cost_provenance.slippage_bps,
        dataset_snapshot_id=run_input.dataset_snapshot_id,
        dataset_snapshot_hash=run_input.dataset_snapshot_hash,
        config_hash=compute_backtest_config_hash(run_input.config),
        input_hash=run_input.input_hash,
        result_hash=result.result_hash,
        status=result.status,
        started_at=result.started_at,
        finished_at=result.finished_at,
        processed_bars=result.processed_bars,
        trades_count=result.trades_count,
        total_commission=result.total_commission,
        total_slippage_cost=result.total_slippage_cost,
        total_execution_cost=result.total_execution_cost,
        error_code=result.error_code,
        safe_error_message=result.error_message,
    )


def standalone_run(
    version: StrategyVersion,
    *,
    run_id: UUID,
    input_hash: str,
    result_hash: str,
) -> PersistedBacktestRun:
    assert version.spec_hash is not None
    assert version.code_hash is not None
    assert version.git_commit is not None
    return PersistedBacktestRun(
        run_id=run_id,
        strategy_id=version.strategy_id,
        strategy_version=version.version,
        strategy_version_id=version.strategy_version_id,
        strategy_spec_hash=version.spec_hash,
        strategy_code_hash=version.code_hash,
        git_commit=version.git_commit,
        dataset_snapshot_id=uuid4(),
        dataset_snapshot_hash="4" * 64,
        config_hash="5" * 64,
        input_hash=input_hash,
        result_hash=result_hash,
        status=BacktestRunStatus.SUCCEEDED,
        started_at=START,
        finished_at=SECOND_BAR_TIME,
        processed_bars=1,
        trades_count=0,
    )


def test_end_to_end_persistence_and_deterministic_rerun(
    test_database_settings: Settings, tmp_path: Path
) -> None:
    async def scenario() -> None:
        version = unique_version()
        await seed_strategy(test_database_settings, version)
        third = SECOND_BAR_TIME + timedelta(hours=1)
        fixture = await create_snapshot_fixture(
            tmp_path / "snapshot",
            bars=(
                bar(FIRST_BAR_TIME, Decimal("100")),
                bar(SECOND_BAR_TIME, Decimal("110")),
                bar(third, Decimal("120")),
            ),
        )
        config = make_config(initial_cash=Decimal("1000"))
        resources = create_database_resources(test_database_settings)
        run_repository = SQLAlchemyBacktestRunRepository(resources.session_factory)
        metrics_repository = SQLAlchemyBacktestMetricsRepository(
            resources.session_factory
        )
        artifact_repository = SQLAlchemyBacktestArtifactRepository(
            resources.session_factory
        )
        artifact_store = BacktestArtifactStore(tmp_path / "artifacts")
        service = BacktestResultService(
            artifacts=artifact_store,
            unit_of_work=SQLAlchemyBacktestPersistenceUnitOfWork(
                resources.session_factory
            ),
        )
        query = BacktestQueryService(
            runs=run_repository,
            metrics=metrics_repository,
            artifacts=artifact_repository,
            artifact_store=artifact_store,
        )
        before = await table_counts(test_database_settings, PRODUCTION_FACT_TABLES)
        try:
            executions = []
            receipts = []
            inputs = []
            for _ in range(2):
                run_input = make_run_input(version, fixture.snapshot, config)
                execution = await BacktestEngine(fixture.provider).execute(
                    run_input=run_input,
                    snapshot=fixture.snapshot,
                    strategy_version=version,
                    strategy=BuyThenSellStrategy(version),
                )
                receipt = await service.persist(
                    execution=execution,
                    run_input=run_input,
                    strategy_version=version,
                )
                executions.append(execution)
                receipts.append(receipt)
                inputs.append(run_input)

            assert inputs[0].run_id != inputs[1].run_id
            assert inputs[0].input_hash == inputs[1].input_hash
            assert executions[0].result.result_hash == executions[1].result.result_hash
            assert receipts[0].metrics_hash == receipts[1].metrics_hash
            assert len(executions[0].trades) == 2
            assert len(executions[0].realized_pnl_events) == 1
            assert len(executions[0].equity_points) == 3

            stored_run = await query.get_run(receipts[0].run_id)
            stored_metrics = await query.get_metrics(receipts[0].run_id)
            stored_artifacts = await query.get_artifacts(receipts[0].run_id)
            assert stored_run is not None
            assert stored_run.input_hash == inputs[0].input_hash
            assert stored_metrics is not None
            assert stored_metrics.metrics_hash == receipts[0].metrics_hash
            assert len(stored_artifacts) == 2
            assert all(
                (tmp_path / "artifacts" / item.relative_path).is_file()
                for item in stored_artifacts
            )

            repeated = await query.list_runs_by_input_hash(inputs[0].input_hash)
            assert {item.run_id for item in repeated} == {
                inputs[0].run_id,
                inputs[1].run_id,
            }
            assert {
                item.run_id
                for item in await run_repository.list_by_strategy_version(
                    version.strategy_version_id
                )
            } >= {inputs[0].run_id, inputs[1].run_id}
            assert {
                item.run_id
                for item in await run_repository.list_by_snapshot(
                    fixture.snapshot.snapshot_id
                )
            } == {inputs[0].run_id, inputs[1].run_id}
            comparison = await query.verify_deterministic_rerun(
                inputs[0].run_id, inputs[1].run_id
            )
            assert comparison.reproducible is True

            with pytest.raises(BacktestPersistenceConflictError):
                await run_repository.add(stored_run)

            result_summary = next(
                item
                for item in stored_artifacts
                if item.artifact_type is BacktestArtifactType.RESULT_SUMMARY
            )
            result_path = tmp_path / "artifacts" / result_summary.relative_path
            result_path.write_bytes(result_path.read_bytes() + b"tampered")
            with pytest.raises(BacktestArtifactIntegrityError):
                await query.get_artifacts(receipts[0].run_id)
        finally:
            await resources.engine.dispose()

        after = await table_counts(test_database_settings, PRODUCTION_FACT_TABLES)
        assert after == before

    asyncio.run(scenario())


def test_failed_run_persists_only_safe_run_metadata(
    test_database_settings: Settings, tmp_path: Path
) -> None:
    async def scenario() -> None:
        version = unique_version()
        await seed_strategy(test_database_settings, version)
        fixture = await create_snapshot_fixture(tmp_path / "snapshot")
        run_input = make_run_input(version, fixture.snapshot, make_config())
        execution = await BacktestEngine(fixture.provider).execute(
            run_input=run_input,
            snapshot=fixture.snapshot,
            strategy_version=version,
            strategy=FailingStrategy("on_bar"),
        )
        resources = create_database_resources(test_database_settings)
        runs = SQLAlchemyBacktestRunRepository(resources.session_factory)
        metrics = SQLAlchemyBacktestMetricsRepository(resources.session_factory)
        artifacts = SQLAlchemyBacktestArtifactRepository(resources.session_factory)
        root = tmp_path / "artifacts"
        try:
            receipt = await BacktestResultService(
                artifacts=BacktestArtifactStore(root),
                unit_of_work=SQLAlchemyBacktestPersistenceUnitOfWork(
                    resources.session_factory
                ),
            ).persist(
                execution=execution,
                run_input=run_input,
                strategy_version=version,
            )
            stored = await runs.get(run_input.run_id)
            assert stored is not None
            assert stored.status is BacktestRunStatus.FAILED
            assert stored.result_hash is None
            assert stored.safe_error_message == "A strategy callback failed safely."
            assert "password" not in stored.safe_error_message
            assert receipt.metrics_hash is None
            assert await metrics.get_by_run(run_input.run_id) is None
            assert await artifacts.list_by_run(run_input.run_id) == []
            assert not (root / "backtests" / str(run_input.run_id)).exists()
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_database_transaction_rollback_removes_partial_run_and_metrics(
    test_database_settings: Settings, tmp_path: Path
) -> None:
    async def scenario() -> None:
        version = unique_version()
        await seed_strategy(test_database_settings, version)
        fixture = await create_snapshot_fixture(tmp_path / "snapshot")
        run_input = make_run_input(version, fixture.snapshot, make_config())
        execution = await BacktestEngine(fixture.provider).execute(
            run_input=run_input,
            snapshot=fixture.snapshot,
            strategy_version=version,
            strategy=NoOpStrategy(),
        )
        run = persisted_run(execution, run_input, version)
        equity_curve = build_equity_curve(
            run_id=run.run_id,
            points=execution.equity_points,
            initial_equity=run_input.config.initial_cash,
        )
        metrics = PerformanceAnalyzer().analyze(
            result=execution.result,
            curve=equity_curve,
            realized_pnl_events=execution.realized_pnl_events,
            trades=execution.trades,
            trading_sessions=execution.trading_sessions,
            exchanges=execution.exchanges,
        )
        duplicate_id = uuid4()
        artifacts = tuple(
            BacktestArtifactMetadata(
                artifact_id=duplicate_id,
                run_id=run.run_id,
                artifact_type=artifact_type,
                relative_path=f"backtests/{run.run_id}/{name}",
                content_hash="a" * 64,
                schema_version=1,
                record_count=1,
            )
            for artifact_type, name in (
                (BacktestArtifactType.EQUITY_CURVE, "equity_curve.parquet"),
                (BacktestArtifactType.RESULT_SUMMARY, "result.json"),
            )
        )
        resources = create_database_resources(test_database_settings)
        try:
            with pytest.raises(BacktestPersistenceConflictError):
                await SQLAlchemyBacktestPersistenceUnitOfWork(
                    resources.session_factory
                ).persist_success(run, metrics, artifacts)
            async with resources.session_factory() as session:
                assert await session.get(BacktestRunORM, run.run_id) is None
                assert await session.get(BacktestMetricsORM, run.run_id) is None
                count = await session.scalar(
                    select(func.count())
                    .select_from(BacktestArtifactORM)
                    .where(BacktestArtifactORM.run_id == run.run_id)
                )
                assert count == 0
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_artifact_failure_prevents_db_write_and_db_failure_cleans_files(
    test_database_settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def scenario() -> None:
        version = unique_version()
        await seed_strategy(test_database_settings, version)
        fixture = await create_snapshot_fixture(tmp_path / "snapshot")
        config = make_config()
        resources = create_database_resources(test_database_settings)
        runs = SQLAlchemyBacktestRunRepository(resources.session_factory)
        unit_of_work = SQLAlchemyBacktestPersistenceUnitOfWork(
            resources.session_factory
        )
        try:
            collision_input = make_run_input(version, fixture.snapshot, config)
            collision_execution = await BacktestEngine(fixture.provider).execute(
                run_input=collision_input,
                snapshot=fixture.snapshot,
                strategy_version=version,
                strategy=NoOpStrategy(),
            )
            collision_root = tmp_path / "collision"
            collision_directory = (
                collision_root / "backtests" / str(collision_input.run_id)
            )
            collision_directory.mkdir(parents=True)
            with pytest.raises(BacktestArtifactConflictError):
                await BacktestResultService(
                    artifacts=BacktestArtifactStore(collision_root),
                    unit_of_work=unit_of_work,
                ).persist(
                    execution=collision_execution,
                    run_input=collision_input,
                    strategy_version=version,
                )
            assert await runs.get(collision_input.run_id) is None

            write_failure_input = make_run_input(version, fixture.snapshot, config)
            write_failure_execution = await BacktestEngine(fixture.provider).execute(
                run_input=write_failure_input,
                snapshot=fixture.snapshot,
                strategy_version=version,
                strategy=NoOpStrategy(),
            )

            def fail_parquet_write(*args: object, **kwargs: object) -> None:
                raise OSError("controlled artifact write failure")

            with monkeypatch.context() as scoped:
                scoped.setattr(pq, "write_table", fail_parquet_write)
                with pytest.raises(BacktestArtifactError):
                    await BacktestResultService(
                        artifacts=BacktestArtifactStore(tmp_path / "write-failure"),
                        unit_of_work=unit_of_work,
                    ).persist(
                        execution=write_failure_execution,
                        run_input=write_failure_input,
                        strategy_version=version,
                    )
            assert await runs.get(write_failure_input.run_id) is None
            assert not (
                tmp_path
                / "write-failure"
                / ".backtest-staging"
                / str(write_failure_input.run_id)
            ).exists()

            db_failure_input = make_run_input(version, fixture.snapshot, config)
            db_failure_execution = await BacktestEngine(fixture.provider).execute(
                run_input=db_failure_input,
                snapshot=fixture.snapshot,
                strategy_version=version,
                strategy=NoOpStrategy(),
            )
            await runs.add(
                persisted_run(db_failure_execution, db_failure_input, version)
            )
            artifact_root = tmp_path / "db-failure"
            with pytest.raises(BacktestPersistenceConflictError):
                await BacktestResultService(
                    artifacts=BacktestArtifactStore(artifact_root),
                    unit_of_work=unit_of_work,
                ).persist(
                    execution=db_failure_execution,
                    run_input=db_failure_input,
                    strategy_version=version,
                )
            assert not (
                artifact_root / "backtests" / str(db_failure_input.run_id)
            ).exists()
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())


def test_determinism_violation_and_foreign_key_fail_closed(
    test_database_settings: Settings, tmp_path: Path
) -> None:
    async def scenario() -> None:
        version = unique_version()
        await seed_strategy(test_database_settings, version)
        resources = create_database_resources(test_database_settings)
        runs = SQLAlchemyBacktestRunRepository(resources.session_factory)
        metrics = SQLAlchemyBacktestMetricsRepository(resources.session_factory)
        artifacts = SQLAlchemyBacktestArtifactRepository(resources.session_factory)
        query = BacktestQueryService(
            runs=runs,
            metrics=metrics,
            artifacts=artifacts,
            artifact_store=BacktestArtifactStore(tmp_path),
        )
        first_id = uuid4()
        second_id = uuid4()
        try:
            await runs.add(
                standalone_run(
                    version,
                    run_id=first_id,
                    input_hash="8" * 64,
                    result_hash="9" * 64,
                )
            )
            await runs.add(
                standalone_run(
                    version,
                    run_id=second_id,
                    input_hash="8" * 64,
                    result_hash="a" * 64,
                )
            )
            comparison = await query.compare_runs(first_id, second_id)
            assert comparison.status is (
                BacktestReproducibilityStatus.SAME_INPUT_DIFFERENT_RESULT
            )
            assert comparison.reproducible is False
            with pytest.raises(BacktestDeterminismError):
                await query.verify_deterministic_rerun(first_id, second_id)

            missing_version = version.model_copy(
                update={"strategy_version_id": uuid4()}
            )
            with pytest.raises(BacktestPersistenceConflictError):
                await runs.add(
                    standalone_run(
                        missing_version,
                        run_id=uuid4(),
                        input_hash="b" * 64,
                        result_hash="c" * 64,
                    )
                )
        finally:
            await resources.engine.dispose()

    asyncio.run(scenario())
