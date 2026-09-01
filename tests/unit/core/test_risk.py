"""Tests for risk-decision facts."""

from datetime import datetime
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from quantos.core.enums import RiskDecisionType
from quantos.core.models import RiskDecision


def decision(**changes: object) -> RiskDecision:
    values: dict[str, object] = {
        "order_intent_id": uuid4(),
        "decision": RiskDecisionType.PASS,
        "reason": "within declared limits",
    }
    values.update(changes)
    return RiskDecision.model_validate(values)


@pytest.mark.parametrize(
    "decision_type", [RiskDecisionType.PASS, RiskDecisionType.REJECT]
)
def test_pass_and_reject_decisions_are_valid(
    decision_type: RiskDecisionType,
) -> None:
    value = decision(decision=decision_type)

    assert isinstance(value.risk_decision_id, UUID)


def test_modify_requires_at_least_one_modified_value() -> None:
    with pytest.raises(ValidationError):
        decision(decision=RiskDecisionType.MODIFY)

    value = decision(
        decision=RiskDecisionType.MODIFY,
        modified_quantity="5",
    )
    assert value.modified_quantity is not None


def test_non_modify_rejects_modified_values() -> None:
    with pytest.raises(ValidationError):
        decision(modified_limit_price="10")


def test_risk_decision_rejects_naive_timestamp() -> None:
    with pytest.raises(ValidationError):
        decision(timestamp=datetime(2026, 1, 1))
