"""Backtest configuration, run identity, and result contract tests."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import cast
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from quantos.backtest import (
    BacktestConfig,
    BacktestRunInput,
    CommissionModelType,
    CommissionSpec,
    ExecutionCostConfig,
    SlippageModelType,
    SlippageSpec,
    compute_backtest_config_hash,
    compute_backtest_input_hash,
)
from quantos.core.enums import AdjustmentType, BacktestExecutionMode, Timeframe
from tests.unit.backtest.helpers import (
    CODE_HASH,
    END,
    GIT_COMMIT,
    RUNTIME_ID,
    RUNTIME_PARAMETER_HASH,
    RUNTIME_VERSION,
    SPEC_HASH,
    START,
    make_config,
)


def test_config_is_frozen_precise_and_bar_close_only() -> None:
    config = make_config(base_currency=" cny ")

    assert config.initial_cash == Decimal("100000")
    assert config.base_currency == "CNY"
    assert config.execution_mode is BacktestExecutionMode.NEXT_BAR_CLOSE
    with pytest.raises(ValidationError):
        setattr(config, "seed", 4)


@pytest.mark.parametrize(
    "changes",
    [
        {"start": datetime(2026, 1, 5)},
        {"end": START},
        {"initial_cash": Decimal("0")},
        {"base_currency": "CN"},
    ],
)
def test_config_rejects_invalid_values(changes: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        make_config(**changes)


def test_config_hash_covers_every_behavioral_input() -> None:
    base = make_config()
    variants = (
        make_config(start=START + timedelta(hours=1)),
        make_config(end=END - timedelta(hours=1)),
        make_config(timeframe=Timeframe.ONE_HOUR),
        make_config(adjustment=AdjustmentType.FORWARD),
        make_config(initial_cash=Decimal("100001")),
        make_config(base_currency="USD"),
        make_config(seed=1),
    )

    assert len({compute_backtest_config_hash(item) for item in (base, *variants)}) == 8


def run_input(**changes: object) -> BacktestRunInput:
    strategy_version_id = UUID("00000000-0000-0000-0000-000000000117")
    snapshot_id = UUID("00000000-0000-0000-0000-000000000217")
    config = make_config()
    values: dict[str, object] = {
        "strategy_version_id": strategy_version_id,
        "strategy_spec_hash": SPEC_HASH,
        "strategy_code_hash": CODE_HASH,
        "git_commit": GIT_COMMIT,
        "runtime_id": RUNTIME_ID,
        "runtime_version": RUNTIME_VERSION,
        "runtime_parameter_hash": RUNTIME_PARAMETER_HASH,
        "dataset_snapshot_id": snapshot_id,
        "dataset_snapshot_hash": "4" * 64,
        "config": config,
    }
    values.update(changes)
    version_id = cast(UUID, values["strategy_version_id"])
    spec_hash = cast(str, values["strategy_spec_hash"])
    code_hash = cast(str, values["strategy_code_hash"])
    git_commit = cast(str, values["git_commit"])
    runtime_id = cast(str, values["runtime_id"])
    runtime_version = cast(str, values["runtime_version"])
    runtime_parameter_hash = cast(str, values["runtime_parameter_hash"])
    dataset_id = cast(UUID, values["dataset_snapshot_id"])
    dataset_hash = cast(str, values["dataset_snapshot_hash"])
    config_value = cast(BacktestConfig, values["config"])
    values["input_hash"] = compute_backtest_input_hash(
        strategy_version_id=version_id,
        strategy_spec_hash=spec_hash,
        strategy_code_hash=code_hash,
        git_commit=git_commit,
        runtime_id=runtime_id,
        runtime_version=runtime_version,
        runtime_parameter_hash=runtime_parameter_hash,
        dataset_snapshot_id=dataset_id,
        dataset_snapshot_hash=dataset_hash,
        config=config_value,
    )
    return BacktestRunInput.model_validate(values)


def test_same_input_ignores_run_id_and_created_at() -> None:
    first = run_input()
    second = BacktestRunInput.model_validate(
        {
            **first.model_dump(),
            "run_id": uuid4(),
            "created_at": datetime(2030, 1, 1, tzinfo=timezone.utc),
        }
    )

    assert first.run_id != second.run_id
    assert first.created_at != second.created_at
    assert first.input_hash == second.input_hash


def test_run_input_rejects_noncanonical_hash() -> None:
    payload = run_input().model_dump()
    payload["input_hash"] = "f" * 64

    with pytest.raises(ValidationError, match="input_hash"):
        BacktestRunInput.model_validate(payload)


def test_input_hash_changes_with_code_snapshot_or_config() -> None:
    base_hash = run_input().input_hash

    assert run_input(strategy_code_hash="5" * 64).input_hash != base_hash
    assert run_input(dataset_snapshot_hash="6" * 64).input_hash != base_hash
    assert run_input(config=make_config(seed=9)).input_hash != base_hash


def test_input_hash_changes_with_runtime_version() -> None:
    assert run_input(runtime_version="1.0.1").input_hash != run_input().input_hash


def test_input_hash_changes_with_runtime_parameters() -> None:
    assert (
        run_input(runtime_parameter_hash="8" * 64).input_hash != run_input().input_hash
    )


def test_cost_config_changes_backtest_config_and_input_identity() -> None:
    costs = ExecutionCostConfig(
        commission=CommissionSpec(
            model_type=CommissionModelType.PROPORTIONAL,
            rate=Decimal("0.001"),
        ),
        slippage=SlippageSpec(
            model_type=SlippageModelType.BPS,
            bps=Decimal("5"),
        ),
    )
    cost_config = make_config(execution_costs=costs)
    assert compute_backtest_config_hash(cost_config) != compute_backtest_config_hash(
        make_config()
    )
    assert run_input(config=cost_config).input_hash != run_input().input_hash
    assert run_input(config=cost_config).input_hash_version == 3
