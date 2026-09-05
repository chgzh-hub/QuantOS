"""Controlled context, portfolio view, lifecycle, and lookahead tests."""

from datetime import timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from quantos.backtest import (
    BacktestClock,
    BacktestContext,
    BacktestDatasetProvenance,
    BacktestExecutionError,
    BacktestLookaheadError,
    BacktestScopeError,
    BacktestStrategyError,
    PortfolioAccounting,
)
from quantos.backtest.collector import BacktestOutputCollector
from quantos.core.enums import OrderIntentType, OrderType, Side, SignalType
from quantos.core.models import Instrument, OrderIntent, Signal, StrategyVersion
from tests.unit.backtest.helpers import (
    FIRST_BAR_TIME,
    make_bar,
    make_config,
    make_strategy_version,
)
from tests.unit.data.reference_helpers import make_reference_instrument


def context_fixture() -> tuple[
    BacktestContext, BacktestOutputCollector, StrategyVersion, Instrument
]:
    version = make_strategy_version()
    instrument = make_reference_instrument(symbol="TEST_A", exchange="TESTEX")
    bar = make_bar()
    clock = BacktestClock()
    clock.start()
    clock.advance_to(bar.timestamp)
    collector = BacktestOutputCollector()
    accounting = PortfolioAccounting(Decimal("100000"), "CNY")
    portfolio = accounting.mark(bar)
    context = BacktestContext(
        clock=clock,
        config=make_config(),
        dataset_provenance=BacktestDatasetProvenance(
            snapshot_id=version.strategy_version_id,
            snapshot_hash="4" * 64,
            created_at=FIRST_BAR_TIME,
            instrument_fingerprint="5" * 64,
        ),
        strategy_version=version,
        allowed_instruments=(instrument,),
        collector=collector,
        portfolio_snapshot=portfolio,
    )
    context._begin_bar(bar, instrument, portfolio)
    return context, collector, version, instrument


def signal(**changes: object) -> Signal:
    version = make_strategy_version()
    values: dict[str, object] = {
        "strategy_id": str(version.strategy_id),
        "strategy_version": version.version,
        "symbol": "TEST_A",
        "timestamp": FIRST_BAR_TIME,
        "signal_type": SignalType.BUY,
        "value": Decimal("1"),
        "reason": "synthetic test only",
    }
    values.update(changes)
    return Signal.model_validate(values)


def intent(**changes: object) -> OrderIntent:
    version = make_strategy_version()
    values: dict[str, object] = {
        "strategy_id": str(version.strategy_id),
        "symbol": "TEST_A",
        "side": Side.BUY,
        "order_type": OrderType.MARKET,
        "intent_type": OrderIntentType.QUANTITY,
        "quantity": Decimal("1"),
        "created_at": FIRST_BAR_TIME,
    }
    values.update(changes)
    return OrderIntent.model_validate(values)


def test_context_exposes_only_current_frozen_domain_facts() -> None:
    context, _, _, instrument = context_fixture()

    assert context.current_time == FIRST_BAR_TIME
    assert context.strategy_id == make_strategy_version().strategy_id
    assert context.strategy_version == make_strategy_version().version
    assert context.orders.pending == ()
    assert context.current_bar == make_bar()
    assert context.instrument == instrument
    assert context.config == make_config()
    assert context.cash == Decimal("100000")
    assert context.portfolio_snapshot.timestamp == FIRST_BAR_TIME
    assert context.get_position("TEST_A", "TESTEX") is None
    assert not hasattr(context, "data_provider")
    assert not hasattr(context, "future_bars")
    assert not hasattr(context, "db_session")
    assert not hasattr(context, "portfolio_accounting")
    assert not hasattr(context, "risk_gate")
    assert not hasattr(context, "execution_simulator")
    assert not hasattr(context.dataset_provenance, "source_components")
    with pytest.raises(ValidationError):
        setattr(instrument, "name", "changed")


def test_context_collects_signal_and_intent_in_emit_order() -> None:
    context, collector, _, _ = context_fixture()

    context.emit_signal(signal(value=Decimal("1")))
    context.emit_signal(signal(value=Decimal("2")))
    context.emit_order_intent(intent())

    assert [item.value for item in collector.signals] == [Decimal("1"), Decimal("2")]
    assert len(collector.order_intents) == 1
    assert [item.event_type for item in collector.trace] == [
        "signal",
        "signal",
        "order_intent",
    ]


@pytest.mark.parametrize("offset", [timedelta(seconds=-1), timedelta(seconds=1)])
def test_context_rejects_non_current_signal_time(offset: timedelta) -> None:
    context, _, _, _ = context_fixture()

    with pytest.raises(BacktestLookaheadError, match="current"):
        context.emit_signal(signal(timestamp=FIRST_BAR_TIME + offset))


def test_context_rejects_non_current_intent_time() -> None:
    context, _, _, _ = context_fixture()

    with pytest.raises(BacktestLookaheadError, match="current"):
        context.emit_order_intent(
            intent(created_at=FIRST_BAR_TIME + timedelta(seconds=1))
        )


@pytest.mark.parametrize("emitter", ["signal", "intent"])
def test_context_rejects_out_of_scope_symbol(emitter: str) -> None:
    context, _, _, _ = context_fixture()

    with pytest.raises(BacktestScopeError, match="outside"):
        if emitter == "signal":
            context.emit_signal(signal(symbol="OTHER"))
        else:
            context.emit_order_intent(intent(symbol="OTHER"))


@pytest.mark.parametrize("emitter", ["signal", "intent"])
def test_context_rejects_wrong_strategy(emitter: str) -> None:
    context, _, _, _ = context_fixture()

    with pytest.raises(BacktestStrategyError, match="identity"):
        if emitter == "signal":
            context.emit_signal(signal(strategy_id="wrong"))
        else:
            context.emit_order_intent(intent(strategy_id="wrong"))


@pytest.mark.parametrize("emitter", ["signal", "intent"])
def test_context_forbids_emission_during_on_finish(emitter: str) -> None:
    context, _, _, _ = context_fixture()
    context._finish(context.portfolio_snapshot)

    with pytest.raises(BacktestExecutionError, match="only during on_bar"):
        if emitter == "signal":
            context.emit_signal(signal())
        else:
            context.emit_order_intent(intent())
