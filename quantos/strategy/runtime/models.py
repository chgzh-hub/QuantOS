"""Immutable contracts for trusted strategy runtime registration."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol
from uuid import UUID

from pydantic import ConfigDict, Field, StrictBool, StrictInt

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import (
    GitCommitHex,
    SemanticVersion,
    Sha256Hex,
    StrategyCode,
)

if TYPE_CHECKING:
    from quantos.backtest.strategy import BacktestStrategy


class StrategyParameters(DomainModel):
    """Base for frozen, strict, runtime-specific parameter models."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class StrategyFactoryProtocol(Protocol):
    """Construct a fresh trusted strategy from validated typed parameters."""

    def __call__(self, parameters: StrategyParameters) -> BacktestStrategy: ...


class StrategyRuntimeIdentity(DomainModel):
    """Exact identity of one trusted Python runtime contract."""

    runtime_id: StrategyCode
    runtime_version: SemanticVersion


class StrategyRuntimeCapabilities(DomainModel):
    """Declared runtime contract; this is not a Python security sandbox."""

    supports_history: StrictBool = False
    supports_indicators: StrictBool = False
    emits_signals: StrictBool = False
    emits_order_intents: StrictBool = False


class StrategyHistoryRequirement(DomainModel):
    """Hard warmup requirement checked without expanding a Snapshot."""

    minimum_history_bars: StrictInt = Field(default=0, ge=0)


class StrategyRuntimeBinding(DomainModel):
    """Resolved governance-to-runtime binding used by the factory."""

    strategy_code: StrategyCode
    strategy_version: SemanticVersion
    runtime_id: StrategyCode
    runtime_version: SemanticVersion
    parameter_schema_version: StrictInt = Field(ge=1)


class StrategyRuntimeProvenance(DomainModel):
    """Complete immutable provenance for one created runtime instance."""

    strategy_id: UUID
    strategy_code: StrategyCode
    strategy_version: SemanticVersion
    strategy_spec_hash: Sha256Hex
    strategy_code_hash: Sha256Hex
    git_commit: GitCommitHex
    runtime_id: StrategyCode
    runtime_version: SemanticVersion
    parameter_schema_version: StrictInt = Field(ge=1)
    runtime_parameter_hash: Sha256Hex


@dataclass(frozen=True, slots=True)
class StrategyRuntimeDefinition:
    """One immutable explicit registration of trusted application code."""

    strategy_code: str
    runtime_id: str
    runtime_version: str
    parameter_schema_version: int
    parameter_model: type[StrategyParameters]
    factory: StrategyFactoryProtocol
    capabilities: StrategyRuntimeCapabilities
    history_requirement: StrategyHistoryRequirement

    def __post_init__(self) -> None:
        StrategyRuntimeBinding(
            strategy_code=self.strategy_code,
            strategy_version="0.0.0",
            runtime_id=self.runtime_id,
            runtime_version=self.runtime_version,
            parameter_schema_version=self.parameter_schema_version,
        )
        if not issubclass(self.parameter_model, StrategyParameters):
            raise TypeError("parameter_model must inherit StrategyParameters")
        if not callable(self.factory):
            raise TypeError("factory must be callable")
        if (
            self.capabilities.supports_indicators
            and not self.capabilities.supports_history
        ):
            raise ValueError("Indicator capability requires history capability")


@dataclass(frozen=True, slots=True)
class CreatedStrategyRuntime:
    """Fresh strategy object plus immutable bound runtime facts."""

    strategy: BacktestStrategy
    parameters: StrategyParameters
    provenance: StrategyRuntimeProvenance
    capabilities: StrategyRuntimeCapabilities
    history_requirement: StrategyHistoryRequirement
