"""Explicit Decimal-only execution-cost assumptions and deterministic models."""

import hashlib
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Literal, Protocol, Self

from pydantic import Field, field_validator, model_validator

from quantos.core.enums import Side
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.core.types import NonNegativeDecimal, PositiveDecimal, UtcDateTime
from quantos.data.snapshot.hashing import canonical_json_bytes

ZERO = Decimal("0")
BPS_DENOMINATOR = Decimal("10000")
EXECUTION_COST_MODEL_VERSION: Literal[1] = 1


class CommissionModelType(StrEnum):
    """Controlled commission formulas supported by the simulator."""

    NONE = "none"
    PROPORTIONAL = "proportional"


class SlippageModelType(StrEnum):
    """Controlled directional slippage formulas supported by the simulator."""

    NONE = "none"
    BPS = "bps"


def _reject_float(value: object, field_name: str) -> object:
    if isinstance(value, (float, bool)):
        raise ValueError(f"{field_name} must use Decimal-compatible input, not float")
    return value


class CommissionSpec(DomainModel):
    """One explicit symmetric commission assumption expressed as a ratio."""

    model_type: CommissionModelType = CommissionModelType.NONE
    rate: Decimal = ZERO

    @field_validator("rate", mode="before")
    @classmethod
    def validate_decimal_input(cls, value: object) -> object:
        return _reject_float(value, "commission rate")

    @model_validator(mode="after")
    def validate_rate(self) -> Self:
        if not self.rate.is_finite() or self.rate < ZERO or self.rate >= Decimal("1"):
            raise ValueError("commission rate must satisfy 0 <= rate < 1")
        if self.model_type is CommissionModelType.NONE and self.rate != ZERO:
            raise ValueError("NONE commission requires a zero rate")
        return self


class SlippageSpec(DomainModel):
    """One explicit adverse slippage assumption expressed in basis points."""

    model_type: SlippageModelType = SlippageModelType.NONE
    bps: Decimal = ZERO

    @field_validator("bps", mode="before")
    @classmethod
    def validate_decimal_input(cls, value: object) -> object:
        return _reject_float(value, "slippage bps")

    @model_validator(mode="after")
    def validate_bps(self) -> Self:
        if not self.bps.is_finite() or self.bps < ZERO:
            raise ValueError("slippage bps must be non-negative")
        if self.bps >= BPS_DENOMINATOR:
            raise ValueError("slippage bps must keep SELL fill prices positive")
        if self.model_type is SlippageModelType.NONE and self.bps != ZERO:
            raise ValueError("NONE slippage requires zero bps")
        return self


class ExecutionCostConfig(DomainModel):
    """Frozen behavioral input selecting only trusted built-in cost models."""

    model_version: Literal[1] = EXECUTION_COST_MODEL_VERSION
    commission: CommissionSpec = Field(default_factory=CommissionSpec)
    slippage: SlippageSpec = Field(default_factory=SlippageSpec)

    @classmethod
    def zero(cls) -> "ExecutionCostConfig":
        return cls()


def execution_cost_document(config: ExecutionCostConfig) -> dict[str, object]:
    """Canonical, order-independent execution-cost behavior document."""
    return {
        "commission_model": config.commission.model_type.value,
        "commission_rate": _canonical_decimal(config.commission.rate),
        "model_version": config.model_version,
        "slippage_bps": _canonical_decimal(config.slippage.bps),
        "slippage_model": config.slippage.model_type.value,
    }


def _canonical_decimal(value: Decimal) -> str:
    """Ignore storage-only Decimal scale while preserving exact value."""
    if value == ZERO:
        return "0"
    return format(value.normalize(), "f")


def compute_execution_cost_hash(config: ExecutionCostConfig) -> str:
    return hashlib.sha256(
        canonical_json_bytes(execution_cost_document(config))
    ).hexdigest()


ZERO_EXECUTION_COST_HASH = compute_execution_cost_hash(ExecutionCostConfig.zero())


class ExecutionCostProvenance(DomainModel):
    """Complete versioned cost identity persisted with every backtest run."""

    model_version: Literal[1] = EXECUTION_COST_MODEL_VERSION
    execution_cost_hash: Sha256Hex
    commission_model: CommissionModelType
    commission_rate: Decimal
    slippage_model: SlippageModelType
    slippage_bps: Decimal

    @classmethod
    def from_config(cls, config: ExecutionCostConfig) -> "ExecutionCostProvenance":
        return cls(
            model_version=config.model_version,
            execution_cost_hash=compute_execution_cost_hash(config),
            commission_model=config.commission.model_type,
            commission_rate=config.commission.rate,
            slippage_model=config.slippage.model_type,
            slippage_bps=config.slippage.bps,
        )

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        config = ExecutionCostConfig(
            model_version=self.model_version,
            commission=CommissionSpec(
                model_type=self.commission_model,
                rate=self.commission_rate,
            ),
            slippage=SlippageSpec(
                model_type=self.slippage_model,
                bps=self.slippage_bps,
            ),
        )
        if self.execution_cost_hash != compute_execution_cost_hash(config):
            raise ValueError("execution cost provenance hash is inconsistent")
        return self


