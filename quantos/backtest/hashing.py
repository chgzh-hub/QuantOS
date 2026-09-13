"""Canonical SHA-256 identities for backtest inputs and behavioral results."""

import hashlib
from collections.abc import Sequence
from decimal import Decimal
from uuid import UUID

from quantos.backtest.corporate_actions import (
    CORPORATE_ACTION_ACCOUNTING_VERSION,
    NO_CORPORATE_ACTION_COMPONENT_HASH,
)
from quantos.backtest.costs import execution_cost_document
from quantos.backtest.models import (
    BACKTEST_INPUT_HASH_VERSION,
    BacktestConfig,
    BacktestOrderRecord,
    BacktestPortfolioSnapshot,
    BacktestTradeRecord,
)
from quantos.backtest.performance_models import CorporateActionAppliedEvent
from quantos.backtest.sizing import PositionSizingDecision
from quantos.core.enums import CorporateActionAccountingMode
from quantos.core.models import OrderIntent, RiskDecision, Signal
from quantos.data.snapshot.hashing import canonical_json_bytes


def backtest_config_document(config: BacktestConfig) -> dict[str, object]:
    document: dict[str, object] = {
        "adjustment": config.adjustment.value,
        "corporate_action_accounting": config.corporate_action_accounting.value,
        "corporate_action_accounting_version": CORPORATE_ACTION_ACCOUNTING_VERSION,
        "base_currency": config.base_currency,
        "end": config.end.isoformat(),
        "execution_mode": config.execution_mode.value,
        "execution_costs": execution_cost_document(config.execution_costs),
        "initial_cash": str(config.initial_cash),
        "seed": config.seed,
        "start": config.start.isoformat(),
        "timeframe": config.timeframe.value,
    }
    if config.position_sizing_mode is not None:
        document["position_sizing_mode"] = config.position_sizing_mode.value
        document["position_sizing_version"] = config.position_sizing_version
    if config.instrument_scope is not None:
        document["instrument_scope"] = {
            "exchange": config.instrument_scope.exchange,
            "symbol": config.instrument_scope.symbol,
        }
    return document


def compute_backtest_config_hash(config: BacktestConfig) -> str:
    """Hash every behavioral config input, including the explicit seed."""
    return hashlib.sha256(
        canonical_json_bytes(backtest_config_document(config))
    ).hexdigest()


