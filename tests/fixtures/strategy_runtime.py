"""Synthetic test-only runtimes for governed runtime infrastructure tests."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from pydantic import Field

from quantos.backtest import BacktestContext, BacktestStrategy
from quantos.core.enums import (
    AssetType,
    StrategyParameterType,
    StrategyStatus,
    Timeframe,
)
from quantos.core.models import (
    Bar,
    FrequencySpec,
    ParameterSpec,
    Strategy,
    StrategyRuntimeSpec,
    StrategySpecification,
    StrategyVersion,
    UniverseSpec,
)
from quantos.core.strategy_hashing import hash_strategy_specification
from quantos.persistence.repositories import (
    StrategyRepository,
    StrategySpecificationRepository,
)
from quantos.strategy.runtime import (
    StrategyHistoryRequirement,
    StrategyParameters,
    StrategyRuntimeCapabilities,
    StrategyRuntimeDefinition,
)

STRATEGY_ID = UUID("00000000-0000-0000-0000-000000000021")
VERSION_ID = UUID("00000000-0000-0000-0000-000000000121")
GIT_COMMIT = "a" * 40
CODE_HASH = "b" * 64


class CountingTestParameters(StrategyParameters):
    """Strict synthetic behavior parameters with no investment meaning."""

    counter_limit: int = Field(gt=0, le=100)
    decimal_value: Decimal = Field(ge=Decimal("0"))
    enabled: bool
    label: str = Field(min_length=1, max_length=32)


class CountingTestRuntime:
    """Mutable per-run counter used only to test instance isolation."""

    def __init__(self, parameters: CountingTestParameters) -> None:
        self.parameters = parameters
        self.counter = 0
        self.started = False
        self.finished = False

    async def on_start(self, context: BacktestContext) -> None:
        self.started = True

    async def on_bar(self, context: BacktestContext, bar: Bar) -> None:
        if self.parameters.enabled and self.counter < self.parameters.counter_limit:
            self.counter += 1

    async def on_finish(self, context: BacktestContext) -> None:
        self.finished = True


def counting_factory(parameters: StrategyParameters) -> BacktestStrategy:
    if not isinstance(parameters, CountingTestParameters):
        raise TypeError("Counting runtime requires CountingTestParameters")
    return CountingTestRuntime(parameters)


def make_parameters(
    *,
    counter_limit: int = 3,
    decimal_value: str | Decimal = "1.2500",
    enabled: bool = True,
    label: str = "synthetic",
) -> tuple[ParameterSpec, ...]:
    return (
        ParameterSpec(
            name="counter_limit",
            parameter_type=StrategyParameterType.INTEGER,
            value=counter_limit,
            minimum=Decimal("1"),
            maximum=Decimal("100"),
        ),
        ParameterSpec(
            name="decimal_value",
            parameter_type=StrategyParameterType.DECIMAL,
            value=decimal_value,
            minimum=Decimal("0"),
        ),
        ParameterSpec(
            name="enabled",
            parameter_type=StrategyParameterType.BOOLEAN,
            value=enabled,
        ),
        ParameterSpec(
            name="label",
            parameter_type=StrategyParameterType.STRING,
            value=label,
        ),
    )


def make_strategy() -> Strategy:
    return Strategy(
        strategy_id=STRATEGY_ID,
        strategy_code="synthetic_counter",
        name="Synthetic Counter Test Runtime",
        created_at=datetime(2026, 9, 5, tzinfo=timezone.utc),
    )


def make_specification(
    *,
    runtime_id: str = "synthetic_counter_runtime",
    runtime_version: str = "1.0.0",
    parameter_schema_version: int = 1,
    parameters: tuple[ParameterSpec, ...] | None = None,
) -> StrategySpecification:
    return StrategySpecification(
        strategy_id=STRATEGY_ID,
        version="2.3.0",
        hypothesis="Synthetic runtime infrastructure validation only.",
        universe=UniverseSpec(asset_types=(AssetType.ETF,), symbols=("TEST_A",)),
        frequency=FrequencySpec(bar=Timeframe.ONE_DAY),
        runtime=StrategyRuntimeSpec(
            runtime_id=runtime_id,
            runtime_version=runtime_version,
            parameter_schema_version=parameter_schema_version,
        ),
        parameters=make_parameters() if parameters is None else parameters,
        created_at=datetime(2026, 9, 5, tzinfo=timezone.utc),
    )


def make_version(
    specification: StrategySpecification | None = None,
) -> StrategyVersion:
    selected = specification or make_specification()
    return StrategyVersion(
        strategy_version_id=VERSION_ID,
        strategy_id=STRATEGY_ID,
        version=selected.version,
        status=StrategyStatus.TESTING,
        spec_hash=hash_strategy_specification(selected),
        code_hash=CODE_HASH,
        git_commit=GIT_COMMIT,
    )


def make_definition(
    *,
    runtime_version: str = "1.0.0",
    capabilities: StrategyRuntimeCapabilities | None = None,
    minimum_history_bars: int = 0,
) -> StrategyRuntimeDefinition:
    return StrategyRuntimeDefinition(
        strategy_code="synthetic_counter",
        runtime_id="synthetic_counter_runtime",
        runtime_version=runtime_version,
        parameter_schema_version=1,
        parameter_model=CountingTestParameters,
        factory=counting_factory,
        capabilities=capabilities
        or StrategyRuntimeCapabilities(
            supports_history=True,
            supports_indicators=True,
        ),
        history_requirement=StrategyHistoryRequirement(
            minimum_history_bars=minimum_history_bars
        ),
    )


class MemoryStrategyRepository(StrategyRepository):
    def __init__(self, strategies: tuple[Strategy, ...]) -> None:
        self._items = {item.strategy_id: item for item in strategies}

    async def add(self, entity: Strategy) -> Strategy:
        self._items[entity.strategy_id] = entity
        return entity

    async def get_by_id(self, strategy_id: UUID) -> Strategy | None:
        return self._items.get(strategy_id)

    async def get_by_code(self, strategy_code: str) -> Strategy | None:
        return next(
            (
                item
                for item in self._items.values()
                if item.strategy_code == strategy_code
            ),
            None,
        )

    async def list(self) -> list[Strategy]:
        return list(self._items.values())


class MemoryStrategySpecificationRepository(StrategySpecificationRepository):
    def __init__(
        self,
        specifications: tuple[tuple[UUID, StrategySpecification], ...],
    ) -> None:
        self._items = dict(specifications)

    async def add(
        self,
        strategy_version_id: UUID,
        entity: StrategySpecification,
        specification_hash: str,
    ) -> StrategySpecification:
        if hash_strategy_specification(entity) != specification_hash:
            raise ValueError("Test specification hash mismatch")
        self._items[strategy_version_id] = entity
        return entity

    async def get_by_strategy_version(
        self, strategy_version_id: UUID
    ) -> StrategySpecification | None:
        return self._items.get(strategy_version_id)
