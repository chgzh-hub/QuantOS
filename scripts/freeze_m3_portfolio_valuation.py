"""Freeze M3-02 portfolio valuation artifacts without trading side effects."""

from __future__ import annotations

import json
import subprocess
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from quantos.core.enums import OrderIntentType, OrderType, Side
from quantos.core.models import OrderIntent, PortfolioSnapshot
from quantos.portfolio.engine import PortfolioValuationEngine
from quantos.portfolio.foundation_artifacts import (
    M3_01_ARCHITECTURE_HASH,
    M3_01_AUDIT_FOUNDATION_HASH,
    M3_01_POLICY_FOUNDATION_HASH,
    M3PortfolioValuationArchitecture,
    M3PortfolioValuationEvaluation,
    M3PortfolioValuationStore,
)
from quantos.portfolio.models import (
    CashBalance,
    PortfolioMarketContext,
    PortfolioMarketMark,
)
from quantos.portfolio.synthetic import (
    SYNTHETIC_NOW,
    build_synthetic_fixture,
    m3_testing_valuation_policy,
    run_synthetic_fixture_registry,
)
from quantos.risk import (
    ApprovedMarketContext,
    IntentNormalizationService,
    M3PortfolioRiskFoundationStore,
    RiskContext,
    RiskTraceability,
    m3_testing_policy,
)

ROOT = Path(__file__).resolve().parents[1]
M3_01_ROOT = ROOT / "data" / "parquet" / "governance" / "m3-01"
M3_02_ROOT = ROOT / "data" / "parquet" / "governance" / "m3-02"
INITIAL_HEAD = "566e474152fdf23e2816754acd45900df4b82b31"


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
        raise RuntimeError("M3-02 Git baseline changed.")
    store = M3PortfolioRiskFoundationStore(M3_01_ROOT)
    architecture = store.load_architecture()
    policy = store.load_policy()
    audit = store.load_audit()
    if (
        architecture.architecture_hash != M3_01_ARCHITECTURE_HASH
        or policy.foundation_hash != M3_01_POLICY_FOUNDATION_HASH
        or audit.audit_hash != M3_01_AUDIT_FOUNDATION_HASH
        or architecture.readiness_state != "M3_PORTFOLIO_RISK_FOUNDATION_READY"
    ):
        raise RuntimeError("M3-02 authority differs; fail closed.")


