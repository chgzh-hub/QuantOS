"""Deterministic Decimal-only portfolio valuation engine."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from quantos.core.enums import PositionSide
from quantos.core.models import PortfolioSnapshot, Position
from quantos.portfolio.enums import (
    EquityStatus,
    MarkConflictStatus,
    MarkStalenessStatus,
    PortfolioValuationErrorCode,
    PortfolioValuationPolicyStatus,
    RatioStatus,
    UnrealizedPnLConsistency,
)
from quantos.portfolio.errors import PortfolioValuationError
from quantos.portfolio.models import (
    CashBalance,
    PortfolioMarketContext,
    PortfolioMarketMark,
    PortfolioValuation,
    PortfolioValuationPolicy,
    PositionValuation,
    finalize_portfolio_valuation,
    portfolio_semantic_hash,
)

ZERO = Decimal("0")
ONE_MILLION = Decimal("1000000")


class PortfolioValuationEngine:
    """Value supplied state only; never fetch, trade, approve, or mutate a Broker."""

    def validate_snapshot_consistency(self, snapshot: PortfolioSnapshot) -> None:
        keys = tuple((item.symbol, item.position_side) for item in snapshot.positions)
        if len(set(keys)) != len(keys):
            raise PortfolioValuationError(
                PortfolioValuationErrorCode.DUPLICATE_POSITION_STATE,
                "A symbol and position-side pair appears more than once.",
            )
        for position in snapshot.positions:
            self._validate_position(position)
        source_market = sum(
            (item.quantity * item.market_price for item in snapshot.positions),
            start=ZERO,
        )
        source_unrealized = sum(
            (item.unrealized_pnl for item in snapshot.positions), start=ZERO
        )
        if (
            snapshot.market_value != source_market
            or snapshot.total_equity != snapshot.cash + source_market
            or snapshot.unrealized_pnl != source_unrealized
        ):
            raise PortfolioValuationError(
                PortfolioValuationErrorCode.INVALID_POSITION_STATE,
                "Source snapshot aggregate facts are inconsistent.",
            )

    def value(
        self,
        *,
        snapshot: PortfolioSnapshot,
        cash: CashBalance,
        market_context: PortfolioMarketContext,
        policy: PortfolioValuationPolicy,
        valuation_timestamp: datetime,
    ) -> PortfolioValuation:
        self.validate_snapshot_consistency(snapshot)
        if policy.status is not PortfolioValuationPolicyStatus.TESTING:
            raise PortfolioValuationError(
                PortfolioValuationErrorCode.VALUATION_POLICY_MISMATCH,
                "M3-02 accepts TESTING valuation policy only.",
            )
        if (
            valuation_timestamp.tzinfo is None
            or valuation_timestamp.utcoffset() is None
        ):
            raise PortfolioValuationError(
                PortfolioValuationErrorCode.INVALID_POSITION_STATE,
                "Valuation timestamp must be timezone-aware.",
            )
        if valuation_timestamp < snapshot.timestamp:
            raise PortfolioValuationError(
                PortfolioValuationErrorCode.VALUATION_TIMESTAMP_BEFORE_SNAPSHOT,
                "Valuation timestamp cannot precede the source snapshot.",
            )
        if cash.total_cash != snapshot.cash:
            raise PortfolioValuationError(
                PortfolioValuationErrorCode.CASH_STATE_MISMATCH,
                "Cash facts differ from the source snapshot.",
            )
        if cash.currency != policy.valuation_currency:
            raise PortfolioValuationError(
                PortfolioValuationErrorCode.FX_CONTEXT_REQUIRED,
                "Cash currency requires an explicit FX context.",
            )

        ordered_positions = tuple(
            sorted(
                snapshot.positions,
                key=lambda item: (item.symbol, item.position_side.value),
            )
        )
        preliminary = tuple(
            self._value_position(
                position=position,
                mark=self._select_mark(position, market_context),
                policy=policy,
                valuation_timestamp=valuation_timestamp,
            )
            for position in ordered_positions
        )
        total_market_value = sum(
            (item.market_value for item in preliminary), start=ZERO
        )
        equity = cash.total_cash + total_market_value
        gross = sum((abs(item.market_value) for item in preliminary), start=ZERO)
        net = total_market_value
        unrealized = sum((item.unrealized_pnl for item in preliminary), start=ZERO)
        if equity == ZERO:
            ratio_status = RatioStatus.ZERO_EQUITY_RATIO_UNDEFINED
            gross_ratio = None
            net_ratio = None
            positions = preliminary
            equity_status = EquityStatus.ZERO
        else:
            ratio_status = RatioStatus.DEFINED
            gross_ratio = gross / abs(equity)
            net_ratio = net / equity
            positions = tuple(
                item.model_copy(
                    update={
                        "signed_weight": item.market_value / equity,
                        "absolute_weight": abs(item.market_value) / abs(equity),
                    }
                )
                for item in preliminary
            )
            equity_status = (
                EquityStatus.POSITIVE if equity > ZERO else EquityStatus.NEGATIVE
            )

        source_snapshot_hash = portfolio_semantic_hash(
            {
                **snapshot.model_dump(mode="json", exclude={"positions"}),
                "positions": [
                    item.model_dump(mode="json") for item in ordered_positions
                ],
            }
        )
        snapshot_hash = portfolio_semantic_hash(
            {
                "portfolio_id": str(snapshot.portfolio_id),
                "valuation_timestamp": valuation_timestamp.isoformat(),
                "cash": cash.model_dump(mode="json"),
                "positions": [
                    item.model_dump(mode="json") for item in ordered_positions
                ],
                "market_context_hash": market_context.context_hash,
                "policy_hash": policy.policy_hash,
                "source_realized_pnl": str(snapshot.realized_pnl),
            }
        )
        values: dict[str, object] = {
            "portfolio_id": snapshot.portfolio_id,
            "source_snapshot_hash": source_snapshot_hash,
            "snapshot_hash": snapshot_hash,
            "cash": cash,
            "valuation_currency": policy.valuation_currency,
            "positions": positions,
            "total_market_value": total_market_value,
            "equity": equity,
            "nav": equity,
            "realized_pnl": snapshot.realized_pnl,
            "unrealized_pnl": unrealized,
            "gross_exposure": gross,
            "net_exposure": net,
            "gross_exposure_ratio": gross_ratio,
            "net_exposure_ratio": net_ratio,
            "equity_status": equity_status,
            "ratio_status": ratio_status,
            "valuation_timestamp": valuation_timestamp,
            "market_context_id": market_context.context_id,
            "market_context_hash": market_context.context_hash,
            "policy_id": policy.policy_id,
            "policy_version": policy.version,
            "policy_hash": policy.policy_hash,
            "tax_lot_accounting": "TAX_LOT_ACCOUNTING_OUT_OF_SCOPE",
        }
        return finalize_portfolio_valuation(values)

    @staticmethod
    def _validate_position(position: Position) -> None:
        if position.market_price <= ZERO:
            raise PortfolioValuationError(
                PortfolioValuationErrorCode.INVALID_POSITION_STATE,
                "Source position market price must be positive.",
                symbol=position.symbol,
            )
        if position.position_side is PositionSide.LONG and position.quantity < ZERO:
            raise PortfolioValuationError(
                PortfolioValuationErrorCode.INVALID_POSITION_STATE,
                "LONG position has a negative quantity.",
                symbol=position.symbol,
            )
        if position.position_side is PositionSide.SHORT and position.quantity > ZERO:
            raise PortfolioValuationError(
                PortfolioValuationErrorCode.INVALID_POSITION_STATE,
                "SHORT position has a positive quantity.",
                symbol=position.symbol,
            )

    @staticmethod
    def _select_mark(
        position: Position, market_context: PortfolioMarketContext
    ) -> PortfolioMarketMark:
        candidates = tuple(
            item for item in market_context.marks if item.symbol == position.symbol
        )
        if not candidates:
            raise PortfolioValuationError(
                PortfolioValuationErrorCode.MISSING_MARK,
                "No approved mark exists for the position.",
                symbol=position.symbol,
            )
        if len(candidates) != 1:
            raise PortfolioValuationError(
                PortfolioValuationErrorCode.AMBIGUOUS_INSTRUMENT_IDENTITY,
                "Symbol maps to multiple venues; full instrument identity is required.",
                symbol=position.symbol,
            )
        return candidates[0]

    @staticmethod
    def _value_position(
        *,
        position: Position,
        mark: PortfolioMarketMark,
        policy: PortfolioValuationPolicy,
        valuation_timestamp: datetime,
    ) -> PositionValuation:
        if mark.currency != policy.valuation_currency:
            raise PortfolioValuationError(
                PortfolioValuationErrorCode.FX_CONTEXT_REQUIRED,
                "Position currency requires an explicit FX context.",
                symbol=mark.symbol,
                exchange=mark.exchange,
            )
        if mark.timestamp > valuation_timestamp:
            raise PortfolioValuationError(
                PortfolioValuationErrorCode.FUTURE_MARK,
                "Approved mark timestamp is later than valuation timestamp.",
                symbol=mark.symbol,
                exchange=mark.exchange,
            )
        age_seconds = _exact_age_seconds(valuation_timestamp, mark.timestamp)
        if policy.max_mark_age_seconds is None:
            staleness = MarkStalenessStatus.STALE_POLICY_UNSPECIFIED
        elif age_seconds > policy.max_mark_age_seconds:
            raise PortfolioValuationError(
                PortfolioValuationErrorCode.STALE_MARK,
                "Approved mark exceeds the policy's explicit maximum age.",
                symbol=mark.symbol,
                exchange=mark.exchange,
            )
        else:
            staleness = MarkStalenessStatus.CURRENT

        market_value = position.quantity * mark.price
        source_expected_unrealized = position.quantity * (
            position.market_price - position.average_price
        )
        source_consistency = (
            UnrealizedPnLConsistency.CONSISTENT
            if position.unrealized_pnl == source_expected_unrealized
            else UnrealizedPnLConsistency.SOURCE_INCONSISTENT
        )
        recalculated_unrealized = position.quantity * (
            mark.price - position.average_price
        )
        return PositionValuation(
            instrument_id=mark.instrument_id,
            symbol=mark.symbol,
            exchange=mark.exchange,
            currency=mark.currency,
            position_side=position.position_side,
            quantity=position.quantity,
            average_price=position.average_price,
            source_market_price=position.market_price,
            approved_mark_price=mark.price,
            mark_timestamp=mark.timestamp,
            mark_hash=mark.mark_hash,
            mark_staleness=staleness,
            mark_conflict=(
                MarkConflictStatus.MATCH
                if position.market_price == mark.price
                else MarkConflictStatus.APPROVED_MARK_DIFFERS
            ),
            market_value=market_value,
            realized_pnl=position.realized_pnl,
            source_unrealized_pnl=position.unrealized_pnl,
            unrealized_pnl=recalculated_unrealized,
            unrealized_pnl_consistency=source_consistency,
            signed_weight=None,
            absolute_weight=None,
        )


def _exact_age_seconds(later: datetime, earlier: datetime) -> Decimal:
    delta = later - earlier
    return (
        Decimal(delta.days) * Decimal("86400")
        + Decimal(delta.seconds)
        + Decimal(delta.microseconds) / ONE_MILLION
    )
