"""Offline M1-09 end-to-end corporate-action accounting coverage."""

import asyncio
import json
from collections.abc import Sequence
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from quantos.backtest import (
    BacktestArtifactMetadata,
    BacktestArtifactStore,
    BacktestContext,
    BacktestMetrics,
    BacktestPersistenceUnitOfWork,
    BacktestResultService,
    CommissionModelType,
    CommissionSpec,
    ExecutionCostConfig,
    PersistedBacktestRun,
    SlippageModelType,
    SlippageSpec,
)
from quantos.backtest.engine import BacktestEngine
from quantos.backtest.performance_models import BacktestArtifactType
from quantos.core.enums import (
    BacktestRunStatus,
    CorporateActionAccountingMode,
    CorporateActionType,
    Side,
)
from quantos.core.models import Bar
from quantos.data.snapshot import SnapshotDataProvider
from tests.unit.backtest.helpers import (
    make_bar,
    make_config,
    make_run_input,
    make_strategy_version,
    snapshot_fixture,
)
from tests.unit.backtest.test_corporate_action_accounting import (
    action,
    attach_action_component,
)
from tests.unit.backtest.test_engine_execution import BuyFirstBar, emit_intent

DAY_1 = datetime(2026, 1, 5, 2, tzinfo=timezone.utc)
DAY_2 = datetime(2026, 1, 6, 2, tzinfo=timezone.utc)
DAY_3 = datetime(2026, 1, 7, 2, tzinfo=timezone.utc)
END = datetime(2026, 1, 8, tzinfo=timezone.utc)


def priced_bar(timestamp: datetime, price: str) -> Bar:
    value = Decimal(price)
    return make_bar(timestamp=timestamp).model_copy(
        update={"open": value, "high": value, "low": value, "close": value}
    )


class BuyThenSellAll(BuyFirstBar):
    async def on_bar(self, context: BacktestContext, bar: Bar) -> None:
        await super().on_bar(context, bar)
        if self.seen == 2:
            emit_intent(
                context,
                self.version,
                bar,
                side=Side.SELL,
                quantity=self.quantity,
            )


class RecordingUnitOfWork(BacktestPersistenceUnitOfWork):
    """Keep DB metadata in memory while real artifacts are written and validated."""

    def __init__(self) -> None:
        self.run: PersistedBacktestRun | None = None
        self.metrics: BacktestMetrics | None = None
        self.artifacts: tuple[BacktestArtifactMetadata, ...] = ()

    async def persist_success(
        self,
        run: PersistedBacktestRun,
        metrics: BacktestMetrics,
        artifacts: Sequence[BacktestArtifactMetadata],
    ) -> None:
        self.run = run
        self.metrics = metrics
        self.artifacts = tuple(artifacts)

    async def persist_failed(self, run: PersistedBacktestRun) -> None:
        raise AssertionError(f"unexpected failed run: {run.run_id}")


def test_dividend_roundtrip_flows_through_metrics_and_artifact_persistence(
    tmp_path: Path,
) -> None:
    fixture = snapshot_fixture(
        tmp_path / "data",
        bars=(
            priced_bar(DAY_1, "100"),
            priced_bar(DAY_2, "100"),
            priced_bar(DAY_3, "100"),
        ),
        end=END,
    )
    snapshot, ledger = attach_action_component(
        fixture,
        (
            action(
                fixture,
                CorporateActionType.CASH_DIVIDEND,
                ex_date=DAY_3.date(),
                cash_amount=Decimal("1.50"),
            ),
        ),
    )
    version = make_strategy_version()
    config = make_config(
        end=END,
        initial_cash=Decimal("1000"),
        corporate_action_accounting=(
            CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS
        ),
    )
    run_input = make_run_input(
        version,
        snapshot,
        config,
        corporate_action_component_hash=ledger.provenance.component_hash,
    )
    execution = asyncio.run(
        BacktestEngine(
            SnapshotDataProvider(snapshot.snapshot_id, fixture.store),
            corporate_action_ledger=ledger,
        ).execute(
            run_input=run_input,
            snapshot=snapshot,
            strategy_version=version,
            strategy=BuyThenSellAll(version, quantity=Decimal("2")),
        )
    )

    assert execution.result.status is BacktestRunStatus.SUCCEEDED
    assert execution.result.ending_cash == Decimal("1003")
    assert execution.result.ending_equity == Decimal("1003")
    assert execution.result.realized_pnl == Decimal("0")
    assert execution.result.unrealized_pnl == Decimal("0")
    assert execution.result.dividend_income == Decimal("3")
    assert execution.result.total_execution_cost == Decimal("0")
    assert execution.final_portfolio.positions == ()
    assert execution.corporate_action_events[0].quantity_before == Decimal("2")

    unit_of_work = RecordingUnitOfWork()
    artifact_store = BacktestArtifactStore(tmp_path / "artifacts")
    receipt = asyncio.run(
        BacktestResultService(
            artifacts=artifact_store,
            unit_of_work=unit_of_work,
        ).persist(
            execution=execution,
            run_input=run_input,
            strategy_version=version,
        )
    )
    result_metadata = next(
        item
        for item in unit_of_work.artifacts
        if item.artifact_type is BacktestArtifactType.RESULT_SUMMARY
    )
    document = json.loads(
        artifact_store.validate(result_metadata).read_text(encoding="utf-8")
    )

    assert receipt.result_hash == execution.result.result_hash
    assert unit_of_work.metrics is not None
    assert unit_of_work.metrics.end_equity == Decimal("1003")
    assert Decimal(
        document["corporate_action_accounting"]["total_dividend_income"]
    ) == Decimal("3")
    assert document["corporate_action_accounting"]["applied_count"] == 1


