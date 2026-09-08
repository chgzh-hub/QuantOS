"""M1-09 timing, edge-case, and economic-conservation tests."""

import asyncio
from collections.abc import Callable
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.backtest import (
    BacktestConfig,
    BacktestContext,
    BacktestEngine,
    BacktestExecution,
    BacktestStrategy,
    CorporateActionAccountingError,
    CorporateActionLedger,
    UnsupportedCorporateActionError,
)
from quantos.core.enums import (
    BacktestRunStatus,
    CorporateActionAccountingMode,
    CorporateActionType,
)
from quantos.core.models import Bar, StrategyVersion
from quantos.data.snapshot import DatasetSnapshot, SnapshotDataProvider
from tests.unit.backtest.helpers import (
    NoOpStrategy,
    SnapshotFixture,
    make_bar,
    make_config,
    make_run_input,
    make_strategy_version,
    snapshot_fixture,
)
from tests.unit.backtest.test_corporate_action_accounting import (
    action,
    attach_action_component,
    snapshot_sessions,
)
from tests.unit.backtest.test_engine_execution import BuyFirstBar, BuyThenSell

DAY_1 = datetime(2026, 1, 5, 2, tzinfo=timezone.utc)
DAY_2 = datetime(2026, 1, 6, 2, tzinfo=timezone.utc)
DAY_3 = datetime(2026, 1, 7, 2, tzinfo=timezone.utc)
DAY_4 = datetime(2026, 1, 8, 2, tzinfo=timezone.utc)
END_4 = datetime(2026, 1, 9, tzinfo=timezone.utc)


def bars(*timestamps: datetime) -> tuple[Bar, ...]:
    return tuple(
        make_bar(timestamp=value).model_copy(
            update={
                "open": Decimal("100"),
                "high": Decimal("100"),
                "low": Decimal("100"),
                "close": Decimal("100"),
            }
        )
        for value in timestamps
    )


class DividendObserver(BuyFirstBar):
    def __init__(self, version: StrategyVersion) -> None:
        super().__init__(version)
        self.cash_by_date: dict[date, Decimal] = {}
        self.dividend_by_date: dict[date, Decimal] = {}

    async def on_bar(self, context: BacktestContext, bar: Bar) -> None:
        await super().on_bar(context, bar)
        self.cash_by_date[bar.timestamp.date()] = context.cash
        self.dividend_by_date[bar.timestamp.date()] = (
            context.portfolio_snapshot.dividend_income
        )


def execute_explicit(
    *,
    snapshot: DatasetSnapshot,
    ledger: CorporateActionLedger,
    fixture: SnapshotFixture,
    config: BacktestConfig,
    strategy: Callable[[StrategyVersion], BacktestStrategy],
) -> BacktestExecution:
    version = make_strategy_version()
    return asyncio.run(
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
            strategy=strategy(version),
        )
    )


def test_dividend_is_invisible_before_ex_date_and_visible_before_callback(
    tmp_path: Path,
) -> None:
    fixture = snapshot_fixture(
        tmp_path,
        bars=bars(DAY_1, DAY_2, DAY_3),
        end=datetime(2026, 1, 8, tzinfo=timezone.utc),
    )
    dividend = action(
        fixture,
        CorporateActionType.CASH_DIVIDEND,
        ex_date=DAY_3.date(),
        cash_amount=Decimal("2"),
    )
    snapshot, ledger = attach_action_component(fixture, (dividend,))
    observer: DividendObserver | None = None

    def strategy(version: StrategyVersion) -> BacktestStrategy:
        nonlocal observer
        observer = DividendObserver(version)
        return observer

    execution = execute_explicit(
        snapshot=snapshot,
        ledger=ledger,
        fixture=fixture,
        config=make_config(
            end=datetime(2026, 1, 8, tzinfo=timezone.utc),
            initial_cash=Decimal("1000"),
            corporate_action_accounting=(
                CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS
            ),
        ),
        strategy=strategy,
    )

    assert observer is not None
    assert observer.dividend_by_date[DAY_2.date()] == Decimal("0")
    assert observer.dividend_by_date[DAY_3.date()] == Decimal("2")
    assert observer.cash_by_date[DAY_3.date()] == Decimal("902")
    assert execution.corporate_action_events[0].effective_timestamp < DAY_3


