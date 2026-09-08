"""Minimal no-lookahead risk gate for long-only backtest simulation."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from quantos.backtest.models import BacktestPortfolioSnapshot
from quantos.core.enums import (
    BacktestRiskRejectCode,
    OrderIntentType,
    OrderType,
    PositionSizingMode,
    RiskDecisionType,
    Side,
)
from quantos.core.models import Instrument, OrderIntent, RiskDecision, StrategyVersion


@dataclass(frozen=True, slots=True)
class BacktestRiskEvaluation:
    """One decision plus the unambiguous frozen Instrument when accepted."""

    decision: RiskDecision
    instrument: Instrument | None
    reject_code: BacktestRiskRejectCode | None

    @property
    def passed(self) -> bool:
        return self.decision.decision is RiskDecisionType.PASS


class BacktestRiskGate:
    """Check only current facts; it has no provider or future-price dependency."""

    def __init__(
        self,
        *,
        strategy_version: StrategyVersion,
        instruments: tuple[Instrument, ...],
        position_sizing_mode: PositionSizingMode | None = None,
    ) -> None:
        self._strategy_version = strategy_version
        self._instruments = instruments
        self._position_sizing_mode = position_sizing_mode

    def evaluate(
        self,
        intent: OrderIntent,
        *,
        timestamp: datetime,
        portfolio: BacktestPortfolioSnapshot,
    ) -> BacktestRiskEvaluation:
        if intent.strategy_id != str(self._strategy_version.strategy_id):
            return self._reject(intent, timestamp, BacktestRiskRejectCode.OUT_OF_SCOPE)
        matches = tuple(
            item for item in self._instruments if item.symbol == intent.symbol
        )
        if len(matches) != 1:
            return self._reject(intent, timestamp, BacktestRiskRejectCode.OUT_OF_SCOPE)
        instrument = matches[0]
        expected_intent = (
            OrderIntentType.TARGET_PERCENT
            if self._position_sizing_mode is PositionSizingMode.TARGET_PERCENT
            else OrderIntentType.QUANTITY
        )
        if intent.intent_type is not expected_intent:
            return self._reject(
                intent, timestamp, BacktestRiskRejectCode.UNSUPPORTED_INTENT_TYPE
            )
        if intent.order_type is not OrderType.MARKET:
            return self._reject(
                intent, timestamp, BacktestRiskRejectCode.UNSUPPORTED_ORDER_TYPE
            )
        if intent.intent_type is OrderIntentType.QUANTITY:
            if intent.quantity is None or intent.quantity <= Decimal("0"):
                return self._reject(
                    intent, timestamp, BacktestRiskRejectCode.INVALID_QUANTITY
                )
            position = portfolio.get_position(intent.symbol, instrument.exchange)
            if intent.side is Side.BUY:
                if portfolio.cash <= Decimal("0"):
                    return self._reject(
                        intent, timestamp, BacktestRiskRejectCode.INSUFFICIENT_CASH
                    )
            elif position is None:
                return self._reject(
                    intent, timestamp, BacktestRiskRejectCode.SHORT_SELLING_NOT_ALLOWED
                )
            elif intent.quantity > position.quantity:
                return self._reject(
                    intent, timestamp, BacktestRiskRejectCode.INSUFFICIENT_POSITION
                )
        elif intent.target_percent is None:
            return self._reject(
                intent, timestamp, BacktestRiskRejectCode.INVALID_QUANTITY
            )
        decision = RiskDecision(
            order_intent_id=intent.order_intent_id,
            decision=RiskDecisionType.PASS,
            timestamp=timestamp,
            reason="BACKTEST_RISK_PASS",
        )
        return BacktestRiskEvaluation(
            decision=decision,
            instrument=instrument,
            reject_code=None,
        )

    @staticmethod
    def _reject(
        intent: OrderIntent,
        timestamp: datetime,
        code: BacktestRiskRejectCode,
    ) -> BacktestRiskEvaluation:
        return BacktestRiskEvaluation(
            decision=RiskDecision(
                order_intent_id=intent.order_intent_id,
                decision=RiskDecisionType.REJECT,
                timestamp=timestamp,
                reason=code.value,
            ),
            instrument=None,
            reject_code=code,
        )
