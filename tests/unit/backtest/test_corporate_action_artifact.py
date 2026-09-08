"""M1-09 result Artifact provenance coverage."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from quantos.backtest import (
    BacktestArtifactStore,
    BacktestRunResult,
    CorporateActionAppliedEvent,
)
from quantos.backtest.performance_models import BacktestArtifactType
from quantos.core.enums import (
    BacktestRunStatus,
    CorporateActionAccountingMode,
    CorporateActionType,
)
from tests.unit.backtest.test_artifacts import (
    RUN_ID,
    START,
    curve,
    metrics,
    persisted_run,
)


def test_result_artifact_persists_action_provenance_and_events(
    tmp_path: Path,
) -> None:
    component_hash = "a" * 64
    event = CorporateActionAppliedEvent(
        sequence=1,
        action_id=UUID("00000000-0000-0000-0000-000000000901"),
        action_type=CorporateActionType.CASH_DIVIDEND,
        instrument_id=UUID("00000000-0000-0000-0000-000000000902"),
        symbol="TEST_A",
        exchange="TESTEX",
        effective_date=date(2026, 1, 6),
        effective_timestamp=START,
        quantity_before=Decimal("1"),
        quantity_after=Decimal("1"),
        average_cost_before=Decimal("100"),
        average_cost_after=Decimal("100"),
        cash_before=Decimal("100"),
        cash_after=Decimal("108"),
        cash_amount_per_share=Decimal("8"),
        dividend_income=Decimal("8"),
        source_action_hash="b" * 64,
    )
    result = BacktestRunResult(
        run_id=RUN_ID,
        input_hash="6" * 64,
        strategy_version_id=UUID("00000000-0000-0000-0000-000000000903"),
        dataset_snapshot_id=UUID("00000000-0000-0000-0000-000000000904"),
        status=BacktestRunStatus.SUCCEEDED,
        started_at=START,
        finished_at=START,
        processed_bars=3,
        emitted_signals=0,
        emitted_order_intents=0,
        risk_passed_intents=0,
        risk_rejected_intents=0,
        orders_created=0,
        orders_filled=0,
        orders_rejected=0,
        orders_cancelled=0,
        trades_count=0,
        open_positions_count=0,
        ending_cash=Decimal("108"),
        market_value=Decimal("0"),
        ending_equity=Decimal("108"),
        realized_pnl=Decimal("0"),
        unrealized_pnl=Decimal("0"),
        dividend_income=Decimal("8"),
        corporate_action_accounting=(
            CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS
        ),
        corporate_action_component_hash=component_hash,
        corporate_actions_applied=1,
        dividends_applied=1,
        result_hash="7" * 64,
    )
    store = BacktestArtifactStore(tmp_path)
    bundle = store.write_success(
        run=persisted_run(),
        metrics=metrics(),
        curve=curve(),
        execution_result=result,
        corporate_action_events=(event,),
    )
    metadata = next(
        item
        for item in bundle.metadata
        if item.artifact_type is BacktestArtifactType.RESULT_SUMMARY
    )
    document = json.loads(store.validate(metadata).read_text(encoding="utf-8"))
    accounting = document["corporate_action_accounting"]

    assert accounting["mode"] == "explicit_raw_actions"
    assert accounting["accounting_version"] == 1
    assert accounting["action_component_hash"] == component_hash
    assert accounting["applied_count"] == 1
    assert accounting["total_dividend_income"] == "8"
    assert accounting["events"][0]["source_action_hash"] == "b" * 64
