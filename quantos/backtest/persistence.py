"""Backtest-only repositories, transactional persistence, and query services."""

from abc import ABC, abstractmethod
from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.sql.elements import ColumnElement

from quantos.backtest.analytics import PerformanceAnalyzer, build_equity_curve
from quantos.backtest.artifacts import BacktestArtifactStore
from quantos.backtest.costs import ExecutionCostProvenance
from quantos.backtest.engine import BacktestExecution
from quantos.backtest.exceptions import (
    BacktestDeterminismError,
    BacktestPersistenceConflictError,
    BacktestPersistenceError,
)
from quantos.backtest.hashing import compute_backtest_config_hash
from quantos.backtest.models import BacktestRunInput
from quantos.backtest.performance_models import (
    BacktestArtifactMetadata,
    BacktestArtifactType,
    BacktestMetrics,
    BacktestReproducibilityResult,
    BacktestReproducibilityStatus,
    PersistedBacktestResult,
    PersistedBacktestRun,
)
from quantos.core.enums import BacktestRunStatus
from quantos.core.models import StrategyVersion
from quantos.core.time import utc_now
from quantos.db.session import session_scope
from quantos.persistence.models.backtest import (
    BacktestArtifactORM,
    BacktestMetricsORM,
    BacktestRunORM,
)


class BacktestRunRepository(ABC):
    @abstractmethod
    async def add(self, run: PersistedBacktestRun) -> PersistedBacktestRun: ...

    @abstractmethod
    async def get(self, run_id: UUID) -> PersistedBacktestRun | None: ...

    @abstractmethod
    async def list_by_input_hash(
        self, input_hash: str
    ) -> list[PersistedBacktestRun]: ...

    @abstractmethod
    async def list_by_strategy_version(
        self, strategy_version_id: UUID
    ) -> list[PersistedBacktestRun]: ...

    @abstractmethod
    async def list_by_snapshot(
        self, dataset_snapshot_id: UUID
    ) -> list[PersistedBacktestRun]: ...


class BacktestMetricsRepository(ABC):
    @abstractmethod
    async def add(self, metrics: BacktestMetrics) -> BacktestMetrics: ...

    @abstractmethod
    async def get_by_run(self, run_id: UUID) -> BacktestMetrics | None: ...


class BacktestArtifactRepository(ABC):
    @abstractmethod
    async def add_many(
        self, artifacts: Sequence[BacktestArtifactMetadata]
    ) -> tuple[BacktestArtifactMetadata, ...]: ...

    @abstractmethod
    async def list_by_run(self, run_id: UUID) -> list[BacktestArtifactMetadata]: ...


class _RepositoryBase:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory


class SQLAlchemyBacktestRunRepository(_RepositoryBase, BacktestRunRepository):
    async def add(self, run: PersistedBacktestRun) -> PersistedBacktestRun:
        try:
            async with session_scope(self._session_factory) as session:
                session.add(_run_to_orm(run))
                await session.flush()
        except IntegrityError:
            raise BacktestPersistenceConflictError(
                "Backtest run identity already exists."
            ) from None
        except SQLAlchemyError:
            raise BacktestPersistenceError("Backtest run write failed.") from None
        return run

    async def get(self, run_id: UUID) -> PersistedBacktestRun | None:
        try:
            async with session_scope(self._session_factory) as session:
                row = await session.get(BacktestRunORM, run_id)
                return None if row is None else _run_to_domain(row)
        except SQLAlchemyError:
            raise BacktestPersistenceError("Backtest run query failed.") from None

    async def list_by_input_hash(self, input_hash: str) -> list[PersistedBacktestRun]:
        return await self._list(BacktestRunORM.input_hash == input_hash)

    async def list_by_strategy_version(
        self, strategy_version_id: UUID
    ) -> list[PersistedBacktestRun]:
        return await self._list(
            BacktestRunORM.strategy_version_id == strategy_version_id
        )

    async def list_by_snapshot(
        self, dataset_snapshot_id: UUID
    ) -> list[PersistedBacktestRun]:
        return await self._list(
            BacktestRunORM.dataset_snapshot_id == dataset_snapshot_id
        )

    async def _list(self, criterion: ColumnElement[bool]) -> list[PersistedBacktestRun]:
        statement = (
            select(BacktestRunORM)
            .where(criterion)
            .order_by(BacktestRunORM.created_at.desc(), BacktestRunORM.run_id)
        )
        try:
            async with session_scope(self._session_factory) as session:
                rows = (await session.scalars(statement)).all()
                return [_run_to_domain(row) for row in rows]
        except SQLAlchemyError:
            raise BacktestPersistenceError("Backtest run query failed.") from None


