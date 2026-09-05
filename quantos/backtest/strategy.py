"""Minimal asynchronous runtime protocol for backtest-only orchestration."""

from typing import Protocol

from quantos.backtest.context import BacktestContext
from quantos.core.models import Bar


class BacktestStrategyCapabilities(Protocol):
    """Structural capability contract supplied by a governed runtime."""

    supports_history: bool
    supports_indicators: bool
    emits_signals: bool
    emits_order_intents: bool


class BacktestStrategy(Protocol):
    """Strategy lifecycle without data-provider, broker, or persistence access."""

    async def on_start(self, context: BacktestContext) -> None: ...

    async def on_bar(self, context: BacktestContext, bar: Bar) -> None: ...

    async def on_finish(self, context: BacktestContext) -> None: ...
