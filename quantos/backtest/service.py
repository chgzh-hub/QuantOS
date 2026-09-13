"""Governed application boundary for synchronous backtest runs."""

from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID, uuid4

from quantos.backtest.corporate_actions import CorporateActionLedger
from quantos.backtest.data_feed import validate_config_scope
from quantos.backtest.engine import (
    BacktestEngine,
    BacktestExecution,
    validate_strategy_version,
)
from quantos.backtest.exceptions import BacktestSnapshotError, BacktestStrategyError
from quantos.backtest.hashing import compute_backtest_input_hash
from quantos.backtest.models import BacktestConfig, BacktestRunInput, BacktestRunResult
from quantos.core.models import StrategyVersion
from quantos.core.time import utc_now
from quantos.data.snapshot import (
    DatasetSnapshot,
    DatasetSnapshotStore,
    SnapshotDataProvider,
)
from quantos.data.snapshot.exceptions import DatasetSnapshotError
from quantos.persistence.repositories import (
    StrategyRepository,
    StrategySpecificationRepository,
    StrategyVersionRepository,
)
from quantos.strategy.runtime import CreatedStrategyRuntime, StrategyRuntimeFactory


@dataclass(frozen=True, slots=True)
class GovernedBacktestExecution:
    """Execution facts produced only through the governed application boundary."""

    run_input: BacktestRunInput
    strategy_version: StrategyVersion
    execution: BacktestExecution


@dataclass(frozen=True, slots=True)
class _PreparedGovernedRun:
    run_input: BacktestRunInput
    version: StrategyVersion
    snapshot: DatasetSnapshot
    runtime: CreatedStrategyRuntime
    corporate_action_ledger: CorporateActionLedger