class SQLAlchemyBacktestMetricsRepository(_RepositoryBase, BacktestMetricsRepository):
    async def add(self, metrics: BacktestMetrics) -> BacktestMetrics:
        try:
            async with session_scope(self._session_factory) as session:
                session.add(_metrics_to_orm(metrics))
                await session.flush()
        except IntegrityError:
            raise BacktestPersistenceConflictError(
                "Backtest metrics already exist or have no run."
            ) from None
        except SQLAlchemyError:
            raise BacktestPersistenceError("Backtest metrics write failed.") from None
        return metrics

    async def get_by_run(self, run_id: UUID) -> BacktestMetrics | None:
        try:
            async with session_scope(self._session_factory) as session:
                row = await session.get(BacktestMetricsORM, run_id)
                return None if row is None else _metrics_to_domain(row)
        except SQLAlchemyError:
            raise BacktestPersistenceError("Backtest metrics query failed.") from None


class SQLAlchemyBacktestArtifactRepository(_RepositoryBase, BacktestArtifactRepository):
    async def add_many(
        self, artifacts: Sequence[BacktestArtifactMetadata]
    ) -> tuple[BacktestArtifactMetadata, ...]:
        frozen = tuple(artifacts)
        try:
            async with session_scope(self._session_factory) as session:
                session.add_all(_artifact_to_orm(item) for item in frozen)
                await session.flush()
        except IntegrityError:
            raise BacktestPersistenceConflictError(
                "Backtest artifact metadata conflicts with an existing row."
            ) from None
        except SQLAlchemyError:
            raise BacktestPersistenceError("Backtest artifact write failed.") from None
        return frozen

    async def list_by_run(self, run_id: UUID) -> list[BacktestArtifactMetadata]:
        statement = (
            select(BacktestArtifactORM)
            .where(BacktestArtifactORM.run_id == run_id)
            .order_by(
                BacktestArtifactORM.artifact_type, BacktestArtifactORM.artifact_id
            )
        )
        try:
            async with session_scope(self._session_factory) as session:
                rows = (await session.scalars(statement)).all()
                return [_artifact_to_domain(row) for row in rows]
        except SQLAlchemyError:
            raise BacktestPersistenceError("Backtest artifact query failed.") from None


class BacktestPersistenceUnitOfWork(ABC):
    @abstractmethod
    async def persist_success(
        self,
        run: PersistedBacktestRun,
        metrics: BacktestMetrics,
        artifacts: Sequence[BacktestArtifactMetadata],
    ) -> None: ...

    @abstractmethod
    async def persist_failed(self, run: PersistedBacktestRun) -> None: ...


