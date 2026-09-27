"""M3-02 deterministic portfolio state and valuation tests."""

from __future__ import annotations

import asyncio
import inspect
import json
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid5

import pytest
from pydantic import ValidationError

from quantos.core.enums import (
    OrderIntentType,
    OrderType,
    PositionSide,
    Side,
)
from quantos.core.models import OrderIntent, PortfolioSnapshot, Position
from quantos.portfolio import (
    SYNTHETIC_FIXTURE_REGISTRY,
    CashBalance,
    DeterministicPortfolioService,
    EquityStatus,
    M3PortfolioValuationArchitecture,
    M3PortfolioValuationEvaluation,
    M3PortfolioValuationStore,
    MarkConflictStatus,
    MarkStalenessStatus,
    PortfolioMarketContext,
    PortfolioMarketMark,
    PortfolioValuation,
    PortfolioValuationArtifactError,
    PortfolioValuationEngine,
    PortfolioValuationError,
    PortfolioValuationErrorCode,
    RatioStatus,
    UnrealizedPnLConsistency,
    build_synthetic_fixture,
    m3_testing_valuation_policy,
    run_synthetic_fixture_registry,
)
from quantos.portfolio.models import PortfolioValuationPolicy
from quantos.portfolio.synthetic import SYNTHETIC_NAMESPACE, SYNTHETIC_NOW
from quantos.risk import (
    ApprovedMarketContext,
    IntentNormalizationService,
    RiskContext,
    RiskTraceability,
    m3_testing_policy,
)

NOW = SYNTHETIC_NOW
PORTFOLIO_ID = UUID("00000000-0000-0000-0000-000000003002")


def value_fixture(name: str) -> PortfolioValuation:
    snapshot, cash, market = build_synthetic_fixture(name)
    return PortfolioValuationEngine().value(
        snapshot=snapshot,
        cash=cash,
        market_context=market,
        policy=m3_testing_valuation_policy(),
        valuation_timestamp=NOW,
    )


def position(
    *,
    symbol: str = "AAA",
    quantity: str = "1",
    average_price: str = "100",
    market_price: str = "100",
    side: PositionSide = PositionSide.NET,
    realized_pnl: str = "0",
    unrealized_pnl: str | None = None,
) -> Position:
    quantity_value = Decimal(quantity)
    average = Decimal(average_price)
    market = Decimal(market_price)
    return Position(
        symbol=symbol,
        quantity=quantity_value,
        average_price=average,
        market_price=market,
        unrealized_pnl=(
            quantity_value * (market - average)
            if unrealized_pnl is None
            else Decimal(unrealized_pnl)
        ),
        realized_pnl=Decimal(realized_pnl),
        position_side=side,
    )


def mark(
    *,
    symbol: str = "AAA",
    exchange: str = "XNYS",
    currency: str = "USD",
    price: str = "100",
    timestamp: datetime = NOW,
) -> PortfolioMarketMark:
    return PortfolioMarketMark.create(
        instrument_id=uuid5(SYNTHETIC_NAMESPACE, f"{symbol}:{exchange}"),
        symbol=symbol,
        exchange=exchange,
        currency=currency,
        price=Decimal(price),
        timestamp=timestamp,
        source_identity="synthetic-test",
    )


def bundle(
    *,
    positions: tuple[Position, ...],
    cash: str,
    marks: tuple[PortfolioMarketMark, ...],
    realized_pnl: str = "0",
) -> tuple[PortfolioSnapshot, CashBalance, PortfolioMarketContext]:
    cash_value = Decimal(cash)
    market_value = sum(
        (item.quantity * item.market_price for item in positions),
        start=Decimal("0"),
    )
    unrealized = sum((item.unrealized_pnl for item in positions), start=Decimal("0"))
    snapshot = PortfolioSnapshot(
        portfolio_id=PORTFOLIO_ID,
        timestamp=NOW,
        cash=cash_value,
        market_value=market_value,
        total_equity=cash_value + market_value,
        unrealized_pnl=unrealized,
        realized_pnl=Decimal(realized_pnl),
        positions=positions,
    )
    return (
        snapshot,
        CashBalance(
            currency="USD",
            available_cash=cash_value,
            settled_cash=cash_value,
            total_cash=cash_value,
        ),
        PortfolioMarketContext.create(marks=marks),
    )


