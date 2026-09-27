"""Normalize OrderIntent semantics for risk evaluation without creating orders."""

from decimal import Decimal

from quantos.core.enums import OrderIntentType, Side
from quantos.core.models import OrderIntent, PortfolioSnapshot
from quantos.risk.models import ApprovedMarketContext, NormalizedOrderIntent

ZERO = Decimal("0")


class IntentNormalizationError(ValueError):
    """Fail-safe normalization error for missing or ambiguous inputs."""


class IntentNormalizationService:
    """Convert three intent types into one precise risk-facing representation."""

    def normalize(
        self,
        *,
        intent: OrderIntent,
        portfolio: PortfolioSnapshot,
        market_context: ApprovedMarketContext,
    ) -> NormalizedOrderIntent:
        if market_context.symbol != intent.symbol:
            raise IntentNormalizationError("approved market context symbol differs")
        positions = tuple(
            item for item in portfolio.positions if item.symbol == intent.symbol
        )
        if len(positions) > 1:
            raise IntentNormalizationError("portfolio has ambiguous symbol positions")
        current_quantity = positions[0].quantity if positions else ZERO
        current_value = current_quantity * market_context.reference_price
        current_percent = (
            None
            if portfolio.total_equity == ZERO
            else current_value / portfolio.total_equity
        )

        desired_quantity: Decimal | None = None
        desired_target_percent: Decimal | None = None
        delta_percent: Decimal | None = None

        if intent.intent_type is OrderIntentType.QUANTITY:
            if intent.quantity is None:
                raise IntentNormalizationError("QUANTITY intent lacks quantity")
            signed_delta = (
                intent.quantity if intent.side is Side.BUY else -intent.quantity
            )
            desired_quantity = current_quantity + signed_delta
        elif intent.intent_type is OrderIntentType.TARGET_POSITION:
            if intent.target_quantity is None:
                raise IntentNormalizationError(
                    "TARGET_POSITION intent lacks target quantity"
                )
            desired_quantity = intent.target_quantity
            signed_delta = desired_quantity - current_quantity
        else:
            if intent.target_percent is None:
                raise IntentNormalizationError(
                    "TARGET_PERCENT intent lacks target percent"
                )
            if portfolio.total_equity == ZERO:
                raise IntentNormalizationError(
                    "TARGET_PERCENT normalization requires non-zero equity"
                )
            desired_target_percent = intent.target_percent
            desired_value = portfolio.total_equity * desired_target_percent
            desired_quantity = desired_value / market_context.reference_price
            signed_delta = desired_quantity - current_quantity
            assert current_percent is not None
            delta_percent = desired_target_percent - current_percent

        return NormalizedOrderIntent(
            order_intent_id=intent.order_intent_id,
            symbol=intent.symbol,
            source_intent_type=intent.intent_type.value,
            desired_quantity=desired_quantity,
            desired_target_percent=desired_target_percent,
            current_quantity=current_quantity,
            current_percent=current_percent,
            delta_quantity=signed_delta,
            delta_percent=delta_percent,
            reference_price=market_context.reference_price,
        )
