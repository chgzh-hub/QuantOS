"""Fail-closed governance and specification preflight for M1-05 sensitivity."""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from quantos.core.enums import StrategyParameterType, StrategyStatus
from quantos.core.exceptions import QuantOSError
from quantos.core.models import StrategySpecification
from quantos.core.strategy_hashing import (
    SPECIFICATION_HASH_FIELDS,
    hash_strategy_specification,
)
from quantos.persistence.repositories import (
    StrategyRepository,
    StrategySpecificationRepository,
    StrategyVersionRepository,
)
from quantos.research.exceptions import ParameterSensitivityPreflightError
from quantos.research.sensitivity_models import (
    ParameterSensitivityExperiment,
    ParameterSensitivityProvenance,
    SensitivityVariantProvenance,
)
from quantos.strategy.runtime import StrategyRuntimeFactory, StrategyRuntimeProvenance


class StrategySpecificationDiffValidator:
    """Require specifications to differ only in the target integer value."""

    @staticmethod
    def validate(
        specifications: tuple[
            StrategySpecification,
            StrategySpecification,
            StrategySpecification,
        ],
        expected_values: tuple[int, int, int],
    ) -> None:
        normalized: list[dict[str, object]] = []
        for specification, expected in zip(
            specifications, expected_values, strict=True
        ):
            parameters = {item.name: item for item in specification.parameters}
            target = parameters.get("sma_period")
            if (
                target is None
                or target.parameter_type is not StrategyParameterType.INTEGER
                or type(target.value) is not int
                or target.value != expected
            ):
                raise ParameterSensitivityPreflightError(
                    "A StrategySpecification has an invalid sma_period perturbation."
                )
            document = specification.model_dump(
                mode="json",
                include=SPECIFICATION_HASH_FIELDS,
                exclude_none=True,
            )
            dumped_parameters = cast(
                list[dict[str, object]], document.get("parameters", [])
            )
            for parameter in dumped_parameters:
                if parameter.get("name") == "sma_period":
                    parameter["value"] = "__SENSITIVITY_TARGET__"
            document["parameters"] = sorted(
                dumped_parameters, key=lambda item: str(item["name"])
            )
            normalized.append(document)
        if normalized[1:] != normalized[:1] * 2:
            raise ParameterSensitivityPreflightError(
                "StrategySpecifications differ outside sma_period."
            )


@dataclass(frozen=True, slots=True)
class SensitivityPreflightResult:
    provenance: ParameterSensitivityProvenance
    benchmark_provenance: StrategyRuntimeProvenance


