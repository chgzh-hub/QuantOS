"""Authoritative application service for synchronous backtest runs."""

from uuid import UUID, uuid4

from quantos.backtest.data_feed import validate_config_scope
from quantos.backtest.engine import BacktestEngine, validate_strategy_version
from quantos.backtest.exceptions import BacktestSnapshotError, BacktestStrategyError
from quantos.backtest.hashing import compute_backtest_input_hash
from quantos.backtest.models import BacktestConfig, BacktestRunInput, BacktestRunResult
from quantos.backtest.strategy import BacktestStrategy
from quantos.core.time import utc_now
from quantos.data.snapshot import DatasetSnapshotStore, SnapshotDataProvider
from quantos.data.snapshot.exceptions import DatasetSnapshotError
from quantos.persistence.repositories import StrategyVersionRepository


class BacktestService:
    """Resolve trusted provenance; callers never provide hashes themselves."""

    def __init__(
        self,
        *,
        strategy_versions: StrategyVersionRepository,
        snapshot_store: DatasetSnapshotStore,
    ) -> None:
        self._strategy_versions = strategy_versions
        self._snapshot_store = snapshot_store

    async def build_run_input(
        self,
        *,
        strategy_version_id: UUID,
        dataset_snapshot_id: UUID,
        config: BacktestConfig,
    ) -> BacktestRunInput:
        version = await self._strategy_versions.get_by_id(strategy_version_id)
        if version is None:
            raise BacktestStrategyError("Strategy version was not found.")
        validate_strategy_version(version)
        try:
            snapshot = self._snapshot_store.require_valid(dataset_snapshot_id)
        except DatasetSnapshotError as error:
            raise BacktestSnapshotError(
                "Dataset Snapshot failed validation before run creation."
            ) from error
        validate_config_scope(config, snapshot)
        assert version.spec_hash is not None
        assert version.code_hash is not None
        assert version.git_commit is not None
        input_hash = compute_backtest_input_hash(
            strategy_version_id=version.strategy_version_id,
            strategy_spec_hash=version.spec_hash,
            strategy_code_hash=version.code_hash,
            git_commit=version.git_commit,
            dataset_snapshot_id=snapshot.snapshot_id,
            dataset_snapshot_hash=snapshot.snapshot_hash,
            config=config,
        )
        return BacktestRunInput(
            run_id=uuid4(),
            strategy_version_id=version.strategy_version_id,
            strategy_spec_hash=version.spec_hash,
            strategy_code_hash=version.code_hash,
            git_commit=version.git_commit,
            dataset_snapshot_id=snapshot.snapshot_id,
            dataset_snapshot_hash=snapshot.snapshot_hash,
            config=config,
            input_hash=input_hash,
            created_at=utc_now(),
        )

    async def run(
        self,
        *,
        strategy_version_id: UUID,
        dataset_snapshot_id: UUID,
        config: BacktestConfig,
        strategy: BacktestStrategy,
    ) -> BacktestRunResult:
        run_input = await self.build_run_input(
            strategy_version_id=strategy_version_id,
            dataset_snapshot_id=dataset_snapshot_id,
            config=config,
        )
        version = await self._strategy_versions.get_by_id(strategy_version_id)
        if version is None:
            raise BacktestStrategyError("Strategy version was not found.")
        snapshot = self._snapshot_store.require_valid(dataset_snapshot_id)
        provider = SnapshotDataProvider(dataset_snapshot_id, self._snapshot_store)
        return await BacktestEngine(provider).run(
            run_input=run_input,
            snapshot=snapshot,
            strategy_version=version,
            strategy=strategy,
        )
