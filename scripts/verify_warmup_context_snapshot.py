"""Offline verification for the immutable M1-10A warmup Base Snapshot."""

from __future__ import annotations

import asyncio
import json
from datetime import timedelta
from pathlib import Path

from quantos.backtest import CorporateActionLedger
from quantos.core.enums import (
    AdjustmentType,
    CorporateActionAccountingMode,
    Timeframe,
)
from quantos.data import HistoricalBarsRequest
from quantos.data.calendar import TradingCalendarRequest
from quantos.data.real_market.warmup_context_scope import (
    M1_10_BASE_SNAPSHOT_DETERMINISM_ID,
    M1_10_BASE_SNAPSHOT_HASH,
    M1_10_BASE_SNAPSHOT_ID,
    M1_10_EVALUATION_END,
    M1_10_EVALUATION_START,
    WARMUP_CONTEXT_BARS_REQUIRED,
    WARMUP_CONTEXT_START,
)
from quantos.data.reference import (
    LocalCorporateActionStore,
    LocalTradingCalendarStore,
)
from quantos.data.snapshot import DatasetSnapshotStore, SnapshotDataProvider
from quantos.data.storage import LocalBarStore
from quantos.research import (
    ResearchSplitType,
    ResearchTimeSplit,
    WarmupRangeResolver,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = PROJECT_ROOT / "data" / "parquet"


async def verify_offline() -> dict[str, object]:
    store = DatasetSnapshotStore(DATA_ROOT)
    primary = store.require_valid(M1_10_BASE_SNAPSHOT_ID)
    deterministic = store.require_valid(M1_10_BASE_SNAPSHOT_DETERMINISM_ID)
    if (
        primary.snapshot_hash != M1_10_BASE_SNAPSHOT_HASH
        or deterministic.snapshot_hash != M1_10_BASE_SNAPSHOT_HASH
    ):
        raise RuntimeError("M1-10A Snapshot identity changed.")
    provider = SnapshotDataProvider(primary.snapshot_id, store)
    bars = await provider.get_bars(
        HistoricalBarsRequest(
            symbols=("SPY",),
            exchange="ARCX",
            start=WARMUP_CONTEXT_START,
            end=M1_10_EVALUATION_END,
            timeframe=Timeframe.ONE_DAY,
            adjustment=AdjustmentType.NONE,
        )
    )
    sessions = await provider.get_trading_calendar(
        TradingCalendarRequest(
            exchange="ARCX",
            start=WARMUP_CONTEXT_START.date(),
            end=(M1_10_EVALUATION_END - timedelta(microseconds=1)).date(),
        )
    )
    split = ResearchTimeSplit(
        split_type=ResearchSplitType.DEVELOPMENT,
        start=M1_10_EVALUATION_START,
        end=M1_10_EVALUATION_START.replace(year=2023),
    )
    resolved = await WarmupRangeResolver(store).resolve(
        base_snapshot_id=primary.snapshot_id,
        split=split,
        warmup_bars=WARMUP_CONTEXT_BARS_REQUIRED,
    )
    selected = await provider.get_bars(
        HistoricalBarsRequest(
            symbols=("SPY",),
            exchange="ARCX",
            start=resolved.warmup_start,
            end=resolved.evaluation_start,
            timeframe=Timeframe.ONE_DAY,
            adjustment=AdjustmentType.NONE,
        )
    )
    ledger = CorporateActionLedger.from_snapshot(
        snapshot=primary,
        store=store,
        mode=CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS,
    )
    component_integrity = {
        "bars": (await LocalBarStore(DATA_ROOT).validate_store()).is_valid,
        "calendar": (
            await LocalTradingCalendarStore(DATA_ROOT).validate_store()
        ).is_valid,
        "corporate_actions": (
            await LocalCorporateActionStore(DATA_ROOT).validate_store()
        ).is_valid,
    }
    snapshot_reports = tuple(store.validate(item.snapshot_id) for item in store.list())
    if (
        len(bars.bars) != 775
        or len(sessions.sessions) != 775
        or len(selected.bars) != WARMUP_CONTEXT_BARS_REQUIRED
        or any(item.timestamp >= M1_10_EVALUATION_START for item in selected.bars)
        or not all(component_integrity.values())
        or not all(item.valid for item in snapshot_reports)
    ):
        raise RuntimeError("M1-10A offline verification failed.")
    return {
        "status": "succeeded",
        "network_access": "not_used",
        "strategy_evaluation": "not_run",
        "snapshot_id": str(primary.snapshot_id),
        "determinism_snapshot_id": str(deterministic.snapshot_id),
        "snapshot_hash": primary.snapshot_hash,
        "bars": len(bars.bars),
        "sessions": len(sessions.sessions),
        "corporate_action_records": ledger.provenance.source_record_count,
        "corporate_action_component_hash": ledger.provenance.component_hash,
        "warmup_timestamps": [item.timestamp.isoformat() for item in selected.bars],
        "all_warmup_pre_evaluation": True,
        "component_integrity": component_integrity,
        "snapshot_count": len(snapshot_reports),
        "all_snapshots_valid": True,
        "oos_observation_status": "2024 remains unobserved",
    }


def main() -> int:
    try:
        result = asyncio.run(verify_offline())
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