class ParameterSensitivityPreflight:
    """Resolve all governed variants and runtime bindings before any Backtest Run."""

    def __init__(
        self,
        *,
        strategies: StrategyRepository,
        versions: StrategyVersionRepository,
        specifications: StrategySpecificationRepository,
        runtime_factory: StrategyRuntimeFactory,
    ) -> None:
        self._strategies = strategies
        self._versions = versions
        self._specifications = specifications
        self._runtime_factory = runtime_factory

    async def validate(
        self, experiment: ParameterSensitivityExperiment
    ) -> SensitivityPreflightResult:
        plan = experiment.plan
        specifications = []
        provenances = []
        for perturbation, reference in zip(
            plan.perturbations, plan.strategy_references, strict=True
        ):
            version = await self._versions.get_by_id(reference.strategy_version_id)
            if version is None or version.status is not StrategyStatus.TESTING:
                raise ParameterSensitivityPreflightError(
                    "A sensitivity StrategyVersion is missing or not TESTING."
                )
            specification = await self._specifications.get_by_strategy_version(
                version.strategy_version_id
            )
            strategy = await self._strategies.get_by_id(version.strategy_id)
            if specification is None or strategy is None:
                raise ParameterSensitivityPreflightError(
                    "A sensitivity governance record is incomplete."
                )
            if version.strategy_id != plan.base_strategy_id:
                raise ParameterSensitivityPreflightError(
                    "Sensitivity variants must belong to one Strategy identity."
                )
            if (
                version.spec_hash != reference.strategy_spec_hash
                or hash_strategy_specification(specification)
                != reference.strategy_spec_hash
            ):
                raise ParameterSensitivityPreflightError(
                    "A declared StrategySpecification hash is inconsistent."
                )
            try:
                created = self._runtime_factory.create(
                    strategy=strategy,
                    strategy_version=version,
                    specification=specification,
                )
            except QuantOSError as error:
                raise ParameterSensitivityPreflightError(
                    "A sensitivity Runtime binding failed preflight."
                ) from error
            if (
                created.provenance.runtime_parameter_hash
                != reference.runtime_parameter_hash
            ):
                raise ParameterSensitivityPreflightError(
                    "A declared Runtime parameter hash is inconsistent."
                )
            specifications.append(specification)
            provenances.append(
                SensitivityVariantProvenance(
                    role=perturbation.role,
                    parameter_value=perturbation.value,
                    strategy_id=strategy.strategy_id,
                    strategy_version_id=version.strategy_version_id,
                    strategy_spec_hash=created.provenance.strategy_spec_hash,
                    runtime_id=created.provenance.runtime_id,
                    runtime_version=created.provenance.runtime_version,
                    runtime_parameter_hash=created.provenance.runtime_parameter_hash,
                    code_hash=created.provenance.strategy_code_hash,
                    git_commit=created.provenance.git_commit,
                )
            )
        typed_specifications = cast(
            tuple[
                StrategySpecification,
                StrategySpecification,
                StrategySpecification,
            ],
            tuple(specifications),
        )
        StrategySpecificationDiffValidator.validate(
            typed_specifications,
            cast(
                tuple[int, int, int],
                tuple(item.value for item in plan.perturbations),
            ),
        )
        if (
            len({item.runtime_id for item in provenances}) != 1
            or len({item.runtime_version for item in provenances}) != 1
        ):
            raise ParameterSensitivityPreflightError(
                "Sensitivity Runtime identity changed between variants."
            )
        if (
            len({item.code_hash for item in provenances}) != 1
            or len({item.git_commit for item in provenances}) != 1
        ):
            raise ParameterSensitivityPreflightError(
                "Sensitivity code provenance changed between variants."
            )
        if len({item.runtime_parameter_hash for item in provenances}) != 3:
            raise ParameterSensitivityPreflightError(
                "Each perturbation requires a distinct Runtime parameter hash."
            )

        benchmark_version = await self._versions.get_by_id(
            experiment.benchmark_version_id
        )
        if (
            benchmark_version is None
            or benchmark_version.status is not StrategyStatus.TESTING
        ):
            raise ParameterSensitivityPreflightError(
                "Benchmark StrategyVersion is missing or not TESTING."
            )
        benchmark_specification = await self._specifications.get_by_strategy_version(
            benchmark_version.strategy_version_id
        )
        benchmark_strategy = await self._strategies.get_by_id(
            benchmark_version.strategy_id
        )
        if benchmark_specification is None or benchmark_strategy is None:
            raise ParameterSensitivityPreflightError(
                "Benchmark governance record is incomplete."
            )
        try:
            benchmark_created = self._runtime_factory.create(
                strategy=benchmark_strategy,
                strategy_version=benchmark_version,
                specification=benchmark_specification,
            )
        except QuantOSError as error:
            raise ParameterSensitivityPreflightError(
                "Benchmark Runtime binding failed preflight."
            ) from error
        lower, baseline, upper = plan.perturbations
        return SensitivityPreflightResult(
            provenance=ParameterSensitivityProvenance(
                parameter_name=plan.parameter_name,
                lower_value=lower.value,
                baseline_value=baseline.value,
                upper_value=upper.value,
                variants=cast(
                    tuple[
                        SensitivityVariantProvenance,
                        SensitivityVariantProvenance,
                        SensitivityVariantProvenance,
                    ],
                    tuple(provenances),
                ),
            ),
            benchmark_provenance=benchmark_created.provenance,
        )
