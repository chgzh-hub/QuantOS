"""Position-sizing artifact and hash identity regression tests."""

import json
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from quantos.backtest import (
    BacktestArtifactStore,
    PositionSizingDecision,
    compute_backtest_config_hash,
    compute_backtest_result_hash,
)
from quantos.core.enums import PositionSizingMode, PositionSizingStatus
from tests.unit.backtest.helpers import make_config
from tests.unit.backtest.test_artifacts import START, curve, metrics, persisted_run


def decision() -> PositionSizingDecision:
    return PositionSizingDecision(
        sequence=1,
        intent_id=uuid4(),
        timestamp=START,
        target_percent=Decimal("1"),
        current_quantity=Decimal("0"),
        pre_trade_equity=Decimal("1000"),
        target_notional=Decimal("1000"),
        reference_price=Decimal("100"),
        simulated_price=Decimal("100"),
        unconstrained_target_quantity=Decimal("10"),
        sized_target_quantity=Decimal("10"),
        delta_quantity=Decimal("10"),
        lot_size=Decimal("1"),
        status=PositionSizingStatus.EXECUTE,
        reason="TARGET_PERCENT_BUY_DELTA",
    )


def test_sizing_identity_changes_config_hash_without_changing_legacy_document() -> None:
    legacy = make_config()
    explicit = make_config(
        position_sizing_mode=PositionSizingMode.TARGET_PERCENT,
        position_sizing_version=1,
    )

    assert compute_backtest_config_hash(legacy) != compute_backtest_config_hash(
        explicit
    )
    assert legacy.position_sizing_mode is None
    assert explicit.position_sizing_version == 1


def test_nonempty_sizing_decisions_change_result_identity() -> None:
    run_curve = curve()
    final = run_curve.points[-1]
    from quantos.backtest import BacktestPortfolioSnapshot

    portfolio = BacktestPortfolioSnapshot(
        timestamp=final.timestamp,
        base_currency="USD",
        initial_cash=Decimal("100"),
        cash=Decimal("108"),
        market_value=Decimal("0"),
        equity=Decimal("108"),
        realized_pnl=Decimal("8"),
        unrealized_pnl=Decimal("0"),
    )
    without = compute_backtest_result_hash(
        signals=(),
        order_intents=(),
        risk_decisions=(),
        orders=(),
        trades=(),
        final_portfolio=portfolio,
        processed_bars=3,
    )
    with_decision = compute_backtest_result_hash(
        signals=(),
        order_intents=(),
        risk_decisions=(),
        orders=(),
        trades=(),
        final_portfolio=portfolio,
        processed_bars=3,
        position_sizing_decisions=(decision(),),
    )
    assert without != with_decision


def test_sizing_decision_is_persisted_in_integrity_checked_result_artifact(
    tmp_path: Path,
) -> None:
    store = BacktestArtifactStore(tmp_path)
    bundle = store.write_success(
        run=persisted_run(),
        metrics=metrics(),
        curve=curve(),
        position_sizing_decisions=(decision(),),
    )
    summary = bundle.metadata[1]
    document = json.loads(store.validate(summary).read_text(encoding="utf-8"))

    assert summary.schema_version == 4
    assert document["schema_version"] == 4
    assert document["position_sizing"]["semantics_version"] == 1
    facts = document["position_sizing"]["decisions"][0]
    assert facts["target_percent"] == "1"
    assert facts["sized_target_quantity"] == "10"
    assert facts["status"] == "execute"