def compute_backtest_input_hash(
    *,
    strategy_version_id: UUID,
    strategy_spec_hash: str,
    strategy_code_hash: str,
    git_commit: str,
    runtime_id: str,
    runtime_version: str,
    runtime_parameter_hash: str,
    dataset_snapshot_id: UUID,
    dataset_snapshot_hash: str,
    corporate_action_component_hash: str | None = None,
    config: BacktestConfig,
) -> str:
    """Hash authoritative provenance while excluding run identity and wall time."""
    resolved_action_hash = corporate_action_component_hash
    if resolved_action_hash is None:
        if config.corporate_action_accounting is not CorporateActionAccountingMode.NONE:
            raise ValueError(
                "Explicit Corporate Action accounting requires component provenance"
            )
        resolved_action_hash = NO_CORPORATE_ACTION_COMPONENT_HASH
    payload = {
        "input_hash_version": BACKTEST_INPUT_HASH_VERSION,
        "config": backtest_config_document(config),
        "corporate_action_component_hash": resolved_action_hash,
        "dataset_snapshot_hash": dataset_snapshot_hash,
        "dataset_snapshot_id": str(dataset_snapshot_id),
        "git_commit": git_commit,
        "runtime_id": runtime_id,
        "runtime_parameter_hash": runtime_parameter_hash,
        "runtime_version": runtime_version,
        "strategy_code_hash": strategy_code_hash,
        "strategy_spec_hash": strategy_spec_hash,
        "strategy_version_id": str(strategy_version_id),
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


def _decimal(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def _signal_summary(signal: Signal) -> dict[str, object]:
    return {
        "strategy_id": signal.strategy_id,
        "strategy_version": signal.strategy_version,
        "symbol": signal.symbol,
        "timestamp": signal.timestamp.isoformat(),
        "signal_type": signal.signal_type.value,
        "value": str(signal.value),
    }


def _intent_summary(intent: OrderIntent) -> dict[str, object]:
    return {
        "created_at": intent.created_at.isoformat(),
        "intent_type": intent.intent_type.value,
        "limit_price": _decimal(intent.limit_price),
        "order_type": intent.order_type.value,
        "quantity": _decimal(intent.quantity),
        "side": intent.side.value,
        "strategy_id": intent.strategy_id,
        "symbol": intent.symbol,
        "target_percent": _decimal(intent.target_percent),
        "target_quantity": _decimal(intent.target_quantity),
    }


def _risk_summary(decision: RiskDecision) -> dict[str, object]:
    return {
        "decision": decision.decision.value,
        "reason": decision.reason,
        "timestamp": decision.timestamp.isoformat(),
    }


def _order_summary(record: BacktestOrderRecord) -> dict[str, object]:
    order = record.order
    return {
        "created_at": order.created_at.isoformat(),
        "exchange": record.exchange,
        "filled_quantity": str(order.filled_quantity),
        "order_type": order.order_type.value,
        "quantity": str(order.quantity),
        "sequence": record.sequence,
        "side": order.side.value,
        "status": order.status.value,
        "symbol": order.symbol,
        "timeframe": record.timeframe.value,
        "updated_at": order.updated_at.isoformat(),
    }


def _trade_summary(record: BacktestTradeRecord) -> dict[str, object]:
    trade = record.trade
    summary: dict[str, object] = {
        "commission": str(trade.commission),
        "exchange": record.exchange,
        "price": str(trade.price),
        "quantity": str(trade.quantity),
        "sequence": record.sequence,
        "side": trade.side.value,
        "strategy_id": trade.strategy_id,
        "symbol": trade.symbol,
        "timeframe": record.timeframe.value,
        "timestamp": trade.timestamp.isoformat(),
    }
    fill = record.simulated_fill
    if fill is not None and (
        fill.commission != Decimal("0") or fill.slippage_amount != Decimal("0")
    ):
        summary["execution_cost"] = {
            "commission": str(fill.commission),
            "fill_price": str(fill.fill_price),
            "reference_price": str(fill.reference_price),
            "slippage_amount": str(fill.slippage_amount),
        }
    return summary


def _corporate_action_summary(
    event: CorporateActionAppliedEvent,
) -> dict[str, object]:
    return {
        "action_type": event.action_type.value,
        "average_cost_after": _decimal(event.average_cost_after),
        "average_cost_before": _decimal(event.average_cost_before),
        "cash_after": str(event.cash_after),
        "cash_amount_per_share": _decimal(event.cash_amount_per_share),
        "cash_before": str(event.cash_before),
        "dividend_income": str(event.dividend_income),
        "effective_date": event.effective_date.isoformat(),
        "effective_timestamp": event.effective_timestamp.isoformat(),
        "exchange": event.exchange,
        "quantity_after": str(event.quantity_after),
        "quantity_before": str(event.quantity_before),
        "sequence": event.sequence,
        "source_action_hash": event.source_action_hash,
        "split_factor": _decimal(event.split_factor),
        "symbol": event.symbol,
    }


def _position_sizing_summary(
    decision: PositionSizingDecision,
) -> dict[str, object]:
    return {
        "affordability_adjusted": decision.affordability_adjusted,
        "current_quantity": str(decision.current_quantity),
        "delta_quantity": str(decision.delta_quantity),
        "lot_size": str(decision.lot_size),
        "pre_trade_equity": str(decision.pre_trade_equity),
        "reason": decision.reason,
        "reference_price": str(decision.reference_price),
        "sequence": decision.sequence,
        "simulated_price": str(decision.simulated_price),
        "sized_target_quantity": str(decision.sized_target_quantity),
        "status": decision.status.value,
        "target_notional": str(decision.target_notional),
        "target_percent": str(decision.target_percent),
        "timestamp": decision.timestamp.isoformat(),
        "unconstrained_target_quantity": str(decision.unconstrained_target_quantity),
    }


def _portfolio_summary(snapshot: BacktestPortfolioSnapshot) -> dict[str, object]:
    return {
        "base_currency": snapshot.base_currency,
        "dividend_income": str(snapshot.dividend_income),
        "cash": str(snapshot.cash),
        "equity": str(snapshot.equity),
        "initial_cash": str(snapshot.initial_cash),
        "market_value": str(snapshot.market_value),
        "positions": [
            {
                "average_price": str(item.average_price),
                "exchange": item.exchange,
                "market_price": str(item.market_price),
                "quantity": str(item.quantity),
                "realized_pnl": str(item.realized_pnl),
                "symbol": item.symbol,
                "unrealized_pnl": str(item.unrealized_pnl),
            }
            for item in snapshot.positions
        ],
        "realized_pnl": str(snapshot.realized_pnl),
        "timestamp": (
            None if snapshot.timestamp is None else snapshot.timestamp.isoformat()
        ),
        "unrealized_pnl": str(snapshot.unrealized_pnl),
    }


def compute_backtest_result_hash(
    *,
    signals: Sequence[Signal],
    order_intents: Sequence[OrderIntent],
    risk_decisions: Sequence[RiskDecision],
    orders: Sequence[BacktestOrderRecord],
    trades: Sequence[BacktestTradeRecord],
    final_portfolio: BacktestPortfolioSnapshot,
    processed_bars: int,
    corporate_action_events: Sequence[CorporateActionAppliedEvent] = (),
    position_sizing_decisions: Sequence[PositionSizingDecision] = (),
) -> str:
    """Hash semantic output while excluding random IDs and wall-clock timestamps."""
    payload = {
        "final_portfolio": _portfolio_summary(final_portfolio),
        "corporate_actions": [
            _corporate_action_summary(item) for item in corporate_action_events
        ],
        "order_intents": [_intent_summary(item) for item in order_intents],
        "orders": [_order_summary(item) for item in orders],
        "processed_bars": processed_bars,
        "risk_decisions": [_risk_summary(item) for item in risk_decisions],
        "signals": [_signal_summary(item) for item in signals],
        "trades": [_trade_summary(item) for item in trades],
    }
    if position_sizing_decisions:
        payload["position_sizing"] = [
            _position_sizing_summary(item) for item in position_sizing_decisions
        ]
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()
