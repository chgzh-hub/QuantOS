"""Three-point OAT neighborhood and Specification difference tests."""

from decimal import Decimal
from typing import cast
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.core.enums import AssetType, Timeframe
from quantos.core.models import (
    FrequencySpec,
    RuleSpec,
    StrategySpecification,
    UniverseSpec,
)
from quantos.core.strategy_hashing import hash_strategy_specification
from quantos.research import (
    ParameterPerturbation,
    ParameterResponseFacts,
    ParameterSensitivityExperiment,
    ParameterSensitivityPlan,
    ParameterSensitivityPreflightError,
    ParameterSensitivitySummary,
    ParameterWindowFacts,
    PerturbationRole,
    SensitivityParameter,
    SensitivityStrategyReference,
    StrategySpecificationDiffValidator,
)
from quantos.strategy.research import simple_trend_filter_specification
from tests.unit.research.test_walk_forward import cost as walk_cost
from tests.unit.research.test_walk_forward import plan as walk_plan


def perturbations(
    values: tuple[int, int, int] = (4, 5, 6),
    roles: tuple[PerturbationRole, PerturbationRole, PerturbationRole] = (
        PerturbationRole.LOWER,
        PerturbationRole.BASELINE,
        PerturbationRole.UPPER,
    ),
) -> tuple[ParameterPerturbation, ParameterPerturbation, ParameterPerturbation]:
    return cast(
        tuple[
            ParameterPerturbation,
            ParameterPerturbation,
            ParameterPerturbation,
        ],
        tuple(
            ParameterPerturbation(
                label=role.value,
                parameter_name=SensitivityParameter.SMA_PERIOD,
                role=role,
                value=value,
                ordinal=index,
            )
            for index, (role, value) in enumerate(
                zip(roles, values, strict=True), start=1
            )
        ),
    )


def references() -> tuple[
    SensitivityStrategyReference,
    SensitivityStrategyReference,
    SensitivityStrategyReference,
]:
    return cast(
        tuple[
            SensitivityStrategyReference,
            SensitivityStrategyReference,
            SensitivityStrategyReference,
        ],
        tuple(
            SensitivityStrategyReference(
                role=role,
                strategy_version_id=UUID(int=index),
                strategy_spec_hash=f"{index}" * 64,
                runtime_parameter_hash=f"{index + 3}" * 64,
            )
            for index, role in enumerate(
                (
                    PerturbationRole.LOWER,
                    PerturbationRole.BASELINE,
                    PerturbationRole.UPPER,
                ),
                start=1,
            )
        ),
    )


def sensitivity_plan(
    *,
    points: tuple[ParameterPerturbation, ...] | None = None,
    refs: tuple[SensitivityStrategyReference, ...] | None = None,
) -> ParameterSensitivityPlan:
    ordered_references = refs or references()
    walk = walk_plan()
    return ParameterSensitivityPlan.create(
        name="Predeclared local neighborhood",
        created_by="human:researcher",
        perturbations=points or perturbations(),
        strategy_references=ordered_references,
        benchmark_version_id=UUID(int=99),
        base_strategy_id=UUID(int=100),
        base_strategy_version_id=ordered_references[1].strategy_version_id,
        walk_forward_plan=walk,
        cost_scenario=walk.cost_scenario,
    )


def test_perturbation_is_frozen_strict_and_validated() -> None:
    item = perturbations()[0]
    with pytest.raises(ValidationError, match="frozen"):
        item.value = 7
    with pytest.raises(ValidationError):
        ParameterPerturbation(
            label="bad",
            parameter_name=SensitivityParameter.SMA_PERIOD,
            role=PerturbationRole.LOWER,
            value=1,
            ordinal=1,
        )
    with pytest.raises(ValidationError):
        ParameterPerturbation.model_validate(
            {
                "label": "float",
                "parameter_name": "sma_period",
                "role": "lower",
                "value": 4.0,
                "ordinal": 1,
            }
        )


def test_plan_requires_exact_semantic_order_and_three_points() -> None:
    with pytest.raises(ValidationError):
        sensitivity_plan(points=perturbations()[:2])
    wrong_roles = (
        PerturbationRole.BASELINE,
        PerturbationRole.LOWER,
        PerturbationRole.UPPER,
    )
    with pytest.raises(ValidationError, match="LOWER, BASELINE, UPPER"):
        sensitivity_plan(points=perturbations(roles=wrong_roles))


