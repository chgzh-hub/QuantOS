"""Fixed-boundary walk-forward model and safety tests."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.backtest import (
    CommissionModelType,
    CommissionSpec,
    ExecutionCostConfig,
    SlippageModelType,
    SlippageSpec,
)
from quantos.core.enums import AdjustmentType, Timeframe
from quantos.research import (
    ResearchBacktestSettings,
    ResearchCostScenario,
    ResearchCostScenarioType,
    WalkForwardPlan,
    WalkForwardPlanBuilder,
    WalkForwardWindow,
)

UTC = timezone.utc
START = datetime(2026, 1, 1, tzinfo=UTC)
BASE_HASH = "a" * 64


def cost(rate: str = "0.001", bps: str = "5") -> ResearchCostScenario:
    return ResearchCostScenario.create(
        ResearchCostScenarioType.BASE,
        ExecutionCostConfig(
            commission=CommissionSpec(
                model_type=CommissionModelType.PROPORTIONAL,
                rate=Decimal(rate),
            ),
            slippage=SlippageSpec(
                model_type=SlippageModelType.BPS,
                bps=Decimal(bps),
            ),
        ),
    )


def settings() -> ResearchBacktestSettings:
    return ResearchBacktestSettings(
        timeframe=Timeframe.ONE_DAY,
        adjustment=AdjustmentType.NONE,
        initial_cash=Decimal("1000"),
        base_currency="CNY",
        seed=0,
    )


def window(ordinal: int, context: int, evaluation: int, end: int) -> WalkForwardWindow:
    return WalkForwardWindow.create(
        ordinal=ordinal,
        context_start=START + timedelta(days=context),
        evaluation_start=START + timedelta(days=evaluation),
        evaluation_end=START + timedelta(days=end),
        parent_snapshot_hash=BASE_HASH,
    )


def windows() -> tuple[WalkForwardWindow, ...]:
    return (
        window(1, 0, 20, 45),
        window(2, 25, 45, 70),
        window(3, 50, 70, 95),
        window(4, 75, 95, 125),
    )


def plan(
    *,
    declared_windows: tuple[WalkForwardWindow, ...] | None = None,
    scenario: ResearchCostScenario | None = None,
) -> WalkForwardPlan:
    return WalkForwardPlanBuilder.build(
        name="Explicit rolling temporal windows",
        created_by="human:researcher",
        base_snapshot_id=UUID(int=1),
        base_snapshot_hash=BASE_HASH,
        base_scope_start=START,
        base_scope_end=START + timedelta(days=125),
        windows=declared_windows or windows(),
        cost_scenario=scenario or cost(),
        backtest_settings=settings(),
        context_bars_required=5,
    )


def test_window_is_frozen_timezone_aware_and_hash_is_deterministic() -> None:
    first = window(1, 0, 20, 45)
    second = window(1, 0, 20, 45)

    assert first.window_id != second.window_id
    assert first.window_hash == second.window_hash
    with pytest.raises(ValidationError, match="frozen"):
        first.ordinal = 2
    with pytest.raises(ValidationError):
        WalkForwardWindow.create(
            ordinal=1,
            context_start=START.replace(tzinfo=None),
            evaluation_start=START + timedelta(days=20),
            evaluation_end=START + timedelta(days=45),
            parent_snapshot_hash=BASE_HASH,
        )


@pytest.mark.parametrize(
    ("ordinal", "context", "evaluation", "end"),
    [(0, 0, 20, 45), (1, 20, 20, 45), (1, 21, 20, 45), (1, 0, 45, 45)],
)
def test_window_rejects_invalid_ordinal_or_range(
    ordinal: int, context: int, evaluation: int, end: int
) -> None:
    with pytest.raises(ValidationError):
        window(ordinal, context, evaluation, end)


def test_plan_requires_two_windows_and_consecutive_ordinals() -> None:
    with pytest.raises(ValidationError):
        plan(declared_windows=(window(1, 0, 20, 45),))
    wrong = (window(1, 0, 20, 45), window(3, 25, 45, 70))
    with pytest.raises(ValidationError, match="ordinals"):
        plan(declared_windows=wrong)


@pytest.mark.parametrize(
    "second",
    [window(2, 24, 44, 70), window(2, 26, 46, 70)],
)
def test_plan_rejects_evaluation_overlap_and_gap(
    second: WalkForwardWindow,
) -> None:
    with pytest.raises(ValidationError, match="continuous"):
        plan(declared_windows=(window(1, 0, 20, 45), second))


def test_plan_allows_context_overlap_but_rejects_base_scope_escape() -> None:
    accepted = plan()
    assert accepted.windows[1].context_start < accepted.windows[0].evaluation_end
    outside = window(1, -1, 20, 45)
    with pytest.raises(ValidationError, match="outside"):
        plan(declared_windows=(outside, window(2, 25, 45, 70)))


def test_plan_hash_excludes_metadata_and_changes_with_behavior() -> None:
    first = plan()
    same = WalkForwardPlanBuilder.build(
        name="Different descriptive name",
        created_by="another:human",
        base_snapshot_id=UUID(int=99),
        base_snapshot_hash=first.base_snapshot_hash,
        base_scope_start=first.base_scope_start,
        base_scope_end=first.base_scope_end,
        windows=tuple(
            item.model_copy(update={"window_id": UUID(int=100 + item.ordinal)})
            for item in first.windows
        ),
        cost_scenario=first.cost_scenario,
        backtest_settings=first.backtest_settings,
        context_bars_required=first.context_bars_required,
    )
    boundary_changed = plan(
        declared_windows=(
            window(1, 1, 20, 45),
            *windows()[1:],
        )
    )
    cost_changed = plan(scenario=cost("0.002", "5"))

    assert first.plan_hash == same.plan_hash
    assert first.plan_hash != boundary_changed.plan_hash
    assert first.plan_hash != cost_changed.plan_hash
    with pytest.raises(ValidationError, match="frozen"):
        first.name = "mutated"


def test_production_research_has_no_parameter_selection_flow() -> None:
    source = "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted(Path("quantos/research").glob("*.py"))
    )
    prohibited = (
        "candidate_parameters",
        "best_parameter",
        "optimize_window",
        "fit_parameters",
        "select_best",
    )

    assert all(term not in source for term in prohibited)
