"""M2-08 closure, domain-boundary, and M3 handoff tests."""

from __future__ import annotations

import inspect
import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import cast
from uuid import uuid4

import pytest
from pydantic import ValidationError

from quantos.backtest import BacktestContext
from quantos.core.enums import (
    OrderIntentType,
    OrderType,
    PositionSide,
    RiskDecisionType,
    Side,
    Timeframe,
)
from quantos.core.models import (
    Bar,
    OrderIntent,
    PortfolioSnapshot,
    Position,
    RiskDecision,
    Signal,
)
from quantos.research.exceptions import ResearchProtocolError
from quantos.research.m2_engineering_closure_artifacts import (
    M2EngineeringClosureStore,
)
from quantos.research.m2_engineering_closure_models import (
    M2_07_ENGINEERING_PROVENANCE_HASH,
    M2_07_HARDENING_HASH,
    M2_07_REPAIR_HASH,
    M2ToM3PortfolioRiskHandoff,
    StrategyAssemblyEngineeringClosure,
    domain_model_identities,
)
from quantos.strategy.research import assembly
from quantos.strategy.research.target_percent import _emit_target

ROOT = Path(__file__).resolve().parents[3]
M2_08_ROOT = ROOT / "data" / "parquet" / "research" / "m2-08"
UTC = timezone.utc
NOW = datetime(2026, 1, 2, tzinfo=UTC)


def closure() -> StrategyAssemblyEngineeringClosure:
    return StrategyAssemblyEngineeringClosure.create(
        engineering_provenance_hash=M2_07_ENGINEERING_PROVENANCE_HASH,
        repair_hash=M2_07_REPAIR_HASH,
        hardening_hash=M2_07_HARDENING_HASH,
    )


class RecordingContext:
    def __init__(self) -> None:
        self.strategy_id = uuid4()
        self.strategy_version = "1.0.0"
        self.signals: list[Signal] = []
        self.intents: list[OrderIntent] = []

    def emit_signal(self, signal: Signal) -> None:
        self.signals.append(signal)

    def emit_order_intent(self, intent: OrderIntent) -> None:
        self.intents.append(intent)


def test_strategy_boundary_emits_order_intent_and_has_no_execution_shortcut() -> None:
    source = inspect.getsource(assembly)
    assert "BrokerAdapter" not in source
    assert "Trade(" not in source
    assert "Order(" not in source

    context = RecordingContext()
    bar = Bar(
        symbol="SYNTH",
        exchange="TEST",
        timestamp=NOW,
        open=Decimal("100"),
        high=Decimal("100"),
        low=Decimal("100"),
        close=Decimal("100"),
        volume=Decimal("1"),
        timeframe=Timeframe.ONE_DAY,
    )
    _emit_target(
        cast(BacktestContext, context),
        bar,
        target_percent=Decimal("1"),
        side=Side.BUY,
        reason="SYNTHETIC_ENGINEERING_ONLY",
    )
    assert len(context.intents) == 1
    assert isinstance(context.intents[0], OrderIntent)
    assert context.intents[0].intent_type is OrderIntentType.TARGET_PERCENT
    assert context.intents[0].target_percent == Decimal("1")


@pytest.mark.parametrize(
    ("intent_type", "field", "value"),
    [
        (OrderIntentType.QUANTITY, "quantity", Decimal("2")),
        (OrderIntentType.TARGET_POSITION, "target_quantity", Decimal("0")),
        (OrderIntentType.TARGET_PERCENT, "target_percent", Decimal("0.25")),
    ],
)
def test_order_intent_supports_each_exact_decimal_semantic(
    intent_type: OrderIntentType, field: str, value: Decimal
) -> None:
    intent = OrderIntent.model_validate(
        {
            "strategy_id": "synthetic-strategy",
            "symbol": "SYNTH",
            "side": Side.BUY,
            "order_type": OrderType.MARKET,
            "intent_type": intent_type,
            "created_at": NOW,
            field: value,
        }
    )
    assert getattr(intent, field) == value
    assert isinstance(getattr(intent, field), Decimal)
    assert intent.created_at.tzinfo is not None


def test_order_intent_exclusivity_limit_and_utc_invariants() -> None:
    common: dict[str, object] = {
        "strategy_id": "synthetic-strategy",
        "symbol": "SYNTH",
        "side": Side.BUY,
        "intent_type": OrderIntentType.TARGET_PERCENT,
    }
    with pytest.raises(ValidationError, match="only the value matching"):
        OrderIntent.model_validate(
            {
                **common,
                "order_type": OrderType.MARKET,
                "target_percent": Decimal("1"),
                "quantity": Decimal("1"),
                "created_at": NOW,
            }
        )
    with pytest.raises(ValidationError, match="limit orders require"):
        OrderIntent.model_validate(
            {
                **common,
                "order_type": OrderType.LIMIT,
                "target_percent": Decimal("1"),
                "created_at": NOW,
            }
        )
    with pytest.raises(ValidationError, match="timezone information"):
        OrderIntent.model_validate(
            {
                **common,
                "order_type": OrderType.MARKET,
                "target_percent": Decimal("1"),
                "created_at": datetime(2026, 1, 2),
            }
        )


@pytest.mark.parametrize(
    ("decision", "modification"),
    [
        (RiskDecisionType.PASS, {}),
        (RiskDecisionType.MODIFY, {"modified_target_percent": Decimal("0.5")}),
        (RiskDecisionType.REJECT, {}),
    ],
)
def test_risk_decision_contract(
    decision: RiskDecisionType, modification: dict[str, Decimal]
) -> None:
    intent_id = uuid4()
    result = RiskDecision.model_validate(
        {
            "order_intent_id": intent_id,
            "decision": decision,
            "timestamp": NOW,
            "reason": "SYNTHETIC_ENGINEERING_ONLY",
            **modification,
        }
    )
    assert result.order_intent_id == intent_id
    assert result.decision is decision