def test_split_case_flows_through_equity_metrics_and_artifact_persistence(
    tmp_path: Path,
) -> None:
    fixture = snapshot_fixture(
        tmp_path / "data",
        bars=(
            priced_bar(DAY_1, "100"),
            priced_bar(DAY_2, "100"),
            priced_bar(DAY_3, "50"),
        ),
        end=END,
    )
    snapshot, ledger = attach_action_component(
        fixture,
        (
            action(
                fixture,
                CorporateActionType.SPLIT,
                ex_date=DAY_3.date(),
                numerator=Decimal("2"),
                denominator=Decimal("1"),
            ),
        ),
    )
    version = make_strategy_version()
    config = make_config(
        end=END,
        initial_cash=Decimal("2000"),
        corporate_action_accounting=(
            CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS
        ),
    )
    run_input = make_run_input(
        version,
        snapshot,
        config,
        corporate_action_component_hash=ledger.provenance.component_hash,
    )
    execution = asyncio.run(
        BacktestEngine(
            SnapshotDataProvider(snapshot.snapshot_id, fixture.store),
            corporate_action_ledger=ledger,
        ).execute(
            run_input=run_input,
            snapshot=snapshot,
            strategy_version=version,
            strategy=BuyFirstBar(version, quantity=Decimal("10")),
        )
    )
    position = execution.final_portfolio.get_position("TEST_A", "TESTEX")

    assert position is not None
    assert position.quantity == Decimal("20")
    assert position.average_price == Decimal("50")
    assert position.quantity * position.average_price == Decimal("1000")
    assert execution.result.ending_cash == Decimal("1000")
    assert execution.result.ending_equity == Decimal("2000")
    assert execution.result.realized_pnl == Decimal("0")
    assert execution.result.unrealized_pnl == Decimal("0")
    assert execution.result.dividend_income == Decimal("0")
    assert execution.result.total_execution_cost == Decimal("0")
    assert execution.result.splits_applied == 1

    unit_of_work = RecordingUnitOfWork()
    artifact_store = BacktestArtifactStore(tmp_path / "artifacts")
    receipt = asyncio.run(
        BacktestResultService(
            artifacts=artifact_store,
            unit_of_work=unit_of_work,
        ).persist(
            execution=execution,
            run_input=run_input,
            strategy_version=version,
        )
    )
    result_metadata = next(
        item
        for item in unit_of_work.artifacts
        if item.artifact_type is BacktestArtifactType.RESULT_SUMMARY
    )
    document = json.loads(
        artifact_store.validate(result_metadata).read_text(encoding="utf-8")
    )

    assert receipt.result_hash == execution.result.result_hash
    assert unit_of_work.metrics is not None
    assert unit_of_work.metrics.end_equity == Decimal("2000")
    assert document["corporate_action_accounting"]["split_count"] == 1
    assert document["corporate_action_accounting"]["events"][0]["split_factor"] == "2"


def test_dividend_and_execution_costs_are_accounted_once_and_separately(
    tmp_path: Path,
) -> None:
    fixture = snapshot_fixture(
        tmp_path / "data",
        bars=(
            priced_bar(DAY_1, "100"),
            priced_bar(DAY_2, "100"),
            priced_bar(DAY_3, "100"),
        ),
        end=END,
    )
    snapshot, ledger = attach_action_component(
        fixture,
        (
            action(
                fixture,
                CorporateActionType.CASH_DIVIDEND,
                ex_date=DAY_3.date(),
                cash_amount=Decimal("1.50"),
            ),
        ),
    )
    version = make_strategy_version()
    config = make_config(
        end=END,
        initial_cash=Decimal("1000"),
        execution_costs=ExecutionCostConfig(
            commission=CommissionSpec(
                model_type=CommissionModelType.PROPORTIONAL,
                rate=Decimal("0.001"),
            ),
            slippage=SlippageSpec(
                model_type=SlippageModelType.BPS,
                bps=Decimal("5"),
            ),
        ),
        corporate_action_accounting=(
            CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS
        ),
    )
    run_input = make_run_input(
        version,
        snapshot,
        config,
        corporate_action_component_hash=ledger.provenance.component_hash,
    )
    execution = asyncio.run(
        BacktestEngine(
            SnapshotDataProvider(snapshot.snapshot_id, fixture.store),
            corporate_action_ledger=ledger,
        ).execute(
            run_input=run_input,
            snapshot=snapshot,
            strategy_version=version,
            strategy=BuyThenSellAll(version, quantity=Decimal("2")),
        )
    )

    assert execution.result.ending_equity == Decimal("1002.4")
    assert execution.result.realized_pnl == Decimal("-0.6")
    assert execution.result.unrealized_pnl == Decimal("0")
    assert execution.result.dividend_income == Decimal("3")
    assert execution.result.total_commission == Decimal("0.4")
    assert execution.result.total_slippage_cost == Decimal("0.2")
    assert execution.result.total_execution_cost == Decimal("0.6")
