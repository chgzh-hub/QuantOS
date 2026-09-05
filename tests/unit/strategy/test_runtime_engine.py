"""History requirement and capability enforcement tests for governed runtimes."""

import asyncio
from pathlib import Path

import pytest

from quantos.backtest import BacktestContext, BacktestEngine
from quantos.core.enums import BacktestRunStatus
from quantos.core.models import Bar
from quantos.data.snapshot import InstrumentKey
from quantos.strategy.runtime import (
    StrategyHistoryRequirementError,
    StrategyRuntimeCapabilities,
)
from tests.unit.backtest.helpers import (
    SECOND_BAR_TIME,
    make_config,
    make_run_input,
    make_strategy_version,
    snapshot_fixture,
)


class LifecycleProbe:
    def __init__(self) -> None:
        self.started = False
        self.bars = 0

    async def on_start(self, context: BacktestContext) -> None:
        self.started = True

    async def on_bar(self, context: BacktestContext, bar: Bar) -> None:
        self.bars += 1

    async def on_finish(self, context: BacktestContext) -> None:
        return None


class CapabilityProbe(LifecycleProbe):
    def __init__(self, capability: str) -> None:
        super().__init__()
        self._capability = capability

    async def on_bar(self, context: BacktestContext, bar: Bar) -> None:
        if self._capability == "history":
            assert context.instrument is not None
            context.history.count(_instrument_key(bar))
        else:
            assert context.instrument is not None
            context.indicators.sma(_instrument_key(bar), 1)


def _instrument_key(bar: Bar) -> InstrumentKey:
    return InstrumentKey(symbol=bar.symbol, exchange=bar.exchange)


def test_history_requirement_fails_before_strategy_start(tmp_path: Path) -> None:
    fixture = snapshot_fixture(tmp_path)
    version = make_strategy_version()
    strategy = LifecycleProbe()

    with pytest.raises(StrategyHistoryRequirementError, match="does not satisfy"):
        asyncio.run(
            BacktestEngine(fixture.provider).run(
                run_input=make_run_input(version, fixture.snapshot, make_config()),
                snapshot=fixture.snapshot,
                strategy_version=version,
                strategy=strategy,
                minimum_history_bars=1,
            )
        )

    assert strategy.started is False
    assert strategy.bars == 0


def test_history_requirement_uses_snapshot_warmup_without_expansion(
    tmp_path: Path,
) -> None:
    fixture = snapshot_fixture(tmp_path)
    version = make_strategy_version()
    strategy = LifecycleProbe()
    config = make_config(start=SECOND_BAR_TIME)

    result = asyncio.run(
        BacktestEngine(fixture.provider).run(
            run_input=make_run_input(version, fixture.snapshot, config),
            snapshot=fixture.snapshot,
            strategy_version=version,
            strategy=strategy,
            minimum_history_bars=1,
        )
    )

    assert result.status is BacktestRunStatus.SUCCEEDED
    assert strategy.started is True
    assert strategy.bars == 1


@pytest.mark.parametrize("capability", ["history", "indicators"])
def test_undeclared_context_capability_fails_safely(
    capability: str, tmp_path: Path
) -> None:
    fixture = snapshot_fixture(tmp_path)
    version = make_strategy_version()
    strategy = CapabilityProbe(capability)
    capabilities = StrategyRuntimeCapabilities()

    result = asyncio.run(
        BacktestEngine(fixture.provider).run(
            run_input=make_run_input(version, fixture.snapshot, make_config()),
            snapshot=fixture.snapshot,
            strategy_version=version,
            strategy=strategy,
            capabilities=capabilities,
        )
    )

    assert result.status is BacktestRunStatus.FAILED
    assert result.error_code == "strategy_execution_failed"
    assert result.processed_bars == 0


def test_result_hash_represents_behavior_not_runtime_input_identity(
    tmp_path: Path,
) -> None:
    fixture = snapshot_fixture(tmp_path)
    version = make_strategy_version()
    base = make_run_input(version, fixture.snapshot, make_config())
    changed = base.model_copy(
        update={
            "runtime_version": "1.0.1",
            "input_hash": "0" * 64,
        }
    )
    from quantos.backtest.hashing import compute_backtest_input_hash

    changed = changed.model_copy(
        update={
            "input_hash": compute_backtest_input_hash(
                strategy_version_id=changed.strategy_version_id,
                strategy_spec_hash=changed.strategy_spec_hash,
                strategy_code_hash=changed.strategy_code_hash,
                git_commit=changed.git_commit,
                runtime_id=changed.runtime_id,
                runtime_version=changed.runtime_version,
                runtime_parameter_hash=changed.runtime_parameter_hash,
                dataset_snapshot_id=changed.dataset_snapshot_id,
                dataset_snapshot_hash=changed.dataset_snapshot_hash,
                config=changed.config,
            )
        }
    )
    first = asyncio.run(
        BacktestEngine(fixture.provider).run(
            run_input=base,
            snapshot=fixture.snapshot,
            strategy_version=version,
            strategy=LifecycleProbe(),
        )
    )
    second = asyncio.run(
        BacktestEngine(fixture.provider).run(
            run_input=changed,
            snapshot=fixture.snapshot,
            strategy_version=version,
            strategy=LifecycleProbe(),
        )
    )

    assert first.input_hash != second.input_hash
    assert first.result_hash == second.result_hash