def value_bundle(
    values: tuple[PortfolioSnapshot, CashBalance, PortfolioMarketContext],
    *,
    policy: PortfolioValuationPolicy | None = None,
) -> PortfolioValuation:
    snapshot, cash, market = values
    return PortfolioValuationEngine().value(
        snapshot=snapshot,
        cash=cash,
        market_context=market,
        policy=policy or m3_testing_valuation_policy(),
        valuation_timestamp=NOW,
    )


def test_policy_is_testing_immutable_deterministic_and_has_no_default_stale_age() -> (
    None
):
    first = m3_testing_valuation_policy()
    second = m3_testing_valuation_policy()
    assert first == second
    assert first.status.value == "testing"
    assert first.max_mark_age_seconds is None
    assert len(first.policy_hash) == 64
    with pytest.raises(ValidationError, match="frozen"):
        first.name = "changed"


def test_market_context_is_canonical_and_deterministic() -> None:
    first = mark(symbol="AAA")
    second = mark(symbol="BBB")
    left = PortfolioMarketContext.create(marks=(second, first))
    right = PortfolioMarketContext.create(marks=(first, second))
    assert left == right
    assert tuple(item.symbol for item in left.marks) == ("AAA", "BBB")
    assert len(left.context_hash) == 64


@pytest.mark.parametrize(
    ("fixture", "expected_market", "expected_unrealized"),
    [
        ("one_long_position", Decimal("200"), Decimal("20")),
        ("short_generic_position", Decimal("-180"), Decimal("20")),
        ("net_positive_position", Decimal("200"), Decimal("20")),
        ("net_negative_position", Decimal("-180"), Decimal("20")),
    ],
)
def test_long_short_and_net_market_value_and_pnl(
    fixture: str, expected_market: Decimal, expected_unrealized: Decimal
) -> None:
    value = value_fixture(fixture)
    assert value.total_market_value == expected_market
    assert value.unrealized_pnl == expected_unrealized
    assert isinstance(value.total_market_value, Decimal)
    assert isinstance(value.unrealized_pnl, Decimal)


@pytest.mark.parametrize(
    ("quantity", "side", "average", "approved", "expected"),
    [
        ("2", PositionSide.LONG, "100", "110", "20"),
        ("2", PositionSide.LONG, "100", "90", "-20"),
        ("-2", PositionSide.SHORT, "100", "90", "20"),
        ("-2", PositionSide.SHORT, "100", "110", "-20"),
        ("2", PositionSide.NET, "100", "110", "20"),
        ("-2", PositionSide.NET, "100", "90", "20"),
    ],
)
def test_unrealized_pnl_signed_semantics(
    quantity: str,
    side: PositionSide,
    average: str,
    approved: str,
    expected: str,
) -> None:
    source = position(
        quantity=quantity,
        average_price=average,
        market_price=average,
        side=side,
    )
    value = value_bundle(
        bundle(
            positions=(source,),
            cash="1000",
            marks=(mark(price=approved),),
        )
    )
    assert value.positions[0].unrealized_pnl == Decimal(expected)


def test_realized_pnl_comes_from_accounting_snapshot() -> None:
    source = position(realized_pnl="3")
    value = value_bundle(
        bundle(
            positions=(source,),
            cash="1000",
            marks=(mark(),),
            realized_pnl="17",
        )
    )
    assert value.realized_pnl == Decimal("17")
    assert value.positions[0].realized_pnl == Decimal("3")


def test_equity_nav_exposure_ratios_and_weights_are_exact_decimal() -> None:
    long = position(
        symbol="AAA", quantity="2", market_price="100", side=PositionSide.LONG
    )
    short = position(
        symbol="BBB", quantity="-1", market_price="50", side=PositionSide.SHORT
    )
    value = value_bundle(
        bundle(
            positions=(short, long),
            cash="850",
            marks=(mark(symbol="BBB", price="50"), mark(symbol="AAA", price="100")),
        )
    )
    assert value.total_market_value == Decimal("150")
    assert value.equity == value.nav == Decimal("1000")
    assert value.gross_exposure == Decimal("250")
    assert value.net_exposure == Decimal("150")
    assert value.gross_exposure_ratio == Decimal("0.25")
    assert value.net_exposure_ratio == Decimal("0.15")
    assert tuple(item.signed_weight for item in value.positions) == (
        Decimal("0.2"),
        Decimal("-0.05"),
    )
    assert tuple(item.absolute_weight for item in value.positions) == (
        Decimal("0.2"),
        Decimal("0.05"),
    )


