"""Offline M1-09 economic requalification of the frozen SPY Snapshot."""

from __future__ import annotations

import asyncio
import json
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pyarrow.parquet as pq  # type: ignore[import-untyped]

from quantos.backtest import (
    CORPORATE_ACTION_ACCOUNTING_VERSION,
    CorporateActionLedger,
)
from quantos.core.enums import (
    AdjustmentType,
    CorporateActionAccountingMode,
    CorporateActionType,
    Timeframe,
)
from quantos.core.models import CorporateAction
from quantos.data import HistoricalBarsRequest
from quantos.data.calendar import TradingCalendarRequest
from quantos.data.real_market.qualification import (
    CorporateActionSafetyReport,
    MultiYearDatasetCoverageReport,
    RealMarketResearchEligibilityGate,
    RealMarketResearchEligibilityStatus,
)
from quantos.data.real_market.tiingo_scope import TIINGO_RESEARCH_RANGE
from quantos.data.reference import CorporateActionParquetCodec
from quantos.data.snapshot import (
    DatasetComponentType,
    DatasetSnapshot,
    DatasetSnapshotStore,
    SnapshotDataProvider,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = PROJECT_ROOT / "data" / "parquet"
M1_08_PRIMARY_SNAPSHOT_ID = UUID("4e3e991f-79b0-4685-b2a4-a2931e197e02")


def _frozen_actions(
    snapshot: DatasetSnapshot,
    store: DatasetSnapshotStore,
) -> tuple[CorporateAction, ...]:
    codec = CorporateActionParquetCodec()
    actions: list[CorporateAction] = []
    for component in snapshot.components:
        if component.component_type is DatasetComponentType.CORPORATE_ACTION_FILE:
            actions.extend(
                codec.table_to_actions(pq.read_table(store.component_path(component)))
            )
    return tuple(
        sorted(
            (
                item
                for item in actions
                if item.symbol == "SPY"
                and item.exchange == "ARCX"
                and snapshot.scope.start.date()
                <= item.ex_date
                < snapshot.scope.end.date()
            ),
            key=lambda item: (
                item.ex_date,
                item.action_type.value,
                item.action_id.hex,
            ),
        )
    )


async def requalify() -> dict[str, object]:
    store = DatasetSnapshotStore(DATA_ROOT)
    snapshot = store.require_valid(M1_08_PRIMARY_SNAPSHOT_ID)
    expected_scope = TIINGO_RESEARCH_RANGE
    economic_status = (
        RealMarketResearchEligibilityStatus.ELIGIBLE_FOR_ECONOMIC_BACKTEST_RESEARCH
    )
    if (
        snapshot.scope.instruments != (expected_scope.instrument,)
        or snapshot.scope.start != expected_scope.start
        or snapshot.scope.end != expected_scope.end
        or snapshot.scope.timeframe is not Timeframe.ONE_DAY
        or snapshot.scope.adjustment is not AdjustmentType.NONE
    ):
        raise RuntimeError("Frozen M1-08 Snapshot scope is not the reviewed SPY range.")

    provider = SnapshotDataProvider(snapshot.snapshot_id, store)
    bars_result = await provider.get_bars(
        HistoricalBarsRequest(
            symbols=("SPY",),
            exchange="ARCX",
            start=snapshot.scope.start,
            end=snapshot.scope.end,
            timeframe=Timeframe.ONE_DAY,
            adjustment=AdjustmentType.NONE,
        )
    )
    calendar_result = await provider.get_trading_calendar(
        TradingCalendarRequest(
            exchange="ARCX",
            start=snapshot.scope.start.date(),
            end=(snapshot.scope.end - timedelta(microseconds=1)).date(),
        )
    )
    coverage = MultiYearDatasetCoverageReport.create(
        research_range=expected_scope,
        sessions=calendar_result.sessions,
        bars=bars_result.bars,
    )
    actions = _frozen_actions(snapshot, store)
    ledger = CorporateActionLedger.from_snapshot(
        snapshot=snapshot,
        store=store,
        mode=CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS,
    )
    instruments = store.load_instruments(snapshot.snapshot_id)
    ledger.prepare(
        start=snapshot.scope.start,
        end=snapshot.scope.end,
        sessions=calendar_result.sessions,
        instruments=instruments,
        base_currency="USD",
    )
    safety = CorporateActionSafetyReport.create(
        research_range=expected_scope,
        actions=actions,
        source="frozen_snapshot",
        action_component_hash=ledger.provenance.component_hash,
        data_available=True,
    )
    eligibility = RealMarketResearchEligibilityGate.evaluate(
        coverage=coverage,
        safety=safety,
        snapshot_hash=snapshot.snapshot_hash,
        calendar_valid=True,
        snapshot_valid=store.validate(snapshot.snapshot_id).valid,
        adjustment=AdjustmentType.NONE,
        corporate_action_accounting=(
            CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS
        ),
        corporate_action_accounting_version=CORPORATE_ACTION_ACCOUNTING_VERSION,
        action_component_hash=ledger.provenance.component_hash,
    )
    economic_status = (
        RealMarketResearchEligibilityStatus.ELIGIBLE_FOR_ECONOMIC_BACKTEST_RESEARCH
    )
    if (
        not coverage.is_complete
        or len(bars_result.bars) != 753
        or safety.dividend_count != 12
        or safety.split_count != 0
        or eligibility.status is not economic_status
    ):
        raise RuntimeError("Frozen SPY economic requalification failed closed.")
    per_share_dividends = sum(
        (
            item.cash_amount or Decimal("0")
            for item in actions
            if item.action_type is CorporateActionType.CASH_DIVIDEND
        ),
        start=Decimal("0"),
    )
    return {
        "status": "succeeded",
        "network_access": "not_used",
        "strategy_evaluation": "not_run",
        "snapshot_id": str(snapshot.snapshot_id),
        "snapshot_hash": snapshot.snapshot_hash,
        "bars": len(bars_result.bars),
        "corporate_actions": len(actions),
        "dividends": safety.dividend_count,
        "splits": safety.split_count,
        "per_share_dividend_total": str(per_share_dividends),
        "corporate_action_component_hash": ledger.provenance.component_hash,
        "corporate_action_accounting_version": (CORPORATE_ACTION_ACCOUNTING_VERSION),
        "eligibility_status": eligibility.status.value,
        "eligibility_reason": eligibility.reason,
        "eligibility_hash": eligibility.eligibility_hash,
    }


def main() -> int:
    try:
        result = asyncio.run(requalify())
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
