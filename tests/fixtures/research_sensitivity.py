"""Explicit 4/5/6 governed neighborhood over the M1-04 synthetic windows."""

from dataclasses import dataclass
from pathlib import Path
from typing import cast
from uuid import UUID

from quantos.core.enums import AdjustmentType, StrategyStatus
from quantos.core.models import Strategy, StrategySpecification, StrategyVersion
from quantos.core.strategy_hashing import hash_strategy_specification
from quantos.research.sensitivity_models import (
    ParameterPerturbation,
    ParameterSensitivityExperiment,
    ParameterSensitivityPlan,
    PerturbationRole,
    SensitivityParameter,
    SensitivityStrategyReference,
)
from quantos.strategy.research import (
    RESEARCH_RUNTIME_VERSION,
    SIMPLE_TREND_FILTER_CODE,
    register_research_strategies,
    simple_trend_filter_specification,
)
from quantos.strategy.runtime import (
    StrategyParameterBinder,
    StrategyRuntimeRegistry,
)
from tests.fixtures.research_validation import validation_governance
from tests.fixtures.research_walk_forward import (
    WalkForwardDatasetFixture,
    create_walk_forward_dataset,
)


@dataclass(frozen=True, slots=True)
class SensitivityGovernanceFixture:
    strategies: tuple[Strategy, Strategy]
    versions: tuple[StrategyVersion, StrategyVersion, StrategyVersion, StrategyVersion]
    specifications: tuple[
        StrategySpecification,
        StrategySpecification,
        StrategySpecification,
        StrategySpecification,
    ]

    @property
    def benchmark_version(self) -> StrategyVersion:
        return self.versions[0]

    @property
    def variant_versions(
        self,
    ) -> tuple[StrategyVersion, StrategyVersion, StrategyVersion]:
        return self.versions[1:]

    @property
    def variant_specifications(
        self,
    ) -> tuple[StrategySpecification, StrategySpecification, StrategySpecification]:
        return self.specifications[1:]


@dataclass(frozen=True, slots=True)
class SensitivityFixture:
    dataset: WalkForwardDatasetFixture
    governance: SensitivityGovernanceFixture
    plan: ParameterSensitivityPlan
    experiment: ParameterSensitivityExperiment


def sensitivity_governance() -> SensitivityGovernanceFixture:
    base = validation_governance()
    benchmark, strategy = base.strategies
    benchmark_version = base.benchmark_version
    benchmark_specification = base.specifications[0]
    specifications = tuple(
        simple_trend_filter_specification(
            strategy_id=strategy.strategy_id,
            sma_period=period,
            version=f"{period}.0.0",
        )
        for period in (4, 5, 6)
    )
    versions = tuple(
        StrategyVersion(
            strategy_version_id=UUID(int=2500 + period),
            strategy_id=strategy.strategy_id,
            version=specification.version,
            status=StrategyStatus.TESTING,
            spec_hash=hash_strategy_specification(specification),
            code_hash="f" * 64,
            git_commit="e" * 40,
        )
        for period, specification in zip((4, 5, 6), specifications, strict=True)
    )
    return SensitivityGovernanceFixture(
        strategies=(benchmark, strategy),
        versions=cast(
            tuple[
                StrategyVersion,
                StrategyVersion,
                StrategyVersion,
                StrategyVersion,
            ],
            (benchmark_version, *versions),
        ),
        specifications=cast(
            tuple[
                StrategySpecification,
                StrategySpecification,
                StrategySpecification,
                StrategySpecification,
            ],
            (benchmark_specification, *specifications),
        ),
    )


def _perturbations() -> tuple[
    ParameterPerturbation,
    ParameterPerturbation,
    ParameterPerturbation,
]:
    return cast(
        tuple[
            ParameterPerturbation,
            ParameterPerturbation,
            ParameterPerturbation,
        ],
        tuple(
            ParameterPerturbation(
                label=role.value.upper(),
                parameter_name=SensitivityParameter.SMA_PERIOD,
                role=role,
                value=value,
                ordinal=ordinal,
            )
            for ordinal, (role, value) in enumerate(
                zip(
                    (
                        PerturbationRole.LOWER,
                        PerturbationRole.BASELINE,
                        PerturbationRole.UPPER,
                    ),
                    (4, 5, 6),
                    strict=True,
                ),
                start=1,
            )
        ),
    )


def _references(
    governance: SensitivityGovernanceFixture,
) -> tuple[
    SensitivityStrategyReference,
    SensitivityStrategyReference,
    SensitivityStrategyReference,
]:
    registry = register_research_strategies(StrategyRuntimeRegistry())
    definition = registry.get(SIMPLE_TREND_FILTER_CODE, RESEARCH_RUNTIME_VERSION)
    binder = StrategyParameterBinder()
    return cast(
        tuple[
            SensitivityStrategyReference,
            SensitivityStrategyReference,
            SensitivityStrategyReference,
        ],
        tuple(
            SensitivityStrategyReference(
                role=role,
                strategy_version_id=version.strategy_version_id,
                strategy_spec_hash=hash_strategy_specification(specification),
                runtime_parameter_hash=binder.bind(
                    specification, definition
                ).parameter_hash,
            )
            for role, version, specification in zip(
                (
                    PerturbationRole.LOWER,
                    PerturbationRole.BASELINE,
                    PerturbationRole.UPPER,
                ),
                governance.variant_versions,
                governance.variant_specifications,
                strict=True,
            )
        ),
    )


async def create_sensitivity_fixture(
    root: Path,
    *,
    adjustment: AdjustmentType = AdjustmentType.NONE,
) -> SensitivityFixture:
    dataset = await create_walk_forward_dataset(root, adjustment=adjustment)
    governance = sensitivity_governance()
    plan = ParameterSensitivityPlan.create(
        name="M1-05 fixed three-point sma_period neighborhood",
        created_by="human:test-researcher",
        perturbations=_perturbations(),
        strategy_references=_references(governance),
        benchmark_version_id=governance.benchmark_version.strategy_version_id,
        base_strategy_id=governance.strategies[1].strategy_id,
        base_strategy_version_id=(governance.variant_versions[1].strategy_version_id),
        walk_forward_plan=dataset.plan,
        cost_scenario=dataset.plan.cost_scenario,
    )
    experiment = ParameterSensitivityExperiment(
        plan=plan,
        walk_forward_plan=dataset.plan,
        benchmark_version_id=governance.benchmark_version.strategy_version_id,
        strategy_version_ids=cast(
            tuple[UUID, UUID, UUID],
            tuple(item.strategy_version_id for item in governance.variant_versions),
        ),
        cost_scenario=dataset.plan.cost_scenario,
        common_backtest_settings=dataset.settings,
        hypothesis=(
            "A predeclared local sma_period neighborhood may respond differently "
            "across fixed synthetic time windows."
        ),
        created_by="human:test-researcher",
    )
    return SensitivityFixture(dataset, governance, plan, experiment)
