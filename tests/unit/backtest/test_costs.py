"""Decimal-only controlled execution cost model tests."""

from datetime import datetime, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError

from quantos.backtest import (
    BpsSlippageModel,
    CommissionModelType,
    CommissionSpec,
    ExecutionCostConfig,
    ExecutionCostModelFactory,
    ExecutionCostProvenance,
    NoCommissionModel,
    NoSlippageModel,
    ProportionalCommissionModel,
    SlippageModelType,
    SlippageSpec,
    compute_execution_cost_hash,
)
from quantos.core.enums import Side

NOW = datetime(2026, 1, 5, tzinfo=timezone.utc)


def config(*, commission: str = "0.001", bps: str = "10") -> ExecutionCostConfig:
    return ExecutionCostConfig(
        commission=CommissionSpec(
            model_type=CommissionModelType.PROPORTIONAL,
            rate=Decimal(commission),
        ),
        slippage=SlippageSpec(
            model_type=SlippageModelType.BPS,
            bps=Decimal(bps),
        ),
    )


def test_none_models_are_exact_identity_and_zero() -> None:
    assert NoSlippageModel().apply(
        side=Side.BUY, reference_price=Decimal("100")
    ) == Decimal("100")
    assert NoCommissionModel().calculate(
        side=Side.SELL, quantity=Decimal("10"), fill_price=Decimal("120")
    ) == Decimal("0")


def test_proportional_buy_example_is_exact_decimal() -> None:
    fill = ExecutionCostModelFactory.create(config()).simulate_fill(
        side=Side.BUY,
        reference_price=Decimal("100"),
        quantity=Decimal("10"),
        timestamp=NOW,
    )
    assert fill.fill_price == Decimal("100.100")
    assert fill.gross_trade_value == Decimal("1001.000")
    assert fill.commission == Decimal("1.001000")
    assert fill.slippage_amount == Decimal("1.000")


def test_proportional_sell_example_is_exact_decimal() -> None:
    fill = ExecutionCostModelFactory.create(config()).simulate_fill(
        side=Side.SELL,
        reference_price=Decimal("120"),
        quantity=Decimal("10"),
        timestamp=NOW,
    )
    assert fill.fill_price == Decimal("119.880")
    assert fill.gross_trade_value == Decimal("1198.800")
    assert fill.commission == Decimal("1.198800")
    assert fill.slippage_amount == Decimal("1.200")
    assert fill.gross_trade_value - fill.commission == Decimal("1197.601200")


def test_zero_rate_builtin_models_preserve_precision() -> None:
    commission = ProportionalCommissionModel(Decimal("0"))
    slippage = BpsSlippageModel(Decimal("0"))
    price = Decimal("10.123456789012345678")
    assert slippage.apply(side=Side.SELL, reference_price=price) == price
    assert commission.calculate(
        side=Side.BUY, quantity=Decimal("3"), fill_price=price
    ) == Decimal("0E-18")


@pytest.mark.parametrize("rate", [Decimal("-0.1"), Decimal("1")])
def test_invalid_commission_rate_is_rejected(rate: Decimal) -> None:
    with pytest.raises(ValidationError):
        CommissionSpec(model_type=CommissionModelType.PROPORTIONAL, rate=rate)


@pytest.mark.parametrize("value", [0.001, True])
def test_float_or_bool_commission_is_rejected(value: object) -> None:
    with pytest.raises(ValidationError, match="not float"):
        CommissionSpec.model_validate(
            {"model_type": CommissionModelType.PROPORTIONAL, "rate": value}
        )


@pytest.mark.parametrize("bps", [Decimal("-1"), Decimal("10000")])
def test_invalid_slippage_is_rejected(bps: Decimal) -> None:
    with pytest.raises(ValidationError):
        SlippageSpec(model_type=SlippageModelType.BPS, bps=bps)


def test_none_specs_reject_nonzero_values() -> None:
    with pytest.raises(ValidationError, match="NONE commission"):
        CommissionSpec(rate=Decimal("0.1"))
    with pytest.raises(ValidationError, match="NONE slippage"):
        SlippageSpec(bps=Decimal("1"))


def test_cost_hash_is_deterministic_and_sensitive() -> None:
    original = config()
    assert compute_execution_cost_hash(original) == compute_execution_cost_hash(
        config()
    )
    assert compute_execution_cost_hash(original) != compute_execution_cost_hash(
        config(commission="0.002")
    )
    assert compute_execution_cost_hash(original) != compute_execution_cost_hash(
        config(bps="20")
    )
    provenance = ExecutionCostProvenance.from_config(original)
    assert provenance.model_version == 1
    assert provenance.execution_cost_hash == compute_execution_cost_hash(original)


def test_config_is_frozen_and_factory_returns_fresh_models() -> None:
    value = config()
    first = ExecutionCostModelFactory.create(value)
    second = ExecutionCostModelFactory.create(value)
    assert first is not second
    with pytest.raises(ValidationError, match="frozen"):
        value.commission = CommissionSpec()