def test_sell_on_ex_date_keeps_dividend_but_trading_pnl_stays_separate(
    tmp_path: Path,
) -> None:
    third = make_bar(timestamp=DAY_3).model_copy(
        update={
            "open": Decimal("98"),
            "high": Decimal("98"),
            "low": Decimal("98"),
            "close": Decimal("98"),
        }
    )
    fixture = snapshot_fixture(
        tmp_path,
        bars=(*bars(DAY_1, DAY_2), third),
        end=datetime(2026, 1, 8, tzinfo=timezone.utc),
    )
    dividend = action(
        fixture,
        CorporateActionType.CASH_DIVIDEND,
        ex_date=DAY_3.date(),
        cash_amount=Decimal("2"),
    )
    snapshot, ledger = attach_action_component(fixture, (dividend,))
    execution = execute_explicit(
        snapshot=snapshot,
        ledger=ledger,
        fixture=fixture,
        config=make_config(
            end=datetime(2026, 1, 8, tzinfo=timezone.utc),
            initial_cash=Decimal("1000"),
            corporate_action_accounting=(
                CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS
            ),
        ),
        strategy=BuyThenSell,
    )

    assert execution.result.status is BacktestRunStatus.SUCCEEDED
    assert execution.result.dividend_income == Decimal("2")
    assert execution.result.realized_pnl == Decimal("-2")
    assert execution.result.ending_equity == Decimal("1000")
    assert execution.final_portfolio.positions == ()


def test_sold_before_ex_date_receives_no_dividend(tmp_path: Path) -> None:
    fixture = snapshot_fixture(
        tmp_path,
        bars=bars(DAY_1, DAY_2, DAY_3, DAY_4),
        end=END_4,
    )
    dividend = action(
        fixture,
        CorporateActionType.CASH_DIVIDEND,
        ex_date=DAY_4.date(),
        cash_amount=Decimal("2"),
    )
    snapshot, ledger = attach_action_component(fixture, (dividend,))
    execution = execute_explicit(
        snapshot=snapshot,
        ledger=ledger,
        fixture=fixture,
        config=make_config(
            end=END_4,
            initial_cash=Decimal("1000"),
            corporate_action_accounting=(
                CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS
            ),
        ),
        strategy=BuyThenSell,
    )

    assert execution.result.dividend_income == Decimal("0")
    assert execution.corporate_action_events[0].quantity_before == Decimal("0")


def test_multiple_dividends_are_ordered_and_applied_once(tmp_path: Path) -> None:
    fixture = snapshot_fixture(tmp_path)
    actions = (
        action(
            fixture,
            CorporateActionType.CASH_DIVIDEND,
            action_id=UUID("00000000-0000-0000-0000-000000000002"),
            cash_amount=Decimal("0.25"),
        ),
        action(
            fixture,
            CorporateActionType.CASH_DIVIDEND,
            action_id=UUID("00000000-0000-0000-0000-000000000001"),
            cash_amount=Decimal("0.75"),
        ),
    )
    snapshot, ledger = attach_action_component(fixture, actions)
    ledger.prepare(
        start=snapshot.scope.start,
        end=snapshot.scope.end,
        sessions=snapshot_sessions(snapshot, fixture),
        instruments=fixture.instruments,
        base_currency="CNY",
    )
    scheduled = ledger.actions_for(exchange="TESTEX", trading_date=DAY_2.date())

    assert [item.action.action_id for item in scheduled] == [
        UUID("00000000-0000-0000-0000-000000000001"),
        UUID("00000000-0000-0000-0000-000000000002"),
    ]
    ledger.mark_applied(scheduled[0])
    assert ledger.actions_for(exchange="TESTEX", trading_date=DAY_2.date()) == (
        scheduled[1],
    )


def test_currency_mismatch_fails_before_first_bar(tmp_path: Path) -> None:
    fixture = snapshot_fixture(tmp_path)
    dividend = action(
        fixture,
        CorporateActionType.CASH_DIVIDEND,
        cash_amount=Decimal("1"),
        currency="USD",
    )
    snapshot, ledger = attach_action_component(fixture, (dividend,))

    with pytest.raises(CorporateActionAccountingError, match="currency"):
        ledger.prepare(
            start=snapshot.scope.start,
            end=snapshot.scope.end,
            sessions=snapshot_sessions(snapshot, fixture),
            instruments=fixture.instruments,
            base_currency="CNY",
        )


def test_unsupported_action_fails_snapshot_preflight(tmp_path: Path) -> None:
    fixture = snapshot_fixture(tmp_path)
    unsupported = action(
        fixture,
        CorporateActionType.STOCK_DIVIDEND,
        numerator=Decimal("1"),
        denominator=Decimal("10"),
    )
    with pytest.raises(UnsupportedCorporateActionError):
        attach_action_component(fixture, (unsupported,))


