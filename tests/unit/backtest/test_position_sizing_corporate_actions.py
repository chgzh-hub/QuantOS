"""Corporate-action compatibility tests for target-percent sizing."""

import asyncio
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from quantos.backtest import (
    BacktestEngine,
    CorporateActionLedger,
    ExecutionCostConfig,
    ExecutionCostModelFactory,
    PortfolioAccounting,
    TargetPercentPositionSizer,
)
from quantos.core.enums import (
    BacktestRunStatus,
    CorporateActionAccountingMode,
    CorporateActionType,
    PositionSizingMode,
    Side,
)
from quantos.core.models import Trade
from quantos.data.snapshot import SnapshotDataProvider
from tests.unit.backtest.helpers import (
    FIRST_BAR_TIME,
    SECOND_BAR_TIME,
    make_bar,
    make_config,
    make_run_input,
    make_strategy_version,
    snapshot_fixture,
)
from tests.unit.backtest.test_corporate_action_accounting import (
    action,
    attach_action_component,
    scheduled,
)
from tests.unit.backtest.test_position_sizing import target_intent
from tests.unit.backtest.test_target_percent_engine import TargetOnce


def buy(accounting: PortfolioAccounting, quantity: Decimal) -> None:
    accounting.apply_trade(
        Trade(
            order_id=uuid4(),
            symbol="TEST_A",
            side=Side.BUY,
            quantity=quantity,
            price=Decimal("100"),
            timestamp=FIRST_BAR_TIME,
            commission=Decimal("0"),
            strategy_id="strategy-test",
        ),
        exchange="TESTEX",
    )


def test_dividend_cash_enters_future_sizing_but_does_not_auto_reinvest(
    tmp_path: Path,
) -> None:
    fixture = snapshot_fixture(tmp_path, lot_size=Decimal("1"))
    accounting = PortfolioAccounting(Decimal("1000"), "CNY")
    buy(accounting, Decimal("5"))
    dividend = action(
        fixture,
        CorporateActionType.CASH_DIVIDEND,
        cash_amount=Decimal("10"),
    )
    accounting.apply_corporate_action(scheduled(dividend), sequence=1)
    position_before = accounting.mark(
        make_bar(timestamp=SECOND_BAR_TIME).model_copy(
            update={
                "open": Decimal("100"),
                "high": Decimal("100"),
                "low": Decimal("100"),
                "close": Decimal("100"),
            }
        )
    )
    assert position_before.positions[0].quantity == Decimal("5")
    assert position_before.cash == Decimal("550")

    decision = TargetPercentPositionSizer(
        ExecutionCostModelFactory.create(ExecutionCostConfig.zero())
    ).size(
        sequence=1,
        intent=target_intent(Decimal("1"), Side.BUY),
        instrument=fixture.instruments[0],
        bar=make_bar(timestamp=SECOND_BAR_TIME).model_copy(
            update={
                "open": Decimal("100"),
                "high": Decimal("100"),
                "low": Decimal("100"),
                "close": Decimal("100"),
            }
        ),
        portfolio=position_before,
    )
    assert decision.pre_trade_equity == Decimal("1050")
    assert decision.delta_quantity == Decimal("5")


def test_split_transformed_quantity_and_raw_price_drive_future_sizing(
    tmp_path: Path,
) -> None:
    fixture = snapshot_fixture(tmp_path, lot_size=Decimal("1"))
    accounting = PortfolioAccounting(Decimal("1000"), "CNY")
    buy(accounting, Decimal("2"))
    split = action(
        fixture,
        CorporateActionType.SPLIT,
        numerator=Decimal("2"),
        denominator=Decimal("1"),
    )
    accounting.apply_corporate_action(scheduled(split), sequence=1)
    post_split_bar = make_bar(timestamp=SECOND_BAR_TIME).model_copy(
        update={
            "open": Decimal("50"),
            "high": Decimal("50"),
            "low": Decimal("50"),
            "close": Decimal("50"),
        }
    )
    snapshot = accounting.mark(post_split_bar)
    decision = TargetPercentPositionSizer(
        ExecutionCostModelFactory.create(ExecutionCostConfig.zero())
    ).size(
        sequence=1,
        intent=target_intent(Decimal("0.5"), Side.BUY),
        instrument=fixture.instruments[0],
        bar=post_split_bar,
        portfolio=snapshot,
    )

    assert decision.current_quantity == Decimal("4")
    assert decision.reference_price == Decimal("50")
    assert decision.sized_target_quantity == Decimal("10")
    assert decision.delta_quantity == Decimal("6")


def test_pending_target_request_at_split_boundary_fails_closed(
    tmp_path: Path,
) -> None:
    fixture = snapshot_fixture(tmp_path, lot_size=Decimal("1"))
    split = action(
        fixture,
        CorporateActionType.SPLIT,
        numerator=Decimal("2"),
        denominator=Decimal("1"),
    )
    snapshot, ledger = attach_action_component(fixture, (split,))
    assert isinstance(ledger, CorporateActionLedger)
    config = make_config(
        initial_cash=Decimal("1000"),
        corporate_action_accounting=(
            CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS
        ),
        position_sizing_mode=PositionSizingMode.TARGET_PERCENT,
        position_sizing_version=1,
    )
    version = make_strategy_version()
    execution = asyncio.run(
        BacktestEngine(
            SnapshotDataProvider(snapshot.snapshot_id, fixture.store),
            corporate_action_ledger=ledger,
        ).execute(
            run_input=make_run_input(
                version,
                snapshot,
                config,
                corporate_action_component_hash=ledger.provenance.component_hash,
            ),
            snapshot=snapshot,
            strategy_version=version,
            strategy=TargetOnce(version),
        )
    )

    assert execution.result.status is BacktestRunStatus.FAILED
    assert execution.result.error_code == "backtest_execution_failed"
    assert execution.position_sizing_decisions == ()
    assert execution.trades == ()
