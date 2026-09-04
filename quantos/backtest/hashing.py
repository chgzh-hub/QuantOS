"""Canonical SHA-256 identities for backtest inputs and result summaries."""

import hashlib
from collections.abc import Sequence
from decimal import Decimal
from uuid import UUID

from quantos.backtest.models import BacktestConfig
from quantos.core.models import OrderIntent, Signal
from quantos.data.snapshot.hashing import canonical_json_bytes


def backtest_config_document(config: BacktestConfig) -> dict[str, object]:
    return {
        "adjustment": config.adjustment.value,
        "base_currency": config.base_currency,
        "end": config.end.isoformat(),
        "execution_mode": config.execution_mode.value,
        "initial_cash": str(config.initial_cash),
        "seed": config.seed,
        "start": config.start.isoformat(),
        "timeframe": config.timeframe.value,
    }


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
    dataset_snapshot_id: UUID,
    dataset_snapshot_hash: str,
    config: BacktestConfig,
) -> str:
    """Hash authoritative provenance while excluding run identity and wall time."""
    payload = {
        "config": backtest_config_document(config),
        "dataset_snapshot_hash": dataset_snapshot_hash,
        "dataset_snapshot_id": str(dataset_snapshot_id),
        "git_commit": git_commit,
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


def compute_backtest_result_hash(
    *,
    input_hash: str,
    signals: Sequence[Signal],
    order_intents: Sequence[OrderIntent],
    processed_bars: int,
) -> str:
    """Hash deterministic semantic output, excluding generated IDs and wall time."""
    payload = {
        "emitted_order_intents": len(order_intents),
        "emitted_signals": len(signals),
        "input_hash": input_hash,
        "order_intents": [_intent_summary(item) for item in order_intents],
        "processed_bars": processed_bars,
        "signals": [_signal_summary(item) for item in signals],
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()