@pytest.mark.parametrize("values", [(5, 5, 6), (5, 4, 6), (4, 5, 7)])
def test_plan_rejects_duplicate_reverse_or_asymmetric_values(
    values: tuple[int, int, int],
) -> None:
    with pytest.raises(ValidationError):
        sensitivity_plan(points=perturbations(values))


def test_plan_rejects_wrong_ordinal_and_reference_role() -> None:
    wrong_ordinal = perturbations()
    wrong_ordinal = (
        wrong_ordinal[0],
        wrong_ordinal[1].model_copy(update={"ordinal": 3}),
        wrong_ordinal[2],
    )
    with pytest.raises(ValidationError, match="ordinals"):
        sensitivity_plan(points=wrong_ordinal)
    wrong_refs = references()
    wrong_refs = (
        wrong_refs[1],
        wrong_refs[0],
        wrong_refs[2],
    )
    with pytest.raises(ValidationError, match="references"):
        sensitivity_plan(refs=wrong_refs)


def test_plan_hash_is_deterministic_excludes_metadata_and_changes_with_value() -> None:
    first = sensitivity_plan()
    second = ParameterSensitivityPlan.create(
        name="Different name",
        created_by="another:human",
        perturbations=tuple(
            item.model_copy(update={"perturbation_id": UUID(int=200 + item.ordinal)})
            for item in first.perturbations
        ),
        strategy_references=first.strategy_references,
        benchmark_version_id=UUID(int=888),
        base_strategy_id=UUID(int=777),
        base_strategy_version_id=first.base_strategy_version_id,
        walk_forward_plan=first.walk_forward_plan,
        cost_scenario=first.cost_scenario,
    )
    changed = sensitivity_plan(points=perturbations((3, 5, 7)))

    assert first.plan_hash == second.plan_hash
    assert first.plan_hash != changed.plan_hash
    with pytest.raises(ValidationError, match="frozen"):
        first.name = "changed"


def sensitivity_experiment(
    plan: ParameterSensitivityPlan,
) -> ParameterSensitivityExperiment:
    return ParameterSensitivityExperiment(
        plan=plan,
        walk_forward_plan=plan.walk_forward_plan,
        benchmark_version_id=plan.benchmark_version_id,
        strategy_version_ids=cast(
            tuple[UUID, UUID, UUID],
            tuple(item.strategy_version_id for item in plan.strategy_references),
        ),
        cost_scenario=plan.cost_scenario,
        common_backtest_settings=plan.walk_forward_plan.backtest_settings,
        hypothesis="A fixed local neighborhood is reported without selection.",
        created_by="human:researcher",
    )


def test_experiment_rejects_cost_or_window_plan_mismatch() -> None:
    plan = sensitivity_plan()
    declaration = sensitivity_experiment(plan)
    with pytest.raises(ValidationError, match="cost scenario differs"):
        ParameterSensitivityExperiment.model_validate(
            {
                **declaration.model_dump(),
                "cost_scenario": walk_cost(rate="0.002"),
            }
        )
    with pytest.raises(ValidationError, match="Walk-Forward plan differs"):
        ParameterSensitivityExperiment.model_validate(
            {
                **declaration.model_dump(),
                "walk_forward_plan": walk_plan(scenario=walk_cost(rate="0.002")),
            }
        )


def specifications() -> tuple[
    StrategySpecification, StrategySpecification, StrategySpecification
]:
    strategy_id = UUID(int=501)
    return (
        simple_trend_filter_specification(
            strategy_id=strategy_id, sma_period=4, version="4.0.0"
        ),
        simple_trend_filter_specification(
            strategy_id=strategy_id, sma_period=5, version="5.0.0"
        ),
        simple_trend_filter_specification(
            strategy_id=strategy_id, sma_period=6, version="6.0.0"
        ),
    )


def typed_specifications() -> tuple[
    StrategySpecification, StrategySpecification, StrategySpecification
]:
    return specifications()


def test_spec_diff_accepts_only_sma_period_change() -> None:
    StrategySpecificationDiffValidator.validate(typed_specifications(), (4, 5, 6))


