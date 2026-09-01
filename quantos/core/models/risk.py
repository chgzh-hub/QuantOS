"""Risk-decision facts without RiskEngine calculation logic."""

from typing import Self
from uuid import UUID, uuid4

from pydantic import Field, model_validator

from quantos.core.enums import RiskDecisionType
from quantos.core.models.base import DomainModel
from quantos.core.time import utc_now
from quantos.core.types import (
    NonEmptyStr,
    NonNegativeDecimal,
    PositiveDecimal,
    UnitDecimal,
    UtcDateTime,
)


class RiskDecision(DomainModel):
    """An auditable result that a future RiskEngine may produce."""

    risk_decision_id: UUID = Field(default_factory=uuid4)
    order_intent_id: UUID
    decision: RiskDecisionType
    timestamp: UtcDateTime = Field(default_factory=utc_now)
    reason: NonEmptyStr
    modified_quantity: PositiveDecimal | None = None
    modified_target_quantity: NonNegativeDecimal | None = None
    modified_target_percent: UnitDecimal | None = None
    modified_limit_price: PositiveDecimal | None = None

    @model_validator(mode="after")
    def validate_modifications(self) -> Self:
        """Require modifications only for an explicit MODIFY result."""
        modifications = (
            self.modified_quantity,
            self.modified_target_quantity,
            self.modified_target_percent,
            self.modified_limit_price,
        )
        has_modification = any(value is not None for value in modifications)
        if self.decision is RiskDecisionType.MODIFY and not has_modification:
            raise ValueError("MODIFY requires at least one modified value")
        if self.decision is not RiskDecisionType.MODIFY and has_modification:
            raise ValueError("modified values are only valid for MODIFY")
        return self