class BacktestService:
    """Resolve governance and create runtimes; callers cannot inject strategies."""

    def __init__(
        self,
        *,
        strategies: StrategyRepository,
        strategy_versions: StrategyVersionRepository,
        strategy_specifications: StrategySpecificationRepository,
        snapshot_store: DatasetSnapshotStore,
        runtime_factory: StrategyRuntimeFactory,
    ) -> None:
        self._strategies = strategies
        self._strategy_versions = strategy_versions
        self._strategy_specifications = strategy_specifications
        self._snapshot_store = snapshot_store
        self._runtime_factory = runtime_factory

    async def build_run_input(
        self,
        *,
        strategy_version_id: UUID,
        dataset_snapshot_id: UUID,
        config: BacktestConfig,
        parameter_overrides: Mapping[str, object] | None = None,
    ) -> BacktestRunInput:
        prepared = await self._prepare(
            strategy_version_id=strategy_version_id,
            dataset_snapshot_id=dataset_snapshot_id,
            config=config,
            parameter_overrides=parameter_overrides,
        )
        return prepared.run_input

    async def run_strategy_version(
        self,
        *,
        strategy_version_id: UUID,
        dataset_snapshot_id: UUID,
        config: BacktestConfig,
        parameter_overrides: Mapping[str, object] | None = None,
    ) -> BacktestRunResult:
        governed = await self.execute_strategy_version(
            strategy_version_id=strategy_version_id,
            dataset_snapshot_id=dataset_snapshot_id,
            config=config,
            parameter_overrides=parameter_overrides,
        )
        return governed.execution.result

    async def execute_strategy_version(
        self,
        *,
        strategy_version_id: UUID,
        dataset_snapshot_id: UUID,
        config: BacktestConfig,
        parameter_overrides: Mapping[str, object] | None = None,
    ) -> GovernedBacktestExecution:
        """Expose persistence facts without accepting a caller-owned Strategy."""
        prepared = await self._prepare(
            strategy_version_id=strategy_version_id,
            dataset_snapshot_id=dataset_snapshot_id,
            config=config,
            parameter_overrides=parameter_overrides,
        )
        provider = SnapshotDataProvider(dataset_snapshot_id, self._snapshot_store)
        execution = await BacktestEngine(
            provider, corporate_action_ledger=prepared.corporate_action_ledger
        ).execute(
            run_input=prepared.run_input,
            snapshot=prepared.snapshot,
            strategy_version=prepared.version,
            strategy=prepared.runtime.strategy,
            capabilities=prepared.runtime.capabilities,
            minimum_history_bars=(
                prepared.runtime.history_requirement.minimum_history_bars
            ),
        )
        return GovernedBacktestExecution(
            run_input=prepared.run_input,
            strategy_version=prepared.version,
            execution=execution,
        )

    async def _prepare(
        self,
        *,
        strategy_version_id: UUID,
        dataset_snapshot_id: UUID,
        config: BacktestConfig,
        parameter_overrides: Mapping[str, object] | None = None,
    ) -> _PreparedGovernedRun:
        version = await self._strategy_versions.get_by_id(strategy_version_id)
        if version is None:
            raise BacktestStrategyError("Strategy version was not found.")
        validate_strategy_version(version)
        strategy = await self._strategies.get_by_id(version.strategy_id)
        if strategy is None:
            raise BacktestStrategyError("Strategy was not found.")
        specification = await self._strategy_specifications.get_by_strategy_version(
            strategy_version_id
        )
        if specification is None:
            raise BacktestStrategyError("Strategy specification was not found.")
        runtime = self._runtime_factory.create(
            strategy=strategy,
            strategy_version=version,
            specification=specification,
            parameter_overrides=parameter_overrides,
        )
        snapshot = self._require_snapshot(dataset_snapshot_id)
        validate_config_scope(config, snapshot)
        corporate_action_ledger = CorporateActionLedger.from_snapshot(
            snapshot=snapshot,
            store=self._snapshot_store,
            mode=config.corporate_action_accounting,
            instrument_identity=(
                None
                if config.instrument_scope is None
                else (
                    config.instrument_scope.symbol,
                    config.instrument_scope.exchange,
                )
            ),
        )
        run_input = self._build_input(
            version, snapshot, config, runtime, corporate_action_ledger
        )
        return _PreparedGovernedRun(
            run_input, version, snapshot, runtime, corporate_action_ledger
        )

    def _require_snapshot(self, dataset_snapshot_id: UUID) -> DatasetSnapshot:
        try:
            return self._snapshot_store.require_valid(dataset_snapshot_id)
        except DatasetSnapshotError as error:
            raise BacktestSnapshotError(
                "Dataset Snapshot failed validation before run creation."
            ) from error

    @staticmethod
    def _build_input(
        version: StrategyVersion,
        snapshot: DatasetSnapshot,
        config: BacktestConfig,
        runtime: CreatedStrategyRuntime,
        corporate_action_ledger: CorporateActionLedger,
    ) -> BacktestRunInput:
        assert version.spec_hash is not None
        assert version.code_hash is not None
        assert version.git_commit is not None
        provenance = runtime.provenance
        input_hash = compute_backtest_input_hash(
            strategy_version_id=version.strategy_version_id,
            strategy_spec_hash=version.spec_hash,
            strategy_code_hash=version.code_hash,
            git_commit=version.git_commit,
            runtime_id=provenance.runtime_id,
            runtime_version=provenance.runtime_version,
            runtime_parameter_hash=provenance.runtime_parameter_hash,
            dataset_snapshot_id=snapshot.snapshot_id,
            dataset_snapshot_hash=snapshot.snapshot_hash,
            corporate_action_component_hash=(
                corporate_action_ledger.provenance.component_hash
            ),
            config=config,
        )
        return BacktestRunInput(
            run_id=uuid4(),
            strategy_version_id=version.strategy_version_id,
            strategy_spec_hash=version.spec_hash,
            strategy_code_hash=version.code_hash,
            git_commit=version.git_commit,
            runtime_id=provenance.runtime_id,
            runtime_version=provenance.runtime_version,
            runtime_parameter_hash=provenance.runtime_parameter_hash,
            dataset_snapshot_id=snapshot.snapshot_id,
            dataset_snapshot_hash=snapshot.snapshot_hash,
            corporate_action_component_hash=(
                corporate_action_ledger.provenance.component_hash
            ),
            config=config,
            input_hash=input_hash,
            created_at=utc_now(),
        )