def _assert_risk_context_integration() -> None:
    engine = PortfolioValuationEngine()
    snapshot, cash, market = build_synthetic_fixture("one_long_position")
    valuation_policy = m3_testing_valuation_policy()
    valuation = engine.value(
        snapshot=snapshot,
        cash=cash,
        market_context=market,
        policy=valuation_policy,
        valuation_timestamp=SYNTHETIC_NOW,
    )
    risk_snapshot = valuation.to_portfolio_snapshot()
    intent = OrderIntent(
        order_intent_id=UUID("00000000-0000-0000-0000-000000003201"),
        strategy_id="m3-02-synthetic-integration",
        symbol="AAA",
        side=Side.BUY,
        order_type=OrderType.MARKET,
        intent_type=OrderIntentType.TARGET_PERCENT,
        target_percent=Decimal("0.5"),
        created_at=SYNTHETIC_NOW,
    )
    approved = ApprovedMarketContext.create(
        symbol="AAA",
        as_of=SYNTHETIC_NOW,
        reference_price=Decimal("100"),
        source_identity="m3-02-approved-valuation",
    )
    risk_policy = m3_testing_policy()
    normalized = IntentNormalizationService().normalize(
        intent=intent,
        portfolio=risk_snapshot,
        market_context=approved,
    )

    def build_risk_context() -> RiskContext:
        return RiskContext.create(
            order_intent=intent,
            normalized_intent=normalized,
            portfolio_snapshot=risk_snapshot,
            market_context=approved,
            policy=risk_policy,
            evaluation_timestamp=SYNTHETIC_NOW,
            traceability=RiskTraceability(
                correlation_id=UUID("00000000-0000-0000-0000-000000003202"),
                strategy_id=intent.strategy_id,
                strategy_version="synthetic",
            ),
        )

    first = build_risk_context()
    second = build_risk_context()
    if first.idempotency != second.idempotency:
        raise RuntimeError("Repeated valuation RiskContext identity differs.")

    source_mark = market.marks[0]
    changed_mark = PortfolioMarketMark.create(
        instrument_id=source_mark.instrument_id,
        symbol=source_mark.symbol,
        exchange=source_mark.exchange,
        currency=source_mark.currency,
        price=Decimal("101"),
        timestamp=source_mark.timestamp,
        source_identity=source_mark.source_identity,
    )
    changed_mark_value = engine.value(
        snapshot=snapshot,
        cash=cash,
        market_context=PortfolioMarketContext.create(marks=(changed_mark,)),
        policy=valuation_policy,
        valuation_timestamp=SYNTHETIC_NOW,
    )
    changed_cash_amount = cash.total_cash + Decimal("1")
    changed_snapshot = PortfolioSnapshot(
        portfolio_id=snapshot.portfolio_id,
        timestamp=snapshot.timestamp,
        cash=changed_cash_amount,
        market_value=snapshot.market_value,
        total_equity=changed_cash_amount + snapshot.market_value,
        unrealized_pnl=snapshot.unrealized_pnl,
        realized_pnl=snapshot.realized_pnl,
        positions=snapshot.positions,
    )
    changed_cash_value = engine.value(
        snapshot=changed_snapshot,
        cash=CashBalance(
            currency="USD",
            available_cash=changed_cash_amount,
            settled_cash=changed_cash_amount,
            total_cash=changed_cash_amount,
        ),
        market_context=market,
        policy=valuation_policy,
        valuation_timestamp=SYNTHETIC_NOW,
    )
    changed_position_snapshot, changed_position_cash, changed_position_market = (
        build_synthetic_fixture("multiple_long_positions")
    )
    changed_position_value = engine.value(
        snapshot=changed_position_snapshot,
        cash=changed_position_cash,
        market_context=changed_position_market,
        policy=valuation_policy,
        valuation_timestamp=SYNTHETIC_NOW,
    )
    changed_hashes = {
        changed_mark_value.valuation_hash,
        changed_cash_value.valuation_hash,
        changed_position_value.valuation_hash,
    }
    if valuation.valuation_hash in changed_hashes or len(changed_hashes) != 3:
        raise RuntimeError("Changed valuation inputs did not change identity.")


def freeze_m3_portfolio_valuation() -> dict[str, object]:
    _assert_authority()
    outcomes = run_synthetic_fixture_registry()
    _assert_risk_context_integration()
    architecture = M3PortfolioValuationArchitecture.create()
    evaluation = M3PortfolioValuationEvaluation.create(
        architecture, fixture_outcomes=outcomes
    )
    store = M3PortfolioValuationStore(M3_02_ROOT)
    if not store.is_empty() and not store.is_complete():
        raise RuntimeError("M3-02 contains a partial artifact set; fail closed.")
    store.write_architecture(architecture)
    store.write_evaluation(evaluation)
    final_architecture = store.load_architecture()
    final_evaluation = store.load_evaluation()
    return {
        "status": "succeeded",
        "state": final_evaluation.state,
        "architecture_hash": final_architecture.architecture_hash,
        "evaluation_hash": final_evaluation.evaluation_hash,
        "testing_policy_hash": final_architecture.valuation_policy.policy_hash,
        "fixture_count": len(final_evaluation.fixture_registry),
        "database_migration": "NONE",
        **final_evaluation.zero_side_effect_audit.model_dump(),
    }


def main() -> int:
    try:
        result = freeze_m3_portfolio_valuation()
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
