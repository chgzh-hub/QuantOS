"""Deterministic synthetic evidence for M3-03 portfolio trade accounting."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid5

from quantos.core.enums import Side
from quantos.core.models import Trade
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.portfolio.accounting_engine import PortfolioAccountingEngine
from quantos.portfolio.accounting_enums import (
    AccountingPositionMode,
    PortfolioAccountingErrorCode,
)
from quantos.portfolio.accounting_errors import PortfolioAccountingError
from quantos.portfolio.accounting_models import (
    AccountingInstrumentIdentity,
    PortfolioAccountingState,
    PortfolioTradeApplication,
    TradeAccountingContext,
    TradeAccountingPolicy,
)

SYNTHETIC_ACCOUNTING_NOW = datetime(2026, 9, 28, 12, tzinfo=timezone.utc)
SYNTHETIC_ACCOUNTING_NAMESPACE = UUID("93c17f13-0737-52e2-92bd-42e1b83eaa17")
SYNTHETIC_ACCOUNTING_FIXTURE_REGISTRY = (
    "open_long",
    "increase_long",
    "partial_long_close_profit",
    "partial_long_close_loss",
    "full_long_close",
    "long_cross_to_short",
    "open_short",
    "increase_short",
    "partial_short_cover_profit",
    "partial_short_cover_loss",
    "full_short_cover",
    "short_cross_to_long",
    "net_positive",
    "net_negative",
    "duplicate_trade_exact",
    "duplicate_trade_conflict",
    "out_of_order_trade",
    "insufficient_cash",
    "commission_cash_violation",
    "zero_commission_equity_conservation",
    "commission_equity_reduction",
    "deterministic_replay",
)


class SyntheticAccountingOutcome(DomainModel):
    fixture: str
    status: Literal["APPLIED", "ALREADY_APPLIED", "EXPECTED_FAIL_SAFE"]
    final_state_hash: Sha256Hex | None
    transition_hashes: tuple[Sha256Hex, ...]
    error_code: PortfolioAccountingErrorCode | None
    cash: Decimal | None
    realized_pnl: Decimal | None
    cumulative_commission: Decimal | None


def m3_testing_accounting_policy() -> TradeAccountingPolicy:
    return TradeAccountingPolicy.create_testing(
        version="1.0.0",
        name="M3-03 deterministic average-cost accounting",
        base_currency="USD",
        created_at=SYNTHETIC_ACCOUNTING_NOW,
    )


def run_synthetic_accounting_fixture(name: str) -> SyntheticAccountingOutcome:
    if name not in SYNTHETIC_ACCOUNTING_FIXTURE_REGISTRY:
        raise ValueError("unknown M3-03 synthetic accounting fixture")
    policy = m3_testing_accounting_policy()
    initial_cash = (
        Decimal("99")
        if name == "insufficient_cash"
        else Decimal("100")
        if name == "commission_cash_violation"
        else Decimal("10000")
    )
    state = PortfolioAccountingState.create_initial(
        portfolio_id=uuid5(SYNTHETIC_ACCOUNTING_NAMESPACE, f"portfolio:{name}"),
        base_currency="USD",
        cash=initial_cash,
        accounting_timestamp=SYNTHETIC_ACCOUNTING_NOW,
        policy=policy,
    )
    engine = PortfolioAccountingEngine()
    transitions: list[str] = []
    try:
        if name == "duplicate_trade_exact":
            value = _trade(name, 0, Side.BUY, "1", "100")
            first_application = _apply(engine, state, value, policy)
            duplicate = _apply(engine, first_application.state, value, policy)
            return _outcome(
                name,
                duplicate.state,
                (
                    first_application.transition.transition_hash,
                    duplicate.transition.transition_hash,
                ),
                "ALREADY_APPLIED",
            )
        if name == "duplicate_trade_conflict":
            value = _trade(name, 0, Side.BUY, "1", "100")
            first_application = _apply(engine, state, value, policy)
            conflicting = value.model_copy(update={"price": Decimal("101")})
            _apply(engine, first_application.state, conflicting, policy)
            raise AssertionError("conflicting duplicate did not fail safe")
        if name == "out_of_order_trade":
            first_trade = _trade(name, 1, Side.BUY, "1", "100")
            applied = _apply(engine, state, first_trade, policy)
            old = _trade(name, 0, Side.BUY, "1", "100")
            _apply(engine, applied.state, old, policy)
            raise AssertionError("out-of-order trade did not fail safe")
        if name in {"deterministic_replay"}:
            values = (
                _trade(name, 0, Side.BUY, "2", "100"),
                _trade(name, 1, Side.SELL, "1", "120", "1"),
            )
            sequence = tuple((item, _context(item)) for item in values)
            left = engine.apply_trades(
                prior_state=state, trades=sequence, policy=policy
            )
            right = engine.apply_trades(
                prior_state=state, trades=sequence, policy=policy
            )
            if left != right:
                raise AssertionError("deterministic replay differs")
            return _outcome(
                name,
                left[-1].state,
                tuple(item.transition.transition_hash for item in left),
            )

        mode = (
            AccountingPositionMode.NET
            if name in {"net_positive", "net_negative"}
            else AccountingPositionMode.DIRECTIONAL
        )
        for value in _fixture_trades(name):
            application = _apply(engine, state, value, policy, mode=mode)
            state = application.state
            transitions.append(application.transition.transition_hash)
        return _outcome(name, state, tuple(transitions))
    except PortfolioAccountingError as exc:
        expected = {
            "duplicate_trade_conflict": (
                PortfolioAccountingErrorCode.TRADE_IDENTITY_CONFLICT
            ),
            "out_of_order_trade": PortfolioAccountingErrorCode.OUT_OF_ORDER_TRADE,
            "insufficient_cash": (
                PortfolioAccountingErrorCode.ACCOUNTING_CASH_CONSTRAINT_VIOLATION
            ),
            "commission_cash_violation": (
                PortfolioAccountingErrorCode.ACCOUNTING_CASH_CONSTRAINT_VIOLATION
            ),
        }.get(name)
        if exc.code is not expected:
            raise
        return SyntheticAccountingOutcome(
            fixture=name,
            status="EXPECTED_FAIL_SAFE",
            final_state_hash=None,
            transition_hashes=tuple(transitions),
            error_code=exc.code,
            cash=None,
            realized_pnl=None,
            cumulative_commission=None,
        )


def run_synthetic_accounting_fixture_registry() -> tuple[
    SyntheticAccountingOutcome, ...
]:
    return tuple(
        run_synthetic_accounting_fixture(name)
        for name in SYNTHETIC_ACCOUNTING_FIXTURE_REGISTRY
    )


def _fixture_trades(name: str) -> tuple[Trade, ...]:
    specs: dict[str, tuple[tuple[Side, str, str, str], ...]] = {
        "open_long": ((Side.BUY, "2", "100", "0"),),
        "increase_long": (
            (Side.BUY, "2", "100", "0"),
            (Side.BUY, "2", "120", "0"),
        ),
        "partial_long_close_profit": (
            (Side.BUY, "4", "100", "0"),
            (Side.SELL, "2", "120", "1"),
        ),
        "partial_long_close_loss": (
            (Side.BUY, "4", "100", "0"),
            (Side.SELL, "2", "80", "1"),
        ),
        "full_long_close": (
            (Side.BUY, "2", "100", "0"),
            (Side.SELL, "2", "110", "1"),
        ),
        "long_cross_to_short": (
            (Side.BUY, "2", "100", "0"),
            (Side.SELL, "3", "110", "0"),
        ),
        "open_short": ((Side.SELL, "2", "100", "0"),),
        "increase_short": (
            (Side.SELL, "2", "100", "0"),
            (Side.SELL, "2", "80", "0"),
        ),
        "partial_short_cover_profit": (
            (Side.SELL, "4", "100", "0"),
            (Side.BUY, "2", "80", "1"),
        ),
        "partial_short_cover_loss": (
            (Side.SELL, "4", "100", "0"),
            (Side.BUY, "2", "120", "1"),
        ),
        "full_short_cover": (
            (Side.SELL, "2", "100", "0"),
            (Side.BUY, "2", "90", "1"),
        ),
        "short_cross_to_long": (
            (Side.SELL, "2", "100", "0"),
            (Side.BUY, "3", "90", "0"),
        ),
        "net_positive": ((Side.BUY, "2", "100", "0"),),
        "net_negative": ((Side.SELL, "2", "100", "0"),),
        "insufficient_cash": ((Side.BUY, "1", "100", "0"),),
        "commission_cash_violation": ((Side.BUY, "1", "100", "1"),),
        "zero_commission_equity_conservation": ((Side.BUY, "2", "100", "0"),),
        "commission_equity_reduction": ((Side.BUY, "2", "100", "3"),),
    }
    selected = specs.get(name)
    if selected is None:
        raise ValueError("fixture has no sequential trade specification")
    return tuple(
        _trade(name, index, side, quantity, price, commission)
        for index, (side, quantity, price, commission) in enumerate(selected)
    )


def _trade(
    fixture: str,
    index: int,
    side: Side,
    quantity: str,
    price: str,
    commission: str = "0",
) -> Trade:
    identity = f"{fixture}:{index}"
    return Trade(
        trade_id=uuid5(SYNTHETIC_ACCOUNTING_NAMESPACE, f"trade:{identity}"),
        order_id=uuid5(SYNTHETIC_ACCOUNTING_NAMESPACE, f"order:{identity}"),
        symbol="AAA",
        side=side,
        quantity=Decimal(quantity),
        price=Decimal(price),
        timestamp=SYNTHETIC_ACCOUNTING_NOW + timedelta(seconds=index),
        commission=Decimal(commission),
        strategy_id="synthetic-m3-03",
    )


def _context(
    trade: Trade,
    *,
    mode: AccountingPositionMode = AccountingPositionMode.DIRECTIONAL,
) -> TradeAccountingContext:
    return TradeAccountingContext.create(
        trade_id=trade.trade_id,
        instrument=AccountingInstrumentIdentity(
            instrument_id=uuid5(SYNTHETIC_ACCOUNTING_NAMESPACE, "AAA:XNYS"),
            symbol="AAA",
            exchange="XNYS",
            currency="USD",
        ),
        position_mode=mode,
    )


def _apply(
    engine: PortfolioAccountingEngine,
    state: PortfolioAccountingState,
    trade: Trade,
    policy: TradeAccountingPolicy,
    *,
    mode: AccountingPositionMode = AccountingPositionMode.DIRECTIONAL,
) -> PortfolioTradeApplication:
    return engine.apply_trade(
        prior_state=state,
        trade=trade,
        context=_context(trade, mode=mode),
        policy=policy,
    )


def _outcome(
    name: str,
    state: PortfolioAccountingState,
    transition_hashes: tuple[str, ...],
    status: Literal["APPLIED", "ALREADY_APPLIED"] = "APPLIED",
) -> SyntheticAccountingOutcome:
    return SyntheticAccountingOutcome(
        fixture=name,
        status=status,
        final_state_hash=state.state_hash,
        transition_hashes=transition_hashes,
        error_code=None,
        cash=state.cash,
        realized_pnl=state.realized_pnl,
        cumulative_commission=state.cumulative_commission,
    )
