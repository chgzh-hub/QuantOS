"""Freeze M3-03 portfolio trade-accounting artifacts without side effects."""

from __future__ import annotations

import json
import subprocess
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from quantos.core.enums import Side
from quantos.core.models import Trade
from quantos.portfolio.accounting_artifacts import (
    M3_02_ARCHITECTURE_HASH,
    M3_02_EVALUATION_HASH,
    M3PortfolioTradeAccountingArchitecture,
    M3PortfolioTradeAccountingEvaluation,
    M3PortfolioTradeAccountingStore,
)
from quantos.portfolio.accounting_engine import PortfolioAccountingEngine
from quantos.portfolio.accounting_models import (
    AccountingInstrumentIdentity,
    PortfolioAccountingState,
    TradeAccountingContext,
)
from quantos.portfolio.accounting_synthetic import (
    SYNTHETIC_ACCOUNTING_NOW,
    m3_testing_accounting_policy,
    run_synthetic_accounting_fixture_registry,
)
from quantos.portfolio.engine import PortfolioValuationEngine
from quantos.portfolio.foundation_artifacts import M3PortfolioValuationStore
from quantos.portfolio.models import PortfolioMarketContext, PortfolioMarketMark
from quantos.portfolio.synthetic import m3_testing_valuation_policy

ROOT = Path(__file__).resolve().parents[1]
M3_02_ROOT = ROOT / "data" / "parquet" / "governance" / "m3-02"
M3_03_ROOT = ROOT / "data" / "parquet" / "governance" / "m3-03"
INITIAL_HEAD = "3ac19365e53d17ce6ef2a83c9a79609ee210657c"
PORTFOLIO_ID = UUID("00000000-0000-0000-0000-000000003303")
INSTRUMENT_ID = UUID("00000000-0000-0000-0000-000000003304")
TRADE_ID = UUID("00000000-0000-0000-0000-000000003305")
ORDER_ID = UUID("00000000-0000-0000-0000-000000003306")


def _git_head() -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _assert_authority() -> None:
    if _git_head() != INITIAL_HEAD:
        raise RuntimeError("M3-03 Git baseline changed")
    store = M3PortfolioValuationStore(M3_02_ROOT)
    architecture = store.load_architecture()
    evaluation = store.load_evaluation()
    if (
        architecture.architecture_hash != M3_02_ARCHITECTURE_HASH
        or evaluation.evaluation_hash != M3_02_EVALUATION_HASH
        or evaluation.state != "M3_PORTFOLIO_VALUATION_ENGINE_READY"
    ):
        raise RuntimeError("M3-03 M3-02 authority differs; fail closed")


def _assert_valuation_integration() -> None:
    accounting_policy = m3_testing_accounting_policy()
    engine = PortfolioAccountingEngine()
    valuation_engine = PortfolioValuationEngine()
    for commission, expected_equity, expected_unrealized in (
        ("0", "10000", "0"),
        ("3", "9997", "-3"),
    ):
        state = PortfolioAccountingState.create_initial(
            portfolio_id=PORTFOLIO_ID,
            base_currency="USD",
            cash=Decimal("10000"),
            accounting_timestamp=SYNTHETIC_ACCOUNTING_NOW,
            policy=accounting_policy,
        )
        trade = Trade(
            trade_id=TRADE_ID,
            order_id=ORDER_ID,
            symbol="AAA",
            side=Side.BUY,
            quantity=Decimal("2"),
            price=Decimal("100"),
            timestamp=SYNTHETIC_ACCOUNTING_NOW,
            commission=Decimal(commission),
            strategy_id="synthetic-m3-03",
        )
        instrument = AccountingInstrumentIdentity(
            instrument_id=INSTRUMENT_ID,
            symbol="AAA",
            exchange="XNYS",
            currency="USD",
        )
        application = engine.apply_trade(
            prior_state=state,
            trade=trade,
            context=TradeAccountingContext.create(
                trade_id=trade.trade_id, instrument=instrument
            ),
            policy=accounting_policy,
        )
        mark = PortfolioMarketMark.create(
            instrument_id=INSTRUMENT_ID,
            symbol="AAA",
            exchange="XNYS",
            currency="USD",
            price=Decimal("100"),
            timestamp=SYNTHETIC_ACCOUNTING_NOW,
            source_identity="m3-03-synthetic-approved-mark",
        )
        valuation = valuation_engine.value(
            snapshot=application.state.to_portfolio_snapshot(),
            cash=application.state.cash_balance(),
            market_context=PortfolioMarketContext.create(marks=(mark,)),
            policy=m3_testing_valuation_policy(),
            valuation_timestamp=SYNTHETIC_ACCOUNTING_NOW,
        )
        if valuation.equity != Decimal(
            expected_equity
        ) or valuation.unrealized_pnl != Decimal(expected_unrealized):
            raise RuntimeError("M3-03 valuation integration invariant differs")


def freeze_m3_portfolio_trade_accounting() -> dict[str, object]:
    _assert_authority()
    outcomes = run_synthetic_accounting_fixture_registry()
    _assert_valuation_integration()
    architecture = M3PortfolioTradeAccountingArchitecture.create()
    evaluation = M3PortfolioTradeAccountingEvaluation.create(
        architecture, fixture_outcomes=outcomes
    )
    store = M3PortfolioTradeAccountingStore(M3_03_ROOT)
    if not store.is_empty() and not store.is_complete():
        raise RuntimeError("M3-03 contains a partial artifact set; fail closed")
    store.write_architecture(architecture)
    store.write_evaluation(evaluation)
    final_architecture = store.load_architecture()
    final_evaluation = store.load_evaluation()
    return {
        "status": "succeeded",
        "state": final_evaluation.state,
        "architecture_hash": final_architecture.architecture_hash,
        "evaluation_hash": final_evaluation.evaluation_hash,
        "testing_policy_hash": final_architecture.policy.policy_hash,
        "fixture_count": len(final_evaluation.fixture_registry),
        "database_migration": "NONE",
        **final_evaluation.zero_side_effect_audit.model_dump(),
    }


def main() -> int:
    try:
        result = freeze_m3_portfolio_trade_accounting()
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