def test_cash_only_portfolio_has_equity_and_nav_without_marks() -> None:
    value = value_fixture("empty_cash_only_portfolio")
    assert value.equity == value.nav == Decimal("1000")
    assert value.positions == ()
    assert value.gross_exposure == value.net_exposure == Decimal("0")


def test_zero_equity_has_explicit_undefined_ratios_and_weights() -> None:
    value = value_fixture("zero_equity_portfolio")
    assert value.equity_status is EquityStatus.ZERO
    assert value.ratio_status is RatioStatus.ZERO_EQUITY_RATIO_UNDEFINED
    assert value.gross_exposure_ratio is None
    assert value.net_exposure_ratio is None
    assert value.positions[0].signed_weight is None
    assert value.positions[0].absolute_weight is None


def test_negative_equity_is_a_deterministic_fact_not_a_risk_decision() -> None:
    value = value_fixture("negative_equity_portfolio")
    assert value.equity == Decimal("-100")
    assert value.equity_status is EquityStatus.NEGATIVE
    assert value.positions[0].signed_weight == Decimal("-1")
    assert value.positions[0].absolute_weight == Decimal("1")


@pytest.mark.parametrize(
    ("fixture", "code"),
    [
        ("missing_mark", PortfolioValuationErrorCode.MISSING_MARK),
        ("future_mark", PortfolioValuationErrorCode.FUTURE_MARK),
        (
            "duplicate_position",
            PortfolioValuationErrorCode.DUPLICATE_POSITION_STATE,
        ),
        (
            "multi_currency_without_fx",
            PortfolioValuationErrorCode.FX_CONTEXT_REQUIRED,
        ),
    ],
)
def test_fail_safe_fixture_errors(
    fixture: str, code: PortfolioValuationErrorCode
) -> None:
    snapshot, cash, context = build_synthetic_fixture(fixture)
    with pytest.raises(PortfolioValuationError) as caught:
        PortfolioValuationEngine().value(
            snapshot=snapshot,
            cash=cash,
            market_context=context,
            policy=m3_testing_valuation_policy(),
            valuation_timestamp=NOW,
        )
    assert caught.value.code is code


def test_mark_requires_timezone_and_positive_decimal() -> None:
    with pytest.raises(ValidationError):
        mark(timestamp=datetime(2026, 9, 27))
    with pytest.raises(ValidationError):
        mark(price="0")


def test_stale_mark_is_unspecified_without_threshold_and_rejected_with_policy() -> None:
    source = position()
    old_mark = mark(timestamp=NOW - timedelta(seconds=2))
    unspecified = value_bundle(
        bundle(positions=(source,), cash="1000", marks=(old_mark,))
    )
    assert (
        unspecified.positions[0].mark_staleness
        is MarkStalenessStatus.STALE_POLICY_UNSPECIFIED
    )
    explicit = PortfolioValuationPolicy.create_testing(
        version="1.0.0",
        name="explicit synthetic max age",
        valuation_currency="USD",
        created_at=NOW,
        max_mark_age_seconds=Decimal("1"),
    )
    with pytest.raises(PortfolioValuationError) as caught:
        value_bundle(
            bundle(positions=(source,), cash="1000", marks=(old_mark,)),
            policy=explicit,
        )
    assert caught.value.code is PortfolioValuationErrorCode.STALE_MARK


def test_full_instrument_identity_ambiguity_fails_safe() -> None:
    source = position()
    values = bundle(
        positions=(source,),
        cash="1000",
        marks=(mark(exchange="XNYS"), mark(exchange="XNAS")),
    )
    with pytest.raises(PortfolioValuationError) as caught:
        value_bundle(values)
    assert (
        caught.value.code is PortfolioValuationErrorCode.AMBIGUOUS_INSTRUMENT_IDENTITY
    )


