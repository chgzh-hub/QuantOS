"""Build M1-15 attribution from immutable M1-14 facts without a backtest."""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import func, select

from quantos.backtest import BacktestArtifactStore
from quantos.backtest.performance_models import (
    BacktestArtifactMetadata,
    BacktestArtifactType,
    CorporateActionAppliedEvent,
)
from quantos.backtest.sizing import PositionSizingDecision
from quantos.config import load_settings
from quantos.core.enums import AdjustmentType, StrategyStatus, Timeframe
from quantos.data import HistoricalBarsRequest
from quantos.data.snapshot import DatasetSnapshotStore, SnapshotDataProvider
from quantos.db import Base, create_database_resources
from quantos.persistence.models import (
    BacktestArtifactORM,
    BacktestMetricsORM,
    BacktestRunORM,
    OrderIntentORM,
    OrderORM,
    PortfolioSnapshotORM,
    PositionORM,
    RiskDecisionORM,
    SignalORM,
    StrategyVersionORM,
    TradeORM,
)
from quantos.research.holdout_artifacts import HoldoutProtocolArtifactStore
from quantos.research.holdout_attribution_artifacts import (
    HoldoutAttributionArtifactStore,
)
from quantos.research.holdout_attribution_service import build_holdout_attribution
from quantos.research.holdout_dataset_artifacts import HoldoutDatasetArtifactStore
from quantos.research.holdout_execution_artifacts import (
    StrictHoldoutExecutionArtifactStore,
)
from quantos.research.holdout_models import HOLDOUT_END, HOLDOUT_START
from quantos.research.oos_artifacts import load_result

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data/parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
FORMAL_ROOT = RESEARCH_ROOT / "m1-14"
ATTRIBUTION_ROOT = RESEARCH_ROOT / "m1-15"
EXPECTED_PROTOCOL_HASH = (
    "cdbd159e17191172f9926b83a373a466c7322757a85c0134bbdba71f1c631fa8"
)
EXPECTED_BOUND_HASH = "b2c34392e4b2f8352cac70fbcfb085b0159ae30f49e23dc278e48c8e195e2a62"
EXPECTED_FORMAL_HASH = (
    "c12d400db41a373314b0a1fb41d223fe505eb44d7b07cd800fe8720d6a5f4ffb"
)
EXPECTED_M1_10_HASH = "998a05c2ee5c40a5ce158390fffd69dd78cd56d631211b767dbf5057cd0d776a"
EXPECTED_BENCHMARK_RUN = UUID("533bbcca-52d8-425d-a214-44244fc5b214")
EXPECTED_STRATEGY_RUN = UUID("62d9d811-3d65-4694-94d3-0beda41ff28d")
PRODUCTION_MODELS = (
    SignalORM,
    OrderIntentORM,
    RiskDecisionORM,
    OrderORM,
    TradeORM,
    PositionORM,
    PortfolioSnapshotORM,
)
RESEARCH_MODELS = (BacktestRunORM, BacktestMetricsORM, BacktestArtifactORM)


async def _counts(factory: Any, models: Sequence[type[Any]]) -> tuple[int, ...]:
    async with factory() as session:
        counts: list[int] = []
        for model in models:
            value = await session.scalar(select(func.count()).select_from(model))
            counts.append(int(value or 0))
        return tuple(counts)


async def _metadata(factory: Any, run_id: UUID) -> tuple[BacktestArtifactMetadata, ...]:
    async with factory() as session:
        rows = (
            await session.scalars(
                select(BacktestArtifactORM).where(BacktestArtifactORM.run_id == run_id)
            )
        ).all()
    return tuple(
        BacktestArtifactMetadata(
            artifact_id=row.artifact_id,
            run_id=row.run_id,
            artifact_type=BacktestArtifactType(row.artifact_type),
            relative_path=row.relative_path,
            content_hash=row.content_hash,
            schema_version=row.schema_version,
            record_count=row.record_count,
            created_at=row.created_at,
        )
        for row in rows
    )


def _load_summary(
    path: Path,
) -> tuple[tuple[PositionSizingDecision, ...], tuple[CorporateActionAppliedEvent, ...]]:
    document = json.loads(path.read_text(encoding="utf-8"))
    decisions = tuple(
        PositionSizingDecision.model_validate(item)
        for item in document["position_sizing"]["decisions"]
    )
    events = tuple(
        CorporateActionAppliedEvent.model_validate(item)
        for item in document["corporate_action_accounting"]["events"]
    )
    return decisions, events