class SQLAlchemyBacktestPersistenceUnitOfWork(BacktestPersistenceUnitOfWork):
    """Commit run, metrics, and artifact metadata in one database transaction."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def persist_success(
        self,
        run: PersistedBacktestRun,
        metrics: BacktestMetrics,
        artifacts: Sequence[BacktestArtifactMetadata],
    ) -> None:
        frozen = tuple(artifacts)
        if run.status is not BacktestRunStatus.SUCCEEDED:
            raise BacktestPersistenceError(
                "Success transaction requires SUCCEEDED run."
            )
        if metrics.run_id != run.run_id or any(
            artifact.run_id != run.run_id for artifact in frozen
        ):
            raise BacktestPersistenceError("Backtest persistence identities differ.")
        if len(frozen) != 2:
            raise BacktestPersistenceError(
                "Successful run requires exactly two artifacts."
            )
        try:
            async with session_scope(self._session_factory) as session:
                session.add(_run_to_orm(run))
                await session.flush()
                session.add(_metrics_to_orm(metrics))
                session.add_all(_artifact_to_orm(item) for item in frozen)
                await session.flush()
        except IntegrityError:
            raise BacktestPersistenceConflictError(
                "Backtest result transaction conflicts with existing metadata."
            ) from None
        except SQLAlchemyError:
            raise BacktestPersistenceError(
                "Backtest result transaction failed."
            ) from None

    async def persist_failed(self, run: PersistedBacktestRun) -> None:
        if run.status is not BacktestRunStatus.FAILED:
            raise BacktestPersistenceError("Failed transaction requires FAILED run.")
        try:
            async with session_scope(self._session_factory) as session:
                session.add(_run_to_orm(run))
                await session.flush()
        except IntegrityError:
            raise BacktestPersistenceConflictError(
                "Backtest run identity already exists."
            ) from None
        except SQLAlchemyError:
            raise BacktestPersistenceError("Failed run transaction failed.") from None


class BacktestResultService:
    """Persist completed engine facts without injecting SQL into the engine."""

    def __init__(
        self,
        *,
        artifacts: BacktestArtifactStore,
        unit_of_work: BacktestPersistenceUnitOfWork,
        analyzer: PerformanceAnalyzer | None = None,
    ) -> None:
        self._artifacts = artifacts
        self._unit_of_work = unit_of_work
        self._analyzer = analyzer or PerformanceAnalyzer()

    async def persist(
        self,
        *,
        execution: BacktestExecution,
        run_input: BacktestRunInput,
        strategy_version: StrategyVersion,
    ) -> PersistedBacktestResult:
        run = _build_run_record(execution, run_input, strategy_version)
        if run.status is BacktestRunStatus.FAILED:
            await self._unit_of_work.persist_failed(run)
            return PersistedBacktestResult(
                run_id=run.run_id,
                input_hash=run.input_hash,
                result_hash=None,
                metrics_hash=None,
                artifact_ids=(),
            )
        curve = build_equity_curve(
            run_id=run.run_id,
            points=execution.equity_points,
            initial_equity=run_input.config.initial_cash,
        )
        metrics = self._analyzer.analyze(
            result=execution.result,
            curve=curve,
            realized_pnl_events=execution.realized_pnl_events,
            trades=execution.trades,
            trading_sessions=execution.trading_sessions,
            exchanges=execution.exchanges,
        )
        bundle = self._artifacts.write_success(
            run=run,
            metrics=metrics,
            curve=curve,
            execution_result=execution.result,
            corporate_action_events=execution.corporate_action_events,
            position_sizing_decisions=execution.position_sizing_decisions,
        )
        try:
            await self._unit_of_work.persist_success(run, metrics, bundle.metadata)
        except Exception:
            self._artifacts.cleanup_new_bundle(bundle)
            raise
        return PersistedBacktestResult(
            run_id=run.run_id,
            input_hash=run.input_hash,
            result_hash=run.result_hash,
            metrics_hash=metrics.metrics_hash,
            artifact_ids=tuple(item.artifact_id for item in bundle.metadata),
        )


class BacktestQueryService:
    """Read persisted research metadata and validate every referenced artifact."""

    def __init__(
        self,
        *,
        runs: BacktestRunRepository,
        metrics: BacktestMetricsRepository,
        artifacts: BacktestArtifactRepository,
        artifact_store: BacktestArtifactStore,
    ) -> None:
        self._runs = runs
        self._metrics = metrics
        self._artifacts = artifacts
        self._artifact_store = artifact_store

    async def get_run(self, run_id: UUID) -> PersistedBacktestRun | None:
        return await self._runs.get(run_id)

    async def get_metrics(self, run_id: UUID) -> BacktestMetrics | None:
        return await self._metrics.get_by_run(run_id)

    async def get_artifacts(self, run_id: UUID) -> list[BacktestArtifactMetadata]:
        found = await self._artifacts.list_by_run(run_id)
        for metadata in found:
            self._artifact_store.validate(metadata)
        return found

    async def list_runs_by_input_hash(
        self, input_hash: str
    ) -> list[PersistedBacktestRun]:
        return await self._runs.list_by_input_hash(input_hash)

    async def compare_runs(
        self, run_a_id: UUID, run_b_id: UUID
    ) -> BacktestReproducibilityResult:
        run_a = await self._runs.get(run_a_id)
        run_b = await self._runs.get(run_b_id)
        if run_a is None or run_b is None:
            raise BacktestPersistenceError("A requested Backtest run was not found.")
        if run_a.input_hash != run_b.input_hash:
            status = BacktestReproducibilityStatus.DIFFERENT_INPUT
            reproducible = False
        else:
            metrics_a = await self._metrics.get_by_run(run_a_id)
            metrics_b = await self._metrics.get_by_run(run_b_id)
            metrics_hash_a = None if metrics_a is None else metrics_a.metrics_hash
            metrics_hash_b = None if metrics_b is None else metrics_b.metrics_hash
            reproducible = (
                run_a.result_hash == run_b.result_hash
                and metrics_hash_a == metrics_hash_b
            )
            status = (
                BacktestReproducibilityStatus.SAME_INPUT_SAME_RESULT
                if reproducible
                else BacktestReproducibilityStatus.SAME_INPUT_DIFFERENT_RESULT
            )
        return BacktestReproducibilityResult(
            run_a_id=run_a_id,
            run_b_id=run_b_id,
            status=status,
            reproducible=reproducible,
        )

    async def verify_deterministic_rerun(
        self, run_a_id: UUID, run_b_id: UUID
    ) -> BacktestReproducibilityResult:
        comparison = await self.compare_runs(run_a_id, run_b_id)
        if (
            comparison.status
            is BacktestReproducibilityStatus.SAME_INPUT_DIFFERENT_RESULT
        ):
            raise BacktestDeterminismError(
                "Same-input backtests produced different deterministic identities."
            )
        return comparison


def _build_run_record(
    execution: BacktestExecution,
    run_input: BacktestRunInput,
    strategy_version: StrategyVersion,
) -> PersistedBacktestRun:
    result = execution.result
    if result.run_id != run_input.run_id:
        raise BacktestPersistenceError("Run result and input identities differ.")
    if result.input_hash != run_input.input_hash:
        raise BacktestPersistenceError("Run result and input hashes differ.")
    if result.strategy_version_id != run_input.strategy_version_id:
        raise BacktestPersistenceError("Run result strategy identity differs.")
    if result.dataset_snapshot_id != run_input.dataset_snapshot_id:
        raise BacktestPersistenceError("Run result Snapshot identity differs.")
    if strategy_version.strategy_version_id != run_input.strategy_version_id:
        raise BacktestPersistenceError("Strategy version provenance differs.")
    if (
        strategy_version.spec_hash != run_input.strategy_spec_hash
        or strategy_version.code_hash != run_input.strategy_code_hash
        or strategy_version.git_commit != run_input.git_commit
    ):
        raise BacktestPersistenceError("Strategy provenance hashes differ.")
    cost_provenance = ExecutionCostProvenance.from_config(
        run_input.config.execution_costs
    )
    if execution.execution_cost_provenance != cost_provenance:
        raise BacktestPersistenceError("Execution cost provenance differs.")
    return PersistedBacktestRun(
        run_id=result.run_id,
        strategy_id=strategy_version.strategy_id,
        strategy_version=strategy_version.version,
        strategy_version_id=strategy_version.strategy_version_id,
        strategy_spec_hash=run_input.strategy_spec_hash,
        strategy_code_hash=run_input.strategy_code_hash,
        git_commit=run_input.git_commit,
        input_hash_version=run_input.input_hash_version,
        runtime_id=run_input.runtime_id,
        runtime_version=run_input.runtime_version,
        runtime_parameter_hash=run_input.runtime_parameter_hash,
        execution_cost_version=cost_provenance.model_version,
        execution_cost_hash=cost_provenance.execution_cost_hash,
        commission_model=cost_provenance.commission_model,
        commission_rate=cost_provenance.commission_rate,
        slippage_model=cost_provenance.slippage_model,
        slippage_bps=cost_provenance.slippage_bps,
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
        created_at=utc_now(),
    )


def _run_to_orm(run: PersistedBacktestRun) -> BacktestRunORM:
    return BacktestRunORM(**run.model_dump())


def _run_to_domain(row: BacktestRunORM) -> PersistedBacktestRun:
    cost_provenance = ExecutionCostProvenance.model_validate(
        {
            "model_version": row.execution_cost_version,
            "execution_cost_hash": row.execution_cost_hash,
            "commission_model": row.commission_model,
            "commission_rate": row.commission_rate,
            "slippage_model": row.slippage_model,
            "slippage_bps": row.slippage_bps,
        }
    )
    return PersistedBacktestRun(
        run_id=row.run_id,
        strategy_id=row.strategy_id,
        strategy_version=row.strategy_version,
        strategy_version_id=row.strategy_version_id,
        strategy_spec_hash=row.strategy_spec_hash,
        strategy_code_hash=row.strategy_code_hash,
        git_commit=row.git_commit,
        input_hash_version=row.input_hash_version,
        runtime_id=row.runtime_id,
        runtime_version=row.runtime_version,
        runtime_parameter_hash=row.runtime_parameter_hash,
        execution_cost_version=cost_provenance.model_version,
        execution_cost_hash=cost_provenance.execution_cost_hash,
        commission_model=cost_provenance.commission_model,
        commission_rate=cost_provenance.commission_rate,
        slippage_model=cost_provenance.slippage_model,
        slippage_bps=cost_provenance.slippage_bps,
        dataset_snapshot_id=row.dataset_snapshot_id,
        dataset_snapshot_hash=row.dataset_snapshot_hash,
        config_hash=row.config_hash,
        input_hash=row.input_hash,
        result_hash=row.result_hash,
        status=BacktestRunStatus(row.status),
        started_at=row.started_at,
        finished_at=row.finished_at,
        processed_bars=row.processed_bars,
        trades_count=row.trades_count,
        total_commission=row.total_commission,
        total_slippage_cost=row.total_slippage_cost,
        total_execution_cost=row.total_execution_cost,
        error_code=row.error_code,
        safe_error_message=row.safe_error_message,
        created_at=row.created_at,
    )


def _metrics_to_orm(metrics: BacktestMetrics) -> BacktestMetricsORM:
    return BacktestMetricsORM(**metrics.model_dump())


def _metrics_to_domain(row: BacktestMetricsORM) -> BacktestMetrics:
    return BacktestMetrics.model_validate(
        {column.name: getattr(row, column.name) for column in row.__table__.columns}
    )


def _artifact_to_orm(metadata: BacktestArtifactMetadata) -> BacktestArtifactORM:
    values = metadata.model_dump()
    values["artifact_type"] = metadata.artifact_type.value
    return BacktestArtifactORM(**values)


def _artifact_to_domain(row: BacktestArtifactORM) -> BacktestArtifactMetadata:
    return BacktestArtifactMetadata(
        artifact_id=row.artifact_id,
        run_id=row.run_id,
        artifact_type=BacktestArtifactType(row.artifact_type),
        relative_path=row.relative_path,
        content_hash=row.content_hash,
        schema_version=row.schema_version,
        record_count=row.record_count,
        created_at=row.created_at,
    )