class SimulatedFill(DomainModel):
    """Auditable execution fact separating reference and simulated prices."""

    side: Side
    reference_price: PositiveDecimal
    fill_price: PositiveDecimal
    quantity: PositiveDecimal
    gross_trade_value: PositiveDecimal
    commission: NonNegativeDecimal
    slippage_amount: NonNegativeDecimal
    timestamp: UtcDateTime

    @model_validator(mode="after")
    def validate_math(self) -> Self:
        if self.gross_trade_value != self.quantity * self.fill_price:
            raise ValueError("gross trade value does not match fill price")
        expected_slippage = (
            (self.fill_price - self.reference_price) * self.quantity
            if self.side is Side.BUY
            else (self.reference_price - self.fill_price) * self.quantity
        )
        if expected_slippage < ZERO or self.slippage_amount != expected_slippage:
            raise ValueError("slippage must move price against the trading side")
        return self


class CommissionModel(Protocol):
    def calculate(
        self, *, side: Side, quantity: Decimal, fill_price: Decimal
    ) -> Decimal: ...


class SlippageModel(Protocol):
    def apply(self, *, side: Side, reference_price: Decimal) -> Decimal: ...


@dataclass(frozen=True, slots=True)
class NoCommissionModel:
    def calculate(
        self, *, side: Side, quantity: Decimal, fill_price: Decimal
    ) -> Decimal:
        return ZERO


@dataclass(frozen=True, slots=True)
class ProportionalCommissionModel:
    rate: Decimal

    def calculate(
        self, *, side: Side, quantity: Decimal, fill_price: Decimal
    ) -> Decimal:
        return quantity * fill_price * self.rate


@dataclass(frozen=True, slots=True)
class NoSlippageModel:
    def apply(self, *, side: Side, reference_price: Decimal) -> Decimal:
        return reference_price


@dataclass(frozen=True, slots=True)
class BpsSlippageModel:
    bps: Decimal

    def apply(self, *, side: Side, reference_price: Decimal) -> Decimal:
        rate = self.bps / BPS_DENOMINATOR
        multiplier = Decimal("1") + rate if side is Side.BUY else Decimal("1") - rate
        return reference_price * multiplier


@dataclass(frozen=True, slots=True)
class ExecutionCostModels:
    commission: CommissionModel
    slippage: SlippageModel
    provenance: ExecutionCostProvenance

    def simulate_fill(
        self,
        *,
        side: Side,
        reference_price: Decimal,
        quantity: Decimal,
        timestamp: object,
    ) -> SimulatedFill:
        from datetime import datetime

        assert isinstance(timestamp, datetime)
        fill_price = self.slippage.apply(
            side=side,
            reference_price=reference_price,
        )
        commission = self.commission.calculate(
            side=side,
            quantity=quantity,
            fill_price=fill_price,
        )
        slippage_amount = (
            (fill_price - reference_price) * quantity
            if side is Side.BUY
            else (reference_price - fill_price) * quantity
        )
        return SimulatedFill(
            side=side,
            reference_price=reference_price,
            fill_price=fill_price,
            quantity=quantity,
            gross_trade_value=quantity * fill_price,
            commission=commission,
            slippage_amount=slippage_amount,
            timestamp=timestamp,
        )


class ExecutionCostModelFactory:
    """Build fresh stateless models from controlled enum-based configuration."""

    @staticmethod
    def create(config: ExecutionCostConfig) -> ExecutionCostModels:
        if config.commission.model_type is CommissionModelType.NONE:
            commission: CommissionModel = NoCommissionModel()
        else:
            commission = ProportionalCommissionModel(config.commission.rate)
        if config.slippage.model_type is SlippageModelType.NONE:
            slippage: SlippageModel = NoSlippageModel()
        else:
            slippage = BpsSlippageModel(config.slippage.bps)
        return ExecutionCostModels(
            commission=commission,
            slippage=slippage,
            provenance=ExecutionCostProvenance.from_config(config),
        )