def test_mark_conflict_uses_approved_mark_and_preserves_source_for_audit() -> None:
    value = value_fixture("mark_conflict")
    item = value.positions[0]
    assert item.source_market_price == Decimal("90")
    assert item.approved_mark_price == Decimal("100")
    assert item.mark_conflict is MarkConflictStatus.APPROVED_MARK_DIFFERS
    assert item.market_value == Decimal("100")


def test_unrealized_source_inconsistency_is_explicit_and_recomputed() -> None:
    source = position(unrealized_pnl="999")
    snapshot, cash, market = bundle(
        positions=(source,), cash="1000", marks=(mark(price="110"),)
    )
    snapshot = snapshot.model_copy(update={"unrealized_pnl": Decimal("999")})
    value = PortfolioValuationEngine().value(
        snapshot=snapshot,
        cash=cash,
        market_context=market,
        policy=m3_testing_valuation_policy(),
        valuation_timestamp=NOW,
    )
    item = value.positions[0]
    assert (
        item.unrealized_pnl_consistency is UnrealizedPnLConsistency.SOURCE_INCONSISTENT
    )
    assert item.source_unrealized_pnl == Decimal("999")
    assert item.unrealized_pnl == Decimal("10")


def test_invalid_source_snapshot_aggregate_and_zero_market_price_fail_safe() -> None:
    snapshot, cash, market = bundle(
        positions=(position(),), cash="1000", marks=(mark(),)
    )
    invalid = snapshot.model_copy(update={"total_equity": Decimal("999")})
    with pytest.raises(PortfolioValuationError) as aggregate_error:
        value_bundle((invalid, cash, market))
    assert (
        aggregate_error.value.code is PortfolioValuationErrorCode.INVALID_POSITION_STATE
    )

    zero_position = position(market_price="0", average_price="0")
    with pytest.raises(PortfolioValuationError) as position_error:
        value_bundle(bundle(positions=(zero_position,), cash="1000", marks=(mark(),)))
    assert (
        position_error.value.code is PortfolioValuationErrorCode.INVALID_POSITION_STATE
    )


def test_canonical_position_order_and_hash_ignore_input_tuple_order() -> None:
    first = position(symbol="AAA", side=PositionSide.LONG)
    second = position(symbol="BBB", side=PositionSide.NET)
    marks = (mark(symbol="AAA"), mark(symbol="BBB"))
    left = value_bundle(bundle(positions=(second, first), cash="1000", marks=marks))
    right = value_bundle(bundle(positions=(first, second), cash="1000", marks=marks))
    assert left == right
    assert tuple(item.symbol for item in left.positions) == ("AAA", "BBB")


def test_changed_mark_cash_and_position_change_valuation_identity() -> None:
    base = value_fixture("one_long_position")
    changed_mark = value_bundle(
        bundle(
            positions=(position(quantity="2", average_price="90"),),
            cash="1000",
            marks=(mark(price="101"),),
        )
    )
    changed_cash = value_bundle(
        bundle(
            positions=(position(quantity="2", average_price="90"),),
            cash="1001",
            marks=(mark(),),
        )
    )
    changed_position = value_fixture("multiple_long_positions")
    assert (
        len(
            {
                base.valuation_hash,
                changed_mark.valuation_hash,
                changed_cash.valuation_hash,
                changed_position.valuation_hash,
            }
        )
        == 4
    )


def test_service_lifecycle_and_valuation() -> None:
    async def exercise() -> None:
        service = DeterministicPortfolioService()
        snapshot, cash, market = build_synthetic_fixture("one_long_position")
        await service.start()
        assert service.started
        value = await service.value_snapshot(
            snapshot=snapshot,
            cash=cash,
            market_context=market,
            policy=m3_testing_valuation_policy(),
            valuation_timestamp=NOW,
        )
        assert value == value_fixture("one_long_position")
        await service.stop()
        assert not service.started

    asyncio.run(exercise())


