"""Order intent and order fact models without execution methods."""

from typing import Self
from uuid import UUID, uuid4

from pydantic import Field, model_validator

from quantos.core.enums import OrderIntentType, OrderStatus, OrderType, Side
from quantos.core.models.base import DomainModel
from quantos.core.time import utc_now
from quantos.core.types import (
    NonEmptyStr,
    NonNegativeDecimal,
    PositiveDecimal,
    UnitDecimal,
    UtcDateTime,
)


class OrderIntent(DomainModel):
    """A typed trading intention awaiting a future risk decision."""

    order_intent_id: UUID = Field(default_factory=uuid4)
    strategy_id: NonEmptyStr
    symbol: NonEmptyStr
    side: Side
    order_type: OrderType
    intent_type: OrderIntentType
    created_at: UtcDateTime = Field(default_factory=utc_now)
    quantity: PositiveDecimal | None = None
    target_quantity: NonNegativeDecimal | None = None
    target_percent: UnitDecimal | None = None
    limit_price: PositiveDecimal | None = None

    @model_validator(mode="after")
    def validate_intent(self) -> Self:
        """Enforce one unambiguous intent value and basic price semantics."""
        intent_values = {
            OrderIntentType.QUANTITY: self.quantity,
            OrderIntentType.TARGET_POSITION: self.target_quantity,
            OrderIntentType.TARGET_PERCENT: self.target_percent,
        }
        if intent_values[self.intent_type] is None:
            raise ValueError(f"{self.intent_type.value} requires its matching value")
        if sum(value is not None for value in intent_values.values()) != 1:
            raise ValueError("only the value matching intent_type may be set")
        if self.order_type is OrderType.LIMIT and self.limit_price is None:
            raise ValueError("limit orders require limit_price")
        return self


class Order(DomainModel):
    """An immutable order-state fact without a state machine."""

    order_id: UUID = Field(default_factory=uuid4)
    order_intent_id: UUID
    strategy_id: NonEmptyStr
    symbol: NonEmptyStr
    side: Side
    order_type: OrderType
    quantity: PositiveDecimal
    filled_quantity: NonNegativeDecimal
    status: OrderStatus
    limit_price: PositiveDecimal | None = None
    created_at: UtcDateTime = Field(default_factory=utc_now)
    updated_at: UtcDateTime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def validate_order(self) -> Self:
        """Validate quantities, timestamps, and limit-order pricing."""
        if self.filled_quantity > self.quantity:
            raise ValueError("filled_quantity must not exceed quantity")
        if self.order_type is OrderType.LIMIT and self.limit_price is None:
            raise ValueError("limit orders require limit_price")
        if self.updated_at < self.created_at:
            raise ValueError("updated_at must not be earlier than created_at")
        return self
