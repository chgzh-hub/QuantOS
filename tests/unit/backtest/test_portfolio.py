"""Exact Decimal cash, long-position, and portfolio invariant tests."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest

from quantos.backtest import (
    BacktestAccountingError,
    BacktestInvariantError,
    CashLedger,
    PortfolioAccounting,
)
from quantos.core.enums import Side, Timeframe
from quantos.core.models import Bar, Trade

NOW = datetime(2026, 1, 5, 2, tzinfo=timezone.utc)


def trade(
    side: Side,
    quantity: Decimal,
    price: Decimal,
    *,
    symbol: str = "TEST_A",
    timestamp: datetime = NOW,
    commission: Decimal = Decimal("0"),
) -> Trade:
    return Trade(
        order_id=uuid4(),
        symbol=symbol,
        side=side,
        quantity=quantity,
        price=price,
        timestamp=timestamp,
        commission=commission,
        strategy_id="strategy-test",
    )


def bar(
    price: Decimal,
    *,
    symbol: str = "TEST_A",
    timestamp: datetime = NOW,
) -> Bar:
    return Bar(
        symbol=symbol,
        exchange="TESTEX",
        timestamp=timestamp,
        open=price,
        high=price,
        low=price,
        close=price,
        volume=Decimal("1"),
        timeframe=Timeframe.ONE_DAY,
    )


def test_initial_state_is_cash_only_with_no_positions() -> None:
    snapshot = PortfolioAccounting(Decimal("1000"), "CNY").snapshot()

    assert snapshot.cash == Decimal("1000")
    assert snapshot.market_value == Decimal("0")
    assert snapshot.equity == Decimal("1000")
    assert snapshot.positions == ()
    assert snapshot.timestamp is None


def test_buy_debits_cash_and_creates_long_position() -> None:
    accounting = PortfolioAccounting(Decimal("1000"), "CNY")
    accounting.apply_trade(
        trade(Side.BUY, Decimal("5"), Decimal("100")), exchange="TESTEX"
    )

    snapshot = accounting.snapshot()
    position = snapshot.get_position("TEST_A", "TESTEX")
    assert snapshot.cash == Decimal("500")
    assert position is not None
    assert position.quantity == Decimal("5")
    assert position.average_price == Decimal("100")


def test_repeated_buy_uses_exact_weighted_average_cost() -> None:
    accounting = PortfolioAccounting(Decimal("1000"), "CNY")
    accounting.apply_trade(
        trade(Side.BUY, Decimal("2"), Decimal("100")), exchange="TESTEX"
    )
    accounting.apply_trade(
        trade(Side.BUY, Decimal("3"), Decimal("110")), exchange="TESTEX"
    )

    position = accounting.snapshot().get_position("TEST_A", "TESTEX")
    assert position is not None
    assert position.quantity == Decimal("5")
    assert position.average_price == Decimal("106")


def test_partial_sell_preserves_average_cost_and_realizes_pnl() -> None:
    accounting = PortfolioAccounting(Decimal("1000"), "CNY")
    accounting.apply_trade(
        trade(Side.BUY, Decimal("5"), Decimal("100")), exchange="TESTEX"
    )
    realized_event = accounting.apply_trade(
        trade(Side.SELL, Decimal("2"), Decimal("120")), exchange="TESTEX"
    )

    snapshot = accounting.mark(bar(Decimal("120")))
    position = snapshot.get_position("TEST_A", "TESTEX")
    assert position is not None
    assert snapshot.cash == Decimal("740")
    assert position.quantity == Decimal("3")
    assert position.average_price == Decimal("100")
    assert snapshot.realized_pnl == Decimal("40")
    assert realized_event is not None
    assert realized_event.realized_pnl == Decimal("40")


def test_partial_sell_preserves_exact_cost_basis_with_repeating_allocation() -> None:
    accounting = PortfolioAccounting(Decimal("10000"), "USD")
    accounting.apply_trade(
        trade(
            Side.BUY,
            Decimal("7"),
            Decimal("100.05"),
            commission=Decimal("0.30015"),
        ),
        exchange="TESTEX",
    )
    accounting.mark(bar(Decimal("100")))

    realized_event = accounting.apply_trade(
        trade(
            Side.SELL,
            Decimal("2"),
            Decimal("101.95"),
            commission=Decimal("0.10195"),
        ),
        exchange="TESTEX",
    )
    snapshot = accounting.mark(bar(Decimal("102")))

    assert realized_event is not None
    assert snapshot.equity - snapshot.initial_cash == (
        snapshot.realized_pnl + snapshot.unrealized_pnl + snapshot.dividend_income
    )
    position = snapshot.get_position("TEST_A", "TESTEX")
    assert position is not None
    assert position.quantity == Decimal("5")


def test_buy_does_not_create_realized_pnl_event() -> None:
    accounting = PortfolioAccounting(Decimal("1000"), "CNY")

    event = accounting.apply_trade(
        trade(Side.BUY, Decimal("1"), Decimal("100")), exchange="TESTEX"
    )

    assert event is None


def test_full_sell_removes_zero_quantity_position() -> None:
    accounting = PortfolioAccounting(Decimal("1000"), "CNY")
    accounting.apply_trade(
        trade(Side.BUY, Decimal("2"), Decimal("100")), exchange="TESTEX"
    )
    accounting.apply_trade(
        trade(Side.SELL, Decimal("2"), Decimal("110")), exchange="TESTEX"
    )

    snapshot = accounting.snapshot()
    assert snapshot.positions == ()
    assert snapshot.realized_pnl == Decimal("20")
    assert snapshot.cash == Decimal("1020")


def test_mark_calculates_unrealized_market_value_and_equity() -> None:
    accounting = PortfolioAccounting(Decimal("1000"), "CNY")
    accounting.apply_trade(
        trade(Side.BUY, Decimal("5"), Decimal("100")), exchange="TESTEX"
    )

    snapshot = accounting.mark(bar(Decimal("110")))

    assert snapshot.cash == Decimal("500")
    assert snapshot.market_value == Decimal("550")
    assert snapshot.equity == Decimal("1050")
    assert snapshot.unrealized_pnl == Decimal("50")


def test_cash_ledger_tracks_buy_sell_cashflow_exactly() -> None:
    ledger = CashLedger(Decimal("1000"))
    ledger.debit(Decimal("250"))
    ledger.credit(Decimal("100"))

    assert ledger.current_cash == Decimal("850")
    assert ledger.total_buys == Decimal("250")
    assert ledger.total_sells == Decimal("100")
    assert ledger.realized_cashflow == Decimal("-150")


def test_negative_cash_is_prevented() -> None:
    accounting = PortfolioAccounting(Decimal("1000"), "CNY")

    with pytest.raises(BacktestAccountingError, match="cash is insufficient"):
        accounting.apply_trade(
            trade(Side.BUY, Decimal("11"), Decimal("100")), exchange="TESTEX"
        )


def test_negative_position_is_prevented() -> None:
    accounting = PortfolioAccounting(Decimal("1000"), "CNY")

    with pytest.raises(BacktestAccountingError, match="position is insufficient"):
        accounting.apply_trade(
            trade(Side.SELL, Decimal("1"), Decimal("100")), exchange="TESTEX"
        )


def test_buy_commission_is_in_cash_and_average_cost() -> None:
    accounting = PortfolioAccounting(Decimal("1000"), "CNY")
    accounting.apply_trade(
        trade(Side.BUY, Decimal("2"), Decimal("100"), commission=Decimal("2")),
        exchange="TESTEX",
    )

    snapshot = accounting.snapshot()
    position = snapshot.get_position("TEST_A", "TESTEX")
    assert snapshot.cash == Decimal("798")
    assert position is not None
    assert position.average_price == Decimal("101")


def test_repeated_buy_weighted_basis_includes_commission() -> None:
    accounting = PortfolioAccounting(Decimal("2000"), "CNY")
    accounting.apply_trade(
        trade(Side.BUY, Decimal("2"), Decimal("100"), commission=Decimal("2")),
        exchange="TESTEX",
    )
    accounting.apply_trade(
        trade(Side.BUY, Decimal("3"), Decimal("110"), commission=Decimal("3.3")),
        exchange="TESTEX",
    )
    position = accounting.snapshot().get_position("TEST_A", "TESTEX")
    assert position is not None
    assert position.average_price == Decimal("107.06")


def test_commission_round_trip_is_net_and_conserved() -> None:
    accounting = PortfolioAccounting(Decimal("2000"), "CNY")
    accounting.apply_trade(
        trade(Side.BUY, Decimal("10"), Decimal("100"), commission=Decimal("10")),
        exchange="TESTEX",
    )
    event = accounting.apply_trade(
        trade(Side.SELL, Decimal("10"), Decimal("110"), commission=Decimal("11")),
        exchange="TESTEX",
    )
    snapshot = accounting.snapshot()
    assert event is not None
    assert event.realized_pnl == Decimal("79")
    assert snapshot.cash == Decimal("2079")
    assert snapshot.equity - snapshot.initial_cash == Decimal("79")


def test_slippage_round_trip_is_not_double_counted() -> None:
    accounting = PortfolioAccounting(Decimal("2000"), "CNY")
    accounting.apply_trade(
        trade(Side.BUY, Decimal("10"), Decimal("101")), exchange="TESTEX"
    )
    event = accounting.apply_trade(
        trade(Side.SELL, Decimal("10"), Decimal("108.9")), exchange="TESTEX"
    )
    assert event is not None
    assert event.realized_pnl == Decimal("79")
    assert accounting.snapshot().cash == Decimal("2079")


def test_high_precision_realized_pnl_never_passes_through_float() -> None:
    accounting = PortfolioAccounting(Decimal("100"), "CNY")
    buy_price = Decimal("10.123456789012345678")
    sell_price = Decimal("11.987654321098765432")
    accounting.apply_trade(trade(Side.BUY, Decimal("3"), buy_price), exchange="TESTEX")
    accounting.apply_trade(
        trade(Side.SELL, Decimal("2"), sell_price), exchange="TESTEX"
    )

    expected = (sell_price - buy_price) * Decimal("2")
    assert accounting.snapshot().realized_pnl == expected
    assert isinstance(accounting.snapshot().realized_pnl, Decimal)


def test_portfolio_conservation_example_is_exact() -> None:
    accounting = PortfolioAccounting(Decimal("1000"), "CNY")
    accounting.apply_trade(
        trade(Side.BUY, Decimal("5"), Decimal("100")), exchange="TESTEX"
    )
    accounting.apply_trade(
        trade(Side.SELL, Decimal("2"), Decimal("120")), exchange="TESTEX"
    )

    snapshot = accounting.mark(bar(Decimal("120")))

    assert snapshot.cash == Decimal("740")
    assert snapshot.market_value == Decimal("360")
    assert snapshot.equity == Decimal("1100")
    assert snapshot.realized_pnl == Decimal("40")
    assert snapshot.unrealized_pnl == Decimal("60")
    assert snapshot.equity - snapshot.initial_cash == (
        snapshot.realized_pnl + snapshot.unrealized_pnl
    )


def test_last_known_mark_values_other_symbols_without_fabricating_bars() -> None:
    accounting = PortfolioAccounting(Decimal("2000"), "CNY")
    accounting.apply_trade(
        trade(Side.BUY, Decimal("2"), Decimal("100"), symbol="TEST_A"),
        exchange="TESTEX",
    )
    accounting.apply_trade(
        trade(Side.BUY, Decimal("3"), Decimal("200"), symbol="TEST_B"),
        exchange="TESTEX",
    )
    accounting.mark(bar(Decimal("110"), symbol="TEST_A"))
    first = accounting.mark(bar(Decimal("210"), symbol="TEST_B"))
    later = accounting.mark(
        bar(
            Decimal("120"),
            symbol="TEST_A",
            timestamp=NOW + timedelta(days=1),
        )
    )

    assert first.market_value == Decimal("850")
    assert later.market_value == Decimal("870")
    second_position = later.get_position("TEST_B", "TESTEX")
    assert second_position is not None
    assert second_position.market_price == Decimal("210")


def test_cash_ledger_detects_conservation_corruption() -> None:
    ledger = CashLedger(Decimal("1000"))
    ledger._current_cash = Decimal("999")

    with pytest.raises(BacktestInvariantError, match="conservation"):
        ledger._validate()


def test_snapshot_and_position_models_are_frozen() -> None:
    accounting = PortfolioAccounting(Decimal("1000"), "CNY")
    accounting.apply_trade(
        trade(Side.BUY, Decimal("1"), Decimal("100")), exchange="TESTEX"
    )
    snapshot = accounting.snapshot()

    with pytest.raises(Exception):
        snapshot.cash = Decimal("0")