def test_risk_context_binds_deterministic_snapshot_and_changes_with_mark() -> None:
    valuation = value_fixture("one_long_position")
    risk_snapshot = valuation.to_portfolio_snapshot()
    intent = OrderIntent(
        order_intent_id=UUID("00000000-0000-0000-0000-000000003211"),
        strategy_id="m3-02-integration",
        symbol="AAA",
        side=Side.BUY,
        order_type=OrderType.MARKET,
        intent_type=OrderIntentType.TARGET_PERCENT,
        target_percent=Decimal("0.5"),
        created_at=NOW,
    )
    approved = ApprovedMarketContext.create(
        symbol="AAA",
        as_of=NOW,
        reference_price=Decimal("100"),
        source_identity="m3-02-valuation",
    )
    policy = m3_testing_policy()

    def context_for(snapshot: PortfolioSnapshot) -> RiskContext:
        normalized = IntentNormalizationService().normalize(
            intent=intent, portfolio=snapshot, market_context=approved
        )
        return RiskContext.create(
            order_intent=intent,
            normalized_intent=normalized,
            portfolio_snapshot=snapshot,
            market_context=approved,
            policy=policy,
            evaluation_timestamp=NOW,
            traceability=RiskTraceability(
                correlation_id=UUID("00000000-0000-0000-0000-000000003212"),
                strategy_id=intent.strategy_id,
            ),
        )

    first = context_for(risk_snapshot)
    repeated = context_for(valuation.to_portfolio_snapshot())
    changed = value_bundle(
        bundle(
            positions=(position(quantity="2", average_price="90"),),
            cash="1000",
            marks=(mark(price="101"),),
        )
    )
    changed_snapshot = changed.to_portfolio_snapshot()
    normalized = IntentNormalizationService().normalize(
        intent=intent, portfolio=changed_snapshot, market_context=approved
    )
    assert first.idempotency == repeated.idempotency
    assert (
        first.idempotency.portfolio_snapshot_hash
        != RiskContext.create(
            order_intent=intent,
            normalized_intent=normalized,
            portfolio_snapshot=changed_snapshot,
            market_context=approved,
            policy=policy,
            evaluation_timestamp=NOW,
            traceability=first.traceability,
        ).idempotency.portfolio_snapshot_hash
    )


def test_synthetic_registry_is_complete_and_deterministic() -> None:
    first = run_synthetic_fixture_registry()
    second = run_synthetic_fixture_registry()
    assert first == second
    assert tuple(item.fixture for item in first) == SYNTHETIC_FIXTURE_REGISTRY
    assert len(first) == 14


def test_artifacts_are_deterministic_reloadable_tamper_safe_and_zero_side_effect(
    tmp_path: Path,
) -> None:
    architecture = M3PortfolioValuationArchitecture.create()
    evaluation = M3PortfolioValuationEvaluation.create(
        architecture, fixture_outcomes=run_synthetic_fixture_registry()
    )
    assert architecture == M3PortfolioValuationArchitecture.create()
    assert evaluation == M3PortfolioValuationEvaluation.create(
        architecture, fixture_outcomes=run_synthetic_fixture_registry()
    )
    assert set(evaluation.zero_side_effect_audit.model_dump().values()) == {0}
    store = M3PortfolioValuationStore(tmp_path)
    store.write_architecture(architecture)
    store.write_evaluation(evaluation)
    assert store.load_architecture() == architecture
    assert store.load_evaluation() == evaluation

    conflict = architecture.model_copy(update={"decimal_only": False})
    with pytest.raises(PortfolioValuationArtifactError, match="identity conflict"):
        store.write_architecture(conflict)

    payload = json.loads(store.evaluation_path.read_text(encoding="utf-8"))
    payload["zero_side_effect_audit"]["provider_calls"] = 1
    store.evaluation_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(PortfolioValuationArtifactError, match="integrity"):
        store.load_evaluation()


def test_valuation_code_has_no_provider_broker_order_trade_or_float_dependency() -> (
    None
):
    from quantos.portfolio import engine, service

    source = inspect.getsource(engine) + inspect.getsource(service)
    assert "quantos.data.providers" not in source
    assert "quantos.execution" not in source
    assert "RiskEngine" not in source
    assert "float(" not in source
    assert "2027" not in source