def test_parameter_spike_is_reported_as_facts_without_selection_or_label() -> None:
    def response(
        role: PerturbationRole, value: int, returns: tuple[str, str]
    ) -> ParameterResponseFacts:
        facts = tuple(
            ParameterWindowFacts(
                window_ordinal=index,
                total_return=Decimal(item),
                max_drawdown=Decimal("-0.01"),
                sharpe_ratio=Decimal("1"),
                turnover=Decimal("0.1"),
                execution_cost=Decimal("0.2"),
                return_delta_to_benchmark=Decimal(item),
            )
            for index, item in enumerate(returns, start=1)
        )
        return ParameterResponseFacts(
            role=role,
            parameter_value=value,
            windows=facts,
            total_windows=2,
            positive_return_windows=2,
            strategy_outperformed_benchmark_windows=2,
            strategy_underperformed_benchmark_windows=0,
        )

    summary = ParameterSensitivitySummary(
        lower=response(PerturbationRole.LOWER, 4, ("0.01", "0.01")),
        baseline=response(PerturbationRole.BASELINE, 5, ("0.90", "0.85")),
        upper=response(PerturbationRole.UPPER, 6, ("0.01", "0.02")),
        max_abs_return_delta_from_baseline=Decimal("0.89"),
        max_abs_drawdown_delta_from_baseline=Decimal("0"),
    )
    assert tuple(item.parameter_value for item in summary.ordered_responses) == (
        4,
        5,
        6,
    )
    assert summary.baseline.windows[0].total_return == Decimal("0.90")
    assert set(ParameterSensitivitySummary.model_fields) == {
        "lower",
        "baseline",
        "upper",
        "max_abs_return_delta_from_baseline",
        "max_abs_drawdown_delta_from_baseline",
    }


def parameter_changed(
    specification: StrategySpecification, name: str, value: object
) -> StrategySpecification:
    parameters = tuple(
        item.model_copy(update={"value": value}) if item.name == name else item
        for item in specification.parameters
    )
    return specification.model_copy(update={"parameters": parameters})


@pytest.mark.parametrize(
    "mutation",
    [
        "quantity",
        "runtime",
        "entry",
        "universe",
        "frequency",
        "hypothesis",
    ],
)
def test_spec_diff_rejects_non_target_behavior_change(mutation: str) -> None:
    lower, baseline, upper = typed_specifications()
    if mutation == "quantity":
        changed = parameter_changed(upper, "quantity", Decimal("2"))
    elif mutation == "runtime":
        assert upper.runtime is not None
        changed = upper.model_copy(
            update={
                "runtime": upper.runtime.model_copy(update={"runtime_version": "2.0.0"})
            }
        )
    elif mutation == "entry":
        changed = upper.model_copy(
            update={"entry_rules": (RuleSpec(rule_id="other", description="other"),)}
        )
    elif mutation == "universe":
        changed = upper.model_copy(
            update={
                "universe": UniverseSpec(
                    asset_types=(AssetType.STOCK,), symbols=("OTHER",)
                )
            }
        )
    elif mutation == "frequency":
        changed = upper.model_copy(
            update={"frequency": FrequencySpec(bar=Timeframe.ONE_HOUR)}
        )
    else:
        changed = upper.model_copy(update={"hypothesis": "Changed behavior claim"})
    with pytest.raises(ParameterSensitivityPreflightError, match="outside"):
        StrategySpecificationDiffValidator.validate(
            (lower, baseline, changed), (4, 5, 6)
        )


def test_spec_hashes_differ_but_only_target_normalization_matches() -> None:
    lower, baseline, upper = typed_specifications()
    hashes = {hash_strategy_specification(item) for item in (lower, baseline, upper)}
    assert len(hashes) == 3
    StrategySpecificationDiffValidator.validate((lower, baseline, upper), (4, 5, 6))


def test_production_models_have_no_selection_or_ranking_fields() -> None:
    fields = set(ParameterSensitivityPlan.model_fields)
    fields.update(
        __import__(
            "quantos.research.sensitivity_models",
            fromlist=["ParameterSensitivitySummary"],
        ).ParameterSensitivitySummary.model_fields
    )
    assert not fields.intersection(
        {"winner", "recommendation", "score", "rank", "selection"}
    )