def test_fractional_split_and_no_position_are_explicit(tmp_path: Path) -> None:
    fixture = snapshot_fixture(tmp_path)
    fractional = action(
        fixture,
        CorporateActionType.SPLIT,
        numerator=Decimal("3"),
        denominator=Decimal("2"),
    )
    snapshot, ledger = attach_action_component(fixture, (fractional,))
    ledger.prepare(
        start=snapshot.scope.start,
        end=snapshot.scope.end,
        sessions=snapshot_sessions(snapshot, fixture),
        instruments=fixture.instruments,
        base_currency="CNY",
    )
    scheduled = ledger.actions_for(exchange="TESTEX", trading_date=DAY_2.date())[0]

    from quantos.backtest import PortfolioAccounting

    accounting = PortfolioAccounting(Decimal("1000"), "CNY")
    event = accounting.apply_corporate_action(scheduled, sequence=1)
    assert event.quantity_before == event.quantity_after == Decimal("0")
    assert event.split_factor == Decimal("1.5")
    assert event.cash_before == event.cash_after


def test_invalid_split_factor_is_rejected_by_domain(tmp_path: Path) -> None:
    fixture = snapshot_fixture(tmp_path)

    with pytest.raises(ValidationError):
        action(
            fixture,
            CorporateActionType.SPLIT,
            numerator=Decimal("0"),
            denominator=Decimal("1"),
        )


def test_warmup_action_has_no_portfolio_side_effect(tmp_path: Path) -> None:
    fixture = snapshot_fixture(
        tmp_path,
        bars=bars(DAY_1, DAY_2, DAY_3),
        end=datetime(2026, 1, 8, tzinfo=timezone.utc),
    )
    dividend = action(
        fixture,
        CorporateActionType.CASH_DIVIDEND,
        ex_date=DAY_1.date(),
        cash_amount=Decimal("5"),
    )
    snapshot, ledger = attach_action_component(fixture, (dividend,))
    execution = execute_explicit(
        snapshot=snapshot,
        ledger=ledger,
        fixture=fixture,
        config=make_config(
            start=DAY_2.replace(hour=0),
            end=datetime(2026, 1, 8, tzinfo=timezone.utc),
            corporate_action_accounting=(
                CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS
            ),
        ),
        strategy=lambda _: NoOpStrategy(),
    )

    assert execution.result.status is BacktestRunStatus.SUCCEEDED
    assert execution.corporate_action_events == ()
    assert execution.result.dividend_income == Decimal("0")


def test_explicit_action_changes_input_and_result_hash(tmp_path: Path) -> None:
    fixture = snapshot_fixture(
        tmp_path,
        bars=bars(DAY_1, DAY_2, DAY_3),
        end=datetime(2026, 1, 8, tzinfo=timezone.utc),
    )
    dividend = action(
        fixture,
        CorporateActionType.CASH_DIVIDEND,
        ex_date=DAY_3.date(),
        cash_amount=Decimal("1"),
    )
    snapshot, ledger = attach_action_component(fixture, (dividend,))
    version = make_strategy_version()
    explicit_config = make_config(
        end=datetime(2026, 1, 8, tzinfo=timezone.utc),
        corporate_action_accounting=(
            CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS
        ),
    )
    none_config = make_config(end=datetime(2026, 1, 8, tzinfo=timezone.utc))
    explicit_input = make_run_input(
        version,
        snapshot,
        explicit_config,
        corporate_action_component_hash=ledger.provenance.component_hash,
    )
    none_input = make_run_input(version, snapshot, none_config)
    explicit = asyncio.run(
        BacktestEngine(
            SnapshotDataProvider(snapshot.snapshot_id, fixture.store),
            corporate_action_ledger=ledger,
        ).execute(
            run_input=explicit_input,
            snapshot=snapshot,
            strategy_version=version,
            strategy=BuyFirstBar(version),
        )
    )
    none = asyncio.run(
        BacktestEngine(
            SnapshotDataProvider(snapshot.snapshot_id, fixture.store)
        ).execute(
            run_input=none_input,
            snapshot=snapshot,
            strategy_version=version,
            strategy=BuyFirstBar(version),
        )
    )

    assert explicit_input.input_hash != none_input.input_hash
    assert explicit.result.result_hash != none.result.result_hash