def test_modify_requires_explicit_change_and_other_decisions_reject_changes() -> None:
    with pytest.raises(ValidationError, match="MODIFY requires"):
        RiskDecision(
            order_intent_id=uuid4(),
            decision=RiskDecisionType.MODIFY,
            timestamp=NOW,
            reason="missing modification",
        )
    with pytest.raises(ValidationError, match="only valid for MODIFY"):
        RiskDecision(
            order_intent_id=uuid4(),
            decision=RiskDecisionType.PASS,
            timestamp=NOW,
            reason="invalid modification",
            modified_quantity=Decimal("1"),
        )


def test_position_generic_semantics_and_snapshot_immutability() -> None:
    long_position = Position(
        symbol="SYNTH",
        quantity=Decimal("1"),
        average_price=Decimal("100"),
        market_price=Decimal("101"),
        unrealized_pnl=Decimal("1"),
        realized_pnl=Decimal("0"),
        position_side=PositionSide.LONG,
    )
    short_position = long_position.model_copy(
        update={"quantity": Decimal("-1"), "position_side": PositionSide.SHORT}
    )
    net_position = long_position.model_copy(
        update={"quantity": Decimal("-1"), "position_side": PositionSide.NET}
    )
    assert short_position.quantity < 0
    assert net_position.quantity < 0
    with pytest.raises(ValidationError, match="LONG position"):
        Position(
            **long_position.model_dump(exclude={"quantity"}), quantity=Decimal("-1")
        )

    snapshot = PortfolioSnapshot(
        timestamp=NOW,
        cash=Decimal("100"),
        market_value=Decimal("101"),
        total_equity=Decimal("201"),
        unrealized_pnl=Decimal("1"),
        realized_pnl=Decimal("0"),
        positions=(long_position,),
    )
    assert isinstance(snapshot.positions, tuple)
    with pytest.raises(ValidationError, match="frozen"):
        snapshot.cash = Decimal("0")


def test_handoff_freezes_non_bypass_policy_and_records_real_model_gaps() -> None:
    handoff = M2ToM3PortfolioRiskHandoff.create(closure())
    assert handoff.non_bypassable_risk
    assert handoff.execution_requires_bound_risk_decision
    assert not handoff.rejected_intent_may_execute
    assert not handoff.current_policy_is_domain_capability_limit
    assert handoff.current_policy_constraints == (
        "LONG_ONLY",
        "CASH_ONLY",
        "NO_LEVERAGE",
        "NO_SHORT",
    )
    assert any("strategy_version" in item for item in handoff.m3_traceability_gaps)
    assert any("risk_decision_id" in item for item in handoff.m3_traceability_gaps)
    assert not handoff.arbitrary_production_thresholds_defined
    assert not handoff.strategy_performance_dependency
    assert handoff.strategy_approval_delta == handoff.paper_live_delta == 0


def test_reused_model_identities_are_deterministic_and_exact() -> None:
    first = domain_model_identities()
    second = domain_model_identities()
    assert first == second
    assert tuple(item.model_name for item in first) == (
        "OrderIntent",
        "PortfolioSnapshot",
        "Position",
        "RiskDecision",
    )
    assert all(item.reused_without_parallel_model for item in first)
    assert all(len(item.schema_hash) == 64 for item in first)


def test_closure_and_handoff_are_deterministic() -> None:
    first_closure = closure()
    second_closure = closure()
    first_handoff = M2ToM3PortfolioRiskHandoff.create(first_closure)
    second_handoff = M2ToM3PortfolioRiskHandoff.create(second_closure)
    assert first_closure == second_closure
    assert first_handoff == second_handoff
    assert first_closure.empirically_selected_assembly_candidate is None
    assert first_closure.c4_role == "ENGINEERING_REFERENCE_ONLY"
    assert first_closure.zero_execution_audit.future_2027_access == 0


def test_artifact_store_reload_tamper_and_conflict(tmp_path: Path) -> None:
    value = closure()
    handoff = M2ToM3PortfolioRiskHandoff.create(value)
    store = M2EngineeringClosureStore(tmp_path)
    store.write_closure(value)
    store.write_handoff(handoff)
    assert store.load_closure() == value
    assert store.load_handoff() == handoff
    store.write_closure(value)

    conflicting = value.model_copy(update={"research_boundary_preserved": False})
    with pytest.raises(ResearchProtocolError, match="identity conflict"):
        store.write_closure(conflicting)

    payload = json.loads(store.handoff_path.read_text(encoding="utf-8"))
    payload["non_bypassable_risk"] = False
    store.handoff_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ResearchProtocolError, match="integrity"):
        store.load_handoff()


def test_persistent_m2_08_artifacts_are_complete_and_zero_execution() -> None:
    store = M2EngineeringClosureStore(M2_08_ROOT)
    assert store.is_complete()
    value = store.load_closure()
    handoff = store.load_handoff()
    assert value.engineering_state == "M2_ASSEMBLY_ENGINEERING_COMPLETE"
    assert value.overall_state == "M2_ENGINEERING_COMPLETE_RESEARCH_DEFERRED"
    assert handoff.m3_readiness_state == "READY_FOR_M3_PORTFOLIO_RISK_ENGINEERING"
    assert set(value.zero_execution_audit.model_dump().values()) == {0}