async def analyze_offline() -> dict[str, object]:
    os.environ.pop("QUANTOS_TIINGO_API_TOKEN", None)
    protocol = HoldoutProtocolArtifactStore(RESEARCH_ROOT / "m1-12").load()
    bound = HoldoutDatasetArtifactStore(RESEARCH_ROOT / "m1-13").load()
    formal_store = StrictHoldoutExecutionArtifactStore(FORMAL_ROOT)
    formal = formal_store.load_formal_result()
    observation = formal_store.load_observation()
    completion = formal_store.load_completion()
    if (
        protocol.protocol.protocol_hash != EXPECTED_PROTOCOL_HASH
        or bound.binding.bound_dataset_hash != EXPECTED_BOUND_HASH
        or formal.result_hash != EXPECTED_FORMAL_HASH
        or observation.result_hash != EXPECTED_FORMAL_HASH
        or completion.result_hash != EXPECTED_FORMAL_HASH
        or formal.benchmark.run_id != EXPECTED_BENCHMARK_RUN
        or formal.strategy.run_id != EXPECTED_STRATEGY_RUN
        or formal_store.observation_count() != 1
        or formal_store.lifecycle_state().value != "evaluated"
    ):
        raise RuntimeError("M1-12 through M1-14 authority integrity failed.")
    historical = tuple(
        load_result(path).result_hash
        for path in sorted((RESEARCH_ROOT / "m1-10/rounds").glob("*.json"))
    )
    if historical != (EXPECTED_M1_10_HASH, EXPECTED_M1_10_HASH):
        raise RuntimeError("M1-10 historical integrity failed.")

    settings = load_settings()
    resources = create_database_resources(settings)
    try:
        runs_before = await _counts(resources.session_factory, RESEARCH_MODELS)
        production_before = await _counts(resources.session_factory, PRODUCTION_MODELS)
        benchmark_meta = await _metadata(
            resources.session_factory, EXPECTED_BENCHMARK_RUN
        )
        strategy_meta = await _metadata(
            resources.session_factory, EXPECTED_STRATEGY_RUN
        )
        async with resources.session_factory() as session:
            governed_statuses = tuple(
                await session.scalars(
                    select(StrategyVersionORM.status).where(
                        StrategyVersionORM.strategy_version_id.in_(
                            (
                                UUID("491fb4ce-fa52-4018-964d-43b77c5b13de"),
                                UUID("b5c3f250-fc08-4d6f-a9f6-5b9704d8f778"),
                            )
                        )
                    )
                )
            )
        if sorted(governed_statuses) != [
            StrategyStatus.TESTING.value,
            StrategyStatus.TESTING.value,
        ]:
            raise RuntimeError("Governed Strategy status changed.")

        artifact_store = BacktestArtifactStore(RESEARCH_ROOT)

        def select_meta(
            items: tuple[BacktestArtifactMetadata, ...], kind: BacktestArtifactType
        ) -> BacktestArtifactMetadata:
            matches = tuple(item for item in items if item.artifact_type is kind)
            if len(matches) != 1:
                raise RuntimeError("Formal Backtest artifact metadata is incomplete.")
            artifact_store.validate(matches[0])
            return matches[0]

        benchmark_equity_meta = select_meta(
            benchmark_meta, BacktestArtifactType.EQUITY_CURVE
        )
        benchmark_summary_meta = select_meta(
            benchmark_meta, BacktestArtifactType.RESULT_SUMMARY
        )
        strategy_equity_meta = select_meta(
            strategy_meta, BacktestArtifactType.EQUITY_CURVE
        )
        strategy_summary_meta = select_meta(
            strategy_meta, BacktestArtifactType.RESULT_SUMMARY
        )
        benchmark_curve = artifact_store.load_equity_curve(
            benchmark_equity_meta, initial_equity=formal.benchmark.initial_cash
        )
        strategy_curve = artifact_store.load_equity_curve(
            strategy_equity_meta, initial_equity=formal.strategy.initial_cash
        )
        benchmark_decisions, benchmark_events = _load_summary(
            RESEARCH_ROOT / benchmark_summary_meta.relative_path
        )
        strategy_decisions, strategy_events = _load_summary(
            RESEARCH_ROOT / strategy_summary_meta.relative_path
        )

        snapshots = DatasetSnapshotStore(DATA_ROOT)
        snapshot = snapshots.require_valid(bound.binding.snapshot_id)
        if snapshot.snapshot_hash != formal.snapshot_hash:
            raise RuntimeError("Frozen Snapshot identity differs from Formal Result.")
        frozen = SnapshotDataProvider(snapshot.snapshot_id, snapshots)
        all_bars_result = await frozen.get_bars(
            HistoricalBarsRequest(
                symbols=("SPY",),
                exchange="ARCX",
                start=snapshot.scope.start,
                end=HOLDOUT_END,
                timeframe=Timeframe.ONE_DAY,
                adjustment=AdjustmentType.NONE,
            )
        )
        evaluation_bars = tuple(
            bar
            for bar in all_bars_result.bars
            if HOLDOUT_START <= bar.timestamp < HOLDOUT_END
        )
        result = build_holdout_attribution(
            formal=formal,
            benchmark_curve=benchmark_curve,
            strategy_curve=strategy_curve,
            benchmark_decisions=benchmark_decisions,
            strategy_decisions=strategy_decisions,
            benchmark_events=benchmark_events,
            strategy_events=strategy_events,
            all_frozen_bars=all_bars_result.bars,
            evaluation_bars=evaluation_bars,
        )
        artifact_path = HoldoutAttributionArtifactStore(ATTRIBUTION_ROOT).write(result)
        reloaded = HoldoutAttributionArtifactStore(ATTRIBUTION_ROOT).load()
        if reloaded != result:
            raise RuntimeError(
                "Attribution disk reload differs from the derived result."
            )
        runs_after = await _counts(resources.session_factory, RESEARCH_MODELS)
        production_after = await _counts(resources.session_factory, PRODUCTION_MODELS)
        if runs_after != runs_before or production_after != production_before:
            raise RuntimeError("M1-15 changed database facts.")
    finally:
        await resources.engine.dispose()

    return {
        "attribution_hash": result.attribution_hash,
        "artifact": artifact_path.relative_to(ROOT).as_posix(),
        "formal_result_hash": formal.result_hash,
        "snapshot_hash": formal.snapshot_hash,
        "observation_status": "EVALUATED",
        "observation_count": formal_store.observation_count(),
        "research_counts_before": runs_before,
        "research_counts_after": runs_after,
        "production_counts_before": production_before,
        "production_counts_after": production_after,
        "business_tables": len(Base.metadata.tables),
        "provider_calls": 0,
        "result": result.model_dump(mode="json"),
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(analyze_offline()), indent=2))
