"""M3-03 deterministic portfolio trade-accounting tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid5

import pytest
from pydantic import ValidationError

from quantos.core.enums import PositionSide, Side
from quantos.core.models import Trade
from quantos.portfolio.accounting_artifacts import (
    M3_02_ARCHITECTURE_HASH,
    M3_02_EVALUATION_HASH,
    M3PortfolioTradeAccountingArchitecture,
    M3PortfolioTradeAccountingEvaluation,
    M3PortfolioTradeAccountingStore,
    PortfolioAccountingArtifactError,
    zero_accounting_side_effect_audit,
)
from quantos.portfolio.accounting_engine import PortfolioAccountingEngine
from quantos.portfolio.accounting_enums import (
    AccountingPositionMode,
    PortfolioAccountingErrorCode,
    PortfolioTransitionType,
    TradeApplicationStatus,
)
from quantos.portfolio.accounting_errors import PortfolioAccountingError
from quantos.portfolio.accounting_models import (
    AccountingInstrumentIdentity,
    PortfolioAccountingState,
    PortfolioTradeApplication,
    TradeAccountingContext,
    TradeAccountingPolicy,
)
from quantos.portfolio.accounting_synthetic import (
    SYNTHETIC_ACCOUNTING_FIXTURE_REGISTRY,
    run_synthetic_accounting_fixture_registry,
)
from quantos.portfolio.engine import PortfolioValuationEngine
from quantos.portfolio.models import (
    PortfolioMarketContext,
    PortfolioMarketMark,
    PortfolioValuation,
)
from quantos.portfolio.synthetic import m3_testing_valuation_policy

NOW = datetime(2026, 9, 28, 12, tzinfo=timezone.utc)
NAMESPACE = UUID("00000000-0000-0000-0000-000000003003")
PORTFOLIO_ID = uuid5(NAMESPACE, "portfolio")


def policy(currency: str = "USD") -> TradeAccountingPolicy:
    return TradeAccountingPolicy.create_testing(
        version="1.0.0",
        name="M3-03 deterministic average-cost accounting",
        base_currency=currency,
        created_at=NOW,
    )


def instrument(
    symbol: str = "AAA", exchange: str = "XNYS", currency: str = "USD"
) -> AccountingInstrumentIdentity:
    return AccountingInstrumentIdentity(
        instrument_id=uuid5(NAMESPACE, f"{symbol}:{exchange}"),
        symbol=symbol,
        exchange=exchange,
        currency=currency,
    )


def initial(
    *,
    cash: str = "10000",
    timestamp: datetime = NOW,
    accounting_policy: TradeAccountingPolicy | None = None,
) -> PortfolioAccountingState:
    selected = accounting_policy or policy()
    return PortfolioAccountingState.create_initial(
        portfolio_id=PORTFOLIO_ID,
        base_currency=selected.base_currency,
        cash=Decimal(cash),
        accounting_timestamp=timestamp,
        policy=selected,
    )


def trade(
    *,
    name: str,
    side: Side,
    quantity: str,
    price: str,
    commission: str = "0",
    timestamp: datetime = NOW,
    symbol: str = "AAA",
) -> Trade:
    return Trade(
        trade_id=uuid5(NAMESPACE, f"trade:{name}"),
        order_id=uuid5(NAMESPACE, f"order:{name}"),
        symbol=symbol,
        side=side,
        quantity=Decimal(quantity),
        price=Decimal(price),
        timestamp=timestamp,
        commission=Decimal(commission),
        strategy_id="synthetic-m3-03",
    )


def context(
    value: Trade,
    *,
    identity: AccountingInstrumentIdentity | None = None,
    mode: AccountingPositionMode = AccountingPositionMode.DIRECTIONAL,
) -> TradeAccountingContext:
    return TradeAccountingContext.create(
        trade_id=value.trade_id,
        instrument=identity or instrument(symbol=value.symbol),
        position_mode=mode,
    )


def apply(
    state: PortfolioAccountingState,
    value: Trade,
    *,
    accounting_policy: TradeAccountingPolicy | None = None,
    accounting_context: TradeAccountingContext | None = None,
) -> PortfolioTradeApplication:
    return PortfolioAccountingEngine().apply_trade(
        prior_state=state,
        trade=value,
        context=accounting_context or context(value),
        policy=accounting_policy or policy(),
    )


def test_policy_and_initial_state_are_immutable_deterministic_and_decimal() -> None:
    first = policy()
    second = policy()
    assert first == second
    assert first.cost_basis_method.value == "average_cost"
    assert first.tax_lot_accounting == "TAX_LOT_ACCOUNTING_OUT_OF_SCOPE"
    assert initial() == initial()
    assert isinstance(initial().cash, Decimal)
    with pytest.raises(ValidationError, match="frozen"):
        first.name = "changed"


def test_open_and_increase_long_use_weighted_average_and_cash() -> None:
    opened = apply(
        initial(),
        trade(name="buy-1", side=Side.BUY, quantity="10", price="100"),
    )
    increased = apply(
        opened.state,
        trade(
            name="buy-2",
            side=Side.BUY,
            quantity="10",
            price="120",
            timestamp=NOW + timedelta(seconds=1),
        ),
    )
    assert opened.transition.transition_type is PortfolioTransitionType.OPEN
    assert opened.state.cash == Decimal("9000")
    assert opened.state.positions[0].position.quantity == Decimal("10")
    assert increased.transition.transition_type is PortfolioTransitionType.INCREASE
    assert increased.state.cash == Decimal("7800")
    assert increased.state.positions[0].position.average_price == Decimal("110")
    assert increased.state.realized_pnl == Decimal("0")


@pytest.mark.parametrize(
    ("close_price", "expected_realized"),
    [("120", "36"), ("80", "-44")],
)
def test_partial_long_close_preserves_cost_basis_and_realizes_net_pnl(
    close_price: str, expected_realized: str
) -> None:
    opened = apply(
        initial(),
        trade(
            name=f"long-open-{close_price}",
            side=Side.BUY,
            quantity="10",
            price="100",
            commission="10",
        ),
    )
    closed = apply(
        opened.state,
        trade(
            name=f"long-partial-{close_price}",
            side=Side.SELL,
            quantity="2",
            price=close_price,
            commission="2",
            timestamp=NOW + timedelta(seconds=1),
        ),
    )
    position = closed.state.positions[0].position
    assert closed.transition.transition_type is PortfolioTransitionType.REDUCE
    assert position.quantity == Decimal("8")
    assert position.average_price == Decimal("101")
    assert closed.transition.realized_pnl_delta == Decimal(expected_realized)
    assert closed.state.cumulative_commission == Decimal("12")


def test_full_long_close_removes_position_and_accumulates_realized() -> None:
    opened = apply(
        initial(),
        trade(name="long-full-open", side=Side.BUY, quantity="2", price="100"),
    )
    closed = apply(
        opened.state,
        trade(
            name="long-full-close",
            side=Side.SELL,
            quantity="2",
            price="110",
            commission="1",
            timestamp=NOW + timedelta(seconds=1),
        ),
    )
    assert closed.transition.transition_type is PortfolioTransitionType.CLOSE
    assert closed.state.positions == ()
    assert closed.state.realized_pnl == Decimal("19")
    assert closed.state.cash == Decimal("10019")


def test_long_crosses_to_short_by_closing_before_opening_residual() -> None:
    opened = apply(
        initial(),
        trade(name="cross-long-open", side=Side.BUY, quantity="10", price="100"),
    )
    crossed = apply(
        opened.state,
        trade(
            name="cross-long-short",
            side=Side.SELL,
            quantity="15",
            price="110",
            timestamp=NOW + timedelta(seconds=1),
        ),
    )
    position = crossed.state.positions[0].position
    assert crossed.transition.transition_type is PortfolioTransitionType.CROSS_ZERO
    assert position.quantity == Decimal("-5")
    assert position.average_price == Decimal("110")
    assert position.position_side is PositionSide.SHORT
    assert crossed.state.realized_pnl == Decimal("100")


def test_short_open_increase_profit_loss_partial_full_and_cross_to_long() -> None:
    opened = apply(
        initial(),
        trade(name="short-open", side=Side.SELL, quantity="4", price="100"),
    )
    increased = apply(
        opened.state,
        trade(
            name="short-increase",
            side=Side.SELL,
            quantity="4",
            price="80",
            timestamp=NOW + timedelta(seconds=1),
        ),
    )
    assert increased.state.positions[0].position.quantity == Decimal("-8")
    assert increased.state.positions[0].position.average_price == Decimal("90")
    profit = apply(
        increased.state,
        trade(
            name="short-cover-profit",
            side=Side.BUY,
            quantity="2",
            price="70",
            timestamp=NOW + timedelta(seconds=2),
        ),
    )
    assert profit.transition.realized_pnl_delta == Decimal("40")
    loss = apply(
        profit.state,
        trade(
            name="short-cover-loss",
            side=Side.BUY,
            quantity="2",
            price="100",
            timestamp=NOW + timedelta(seconds=3),
        ),
    )
    assert loss.transition.realized_pnl_delta == Decimal("-20")
    crossed = apply(
        loss.state,
        trade(
            name="short-cross-long",
            side=Side.BUY,
            quantity="6",
            price="80",
            timestamp=NOW + timedelta(seconds=4),
        ),
    )
    assert crossed.state.positions[0].position.quantity == Decimal("2")
    assert crossed.state.positions[0].position.average_price == Decimal("80")
    assert crossed.state.positions[0].position.position_side is PositionSide.LONG
    assert crossed.state.realized_pnl == Decimal("60")


@pytest.mark.parametrize(
    ("side", "quantity", "expected"),
    [(Side.BUY, "3", "3"), (Side.SELL, "3", "-3")],
)
def test_net_mode_supports_positive_and_negative_signed_quantity(
    side: Side, quantity: str, expected: str
) -> None:
    value = trade(name=f"net-{side}", side=side, quantity=quantity, price="10")
    result = apply(
        initial(),
        value,
        accounting_context=context(value, mode=AccountingPositionMode.NET),
    )
    position = result.state.positions[0].position
    assert position.position_side is PositionSide.NET
    assert position.quantity == Decimal(expected)


def test_exact_duplicate_is_noop_and_conflicting_duplicate_fails() -> None:
    value = trade(name="duplicate", side=Side.BUY, quantity="1", price="100")
    first = apply(initial(), value)
    duplicate = apply(first.state, value)
    assert duplicate.status is TradeApplicationStatus.ALREADY_APPLIED
    assert duplicate.state is first.state
    assert (
        duplicate.transition.transition_type is PortfolioTransitionType.NOOP_DUPLICATE
    )
    assert duplicate.transition.cash_delta == Decimal("0")

    conflicting = value.model_copy(update={"price": Decimal("101")})
    with pytest.raises(PortfolioAccountingError) as caught:
        apply(first.state, conflicting)
    assert caught.value.code is PortfolioAccountingErrorCode.TRADE_IDENTITY_CONFLICT


def test_out_of_order_rejected_but_equal_timestamp_preserves_input_sequence() -> None:
    first_trade = trade(
        name="ordered-first",
        side=Side.BUY,
        quantity="1",
        price="100",
        timestamp=NOW + timedelta(seconds=1),
    )
    first = apply(initial(), first_trade)
    with pytest.raises(PortfolioAccountingError) as caught:
        apply(
            first.state,
            trade(
                name="ordered-old",
                side=Side.BUY,
                quantity="1",
                price="100",
                timestamp=NOW,
            ),
        )
    assert caught.value.code is PortfolioAccountingErrorCode.OUT_OF_ORDER_TRADE

    second_trade = trade(
        name="ordered-equal",
        side=Side.BUY,
        quantity="1",
        price="110",
        timestamp=first_trade.timestamp,
    )
    applications = PortfolioAccountingEngine().apply_trades(
        prior_state=initial(),
        trades=(
            (first_trade, context(first_trade)),
            (second_trade, context(second_trade)),
        ),
        policy=policy(),
    )
    assert tuple(item.state.sequence for item in applications) == (1, 2)
    assert applications[-1].state.positions[0].position.average_price == Decimal("105")


@pytest.mark.parametrize(
    ("cash", "quantity", "price", "commission"),
    [("99", "1", "100", "0"), ("100", "1", "100", "1")],
)
def test_cash_only_constraint_includes_commission(
    cash: str, quantity: str, price: str, commission: str
) -> None:
    value = trade(
        name=f"cash-{cash}-{commission}",
        side=Side.BUY,
        quantity=quantity,
        price=price,
        commission=commission,
    )
    with pytest.raises(PortfolioAccountingError) as caught:
        apply(initial(cash=cash), value)
    assert (
        caught.value.code
        is PortfolioAccountingErrorCode.ACCOUNTING_CASH_CONSTRAINT_VIOLATION
    )


def test_sell_proceeds_and_commission_are_accounted_exactly() -> None:
    value = trade(
        name="sell-proceeds",
        side=Side.SELL,
        quantity="2",
        price="100",
        commission="3",
    )
    result = apply(initial(cash="100"), value)
    assert result.transition.cash_delta == Decimal("197")
    assert result.state.cash == Decimal("297")
    assert result.state.cumulative_commission == Decimal("3")


def test_fx_and_instrument_identity_mismatches_fail_safe() -> None:
    foreign = trade(name="fx", side=Side.BUY, quantity="1", price="1")
    with pytest.raises(PortfolioAccountingError) as caught:
        apply(
            initial(),
            foreign,
            accounting_context=context(foreign, identity=instrument(currency="EUR")),
        )
    assert (
        caught.value.code is PortfolioAccountingErrorCode.FX_ACCOUNTING_CONTEXT_REQUIRED
    )

    wrong_symbol = TradeAccountingContext.create(
        trade_id=foreign.trade_id,
        instrument=instrument(symbol="BBB"),
    )
    with pytest.raises(PortfolioAccountingError) as mismatch:
        apply(initial(), foreign, accounting_context=wrong_symbol)
    assert (
        mismatch.value.code is PortfolioAccountingErrorCode.INSTRUMENT_IDENTITY_MISMATCH
    )


def test_replay_produces_identical_states_transitions_and_final_hash() -> None:
    values = (
        trade(name="replay-1", side=Side.BUY, quantity="2", price="100"),
        trade(
            name="replay-2",
            side=Side.SELL,
            quantity="1",
            price="120",
            commission="1",
            timestamp=NOW + timedelta(seconds=1),
        ),
    )
    sequence = tuple((item, context(item)) for item in values)
    engine = PortfolioAccountingEngine()
    left = engine.apply_trades(prior_state=initial(), trades=sequence, policy=policy())
    right = engine.apply_trades(prior_state=initial(), trades=sequence, policy=policy())
    assert left == right
    assert tuple(item.transition.transition_hash for item in left) == tuple(
        item.transition.transition_hash for item in right
    )
    assert left[-1].state.state_hash == right[-1].state.state_hash


def _valuation(state: PortfolioAccountingState, mark_price: str) -> PortfolioValuation:
    position = state.positions[0]
    mark = PortfolioMarketMark.create(
        instrument_id=position.instrument.instrument_id,
        symbol=position.instrument.symbol,
        exchange=position.instrument.exchange,
        currency=position.instrument.currency,
        price=Decimal(mark_price),
        timestamp=state.accounting_timestamp,
        source_identity="m3-03-synthetic-approved-mark",
    )
    return PortfolioValuationEngine().value(
        snapshot=state.to_portfolio_snapshot(),
        cash=state.cash_balance(),
        market_context=PortfolioMarketContext.create(marks=(mark,)),
        policy=m3_testing_valuation_policy(),
        valuation_timestamp=state.accounting_timestamp,
    )


def test_valuation_integration_equity_conservation_and_commission_effect() -> None:
    no_fee = apply(
        initial(), trade(name="equity-no-fee", side=Side.BUY, quantity="2", price="100")
    ).state
    assert _valuation(no_fee, "100").equity == Decimal("10000")

    with_fee = apply(
        initial(),
        trade(
            name="equity-with-fee",
            side=Side.BUY,
            quantity="2",
            price="100",
            commission="3",
        ),
    ).state
    valuation = _valuation(with_fee, "100")
    assert valuation.equity == Decimal("9997")
    assert valuation.unrealized_pnl == Decimal("-3")


def test_realized_unrealized_transfer_does_not_move_equity_without_fee() -> None:
    opened = apply(
        initial(),
        trade(name="transfer-open", side=Side.BUY, quantity="2", price="100"),
    ).state
    before = _valuation(opened, "110")
    reduced = apply(
        opened,
        trade(
            name="transfer-close",
            side=Side.SELL,
            quantity="1",
            price="110",
            timestamp=NOW + timedelta(seconds=1),
        ),
    ).state
    after = _valuation(reduced, "110")
    assert before.equity == after.equity == Decimal("10020")
    assert after.realized_pnl == Decimal("10")
    assert after.unrealized_pnl == Decimal("10")


def test_trade_input_is_not_mutated_and_transition_hash_binds_changes() -> None:
    value = trade(name="immutable", side=Side.BUY, quantity="1", price="100")
    before = value.model_dump()
    first = apply(initial(), value)
    assert value.model_dump() == before
    assert len(first.state.state_hash) == len(first.transition.transition_hash) == 64
    with pytest.raises(ValidationError, match="frozen"):
        value.price = Decimal("101")


def test_short_favorable_and_unfavorable_marks_use_signed_math() -> None:
    favorable_state = apply(
        initial(),
        trade(name="short-favorable", side=Side.SELL, quantity="2", price="100"),
    ).state
    unfavorable_state = apply(
        initial(),
        trade(name="short-unfavorable", side=Side.SELL, quantity="2", price="100"),
    ).state
    assert _valuation(favorable_state, "80").unrealized_pnl == Decimal("40")
    assert _valuation(unfavorable_state, "120").unrealized_pnl == Decimal("-40")


def test_multiple_instruments_are_canonical_and_independent() -> None:
    bbb = trade(
        name="multi-bbb",
        symbol="BBB",
        side=Side.BUY,
        quantity="1",
        price="100",
    )
    first = apply(
        initial(),
        bbb,
        accounting_context=context(bbb, identity=instrument(symbol="BBB")),
    )
    aaa = trade(
        name="multi-aaa",
        symbol="AAA",
        side=Side.BUY,
        quantity="2",
        price="50",
        timestamp=NOW + timedelta(seconds=1),
    )
    second = apply(first.state, aaa)
    assert tuple(item.instrument.symbol for item in second.state.positions) == (
        "AAA",
        "BBB",
    )
    assert tuple(item.position.quantity for item in second.state.positions) == (
        Decimal("2"),
        Decimal("1"),
    )


def test_accounting_policy_identity_is_non_bypassable() -> None:
    other = TradeAccountingPolicy.create_testing(
        version="1.0.1",
        name="other",
        base_currency="USD",
        created_at=NOW,
    )
    value = trade(name="wrong-policy", side=Side.BUY, quantity="1", price="1")
    with pytest.raises(PortfolioAccountingError) as caught:
        apply(initial(), value, accounting_policy=other)
    assert caught.value.code is PortfolioAccountingErrorCode.ACCOUNTING_POLICY_MISMATCH


def test_all_22_synthetic_fixtures_are_deterministic_and_expected() -> None:
    left = run_synthetic_accounting_fixture_registry()
    right = run_synthetic_accounting_fixture_registry()
    assert left == right
    assert len(left) == len(SYNTHETIC_ACCOUNTING_FIXTURE_REGISTRY) == 22
    assert tuple(item.fixture for item in left) == SYNTHETIC_ACCOUNTING_FIXTURE_REGISTRY
    assert {item.fixture for item in left if item.status == "EXPECTED_FAIL_SAFE"} == {
        "duplicate_trade_conflict",
        "out_of_order_trade",
        "insufficient_cash",
        "commission_cash_violation",
    }


def test_architecture_and_evaluation_are_deterministic_and_authority_bound() -> None:
    first = M3PortfolioTradeAccountingArchitecture.create()
    second = M3PortfolioTradeAccountingArchitecture.create()
    outcomes = run_synthetic_accounting_fixture_registry()
    evaluation = M3PortfolioTradeAccountingEvaluation.create(
        first, fixture_outcomes=outcomes
    )
    assert first == second
    assert first.m3_02_architecture_hash == M3_02_ARCHITECTURE_HASH
    assert first.m3_02_evaluation_hash == M3_02_EVALUATION_HASH
    assert first.database_migration == "NONE"
    assert evaluation.state == "M3_PORTFOLIO_TRADE_ACCOUNTING_READY"
    assert len(first.architecture_hash) == len(evaluation.evaluation_hash) == 64
    assert evaluation.zero_side_effect_audit == zero_accounting_side_effect_audit()


def test_artifact_store_round_trip_is_idempotent_and_append_only(
    tmp_path: Path,
) -> None:
    architecture = M3PortfolioTradeAccountingArchitecture.create()
    evaluation = M3PortfolioTradeAccountingEvaluation.create(
        architecture,
        fixture_outcomes=run_synthetic_accounting_fixture_registry(),
    )
    store = M3PortfolioTradeAccountingStore(tmp_path / "m3-03")
    store.write_architecture(architecture)
    store.write_evaluation(evaluation)
    store.write_architecture(architecture)
    store.write_evaluation(evaluation)
    assert store.load_architecture() == architecture
    assert store.load_evaluation() == evaluation

    changed = architecture.model_copy(update={"architecture_hash": "f" * 64})
    with pytest.raises(PortfolioAccountingArtifactError, match="identity conflict"):
        store.write_architecture(changed)


def test_artifact_tamper_fails_closed(tmp_path: Path) -> None:
    architecture = M3PortfolioTradeAccountingArchitecture.create()
    store = M3PortfolioTradeAccountingStore(tmp_path / "m3-03")
    path = store.write_architecture(architecture)
    path.write_text("{}", encoding="utf-8")
    with pytest.raises(PortfolioAccountingArtifactError, match="integrity validation"):
        store.load_architecture()
