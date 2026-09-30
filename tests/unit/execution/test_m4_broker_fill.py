"""M4-04 broker fill identity and deterministic Trade mapping tests."""

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest
from pydantic import ValidationError

from quantos.core.enums import OrderStatus, OrderType, Side
from quantos.core.models import Order
from quantos.execution.broker_fill import (
    BrokerFillEvent,
    FillErrorCode,
    FillProcessingError,
    create_trade,
)
from quantos.execution.broker_fill_artifacts import (
    M4BrokerFillArtifactError,
    M4BrokerFillArtifactStore,
    create_m4_broker_fill_artifacts,
)
from quantos.execution.broker_submission import BrokerAdapterIdentity

NOW = datetime(2026, 9, 30, tzinfo=timezone.utc)
ADAPTER = BrokerAdapterIdentity.create_fake(
    adapter_id="quantos.fake-broker", version="1.0.0"
)


def _fill(**changes: object) -> BrokerFillEvent:
    values = {
        "adapter": ADAPTER,
        "client_order_id": "qos-one",
        "broker_order_id": "fake-order",
        "broker_fill_id": "fill-1",
        "order_id": UUID("10000000-0000-0000-0000-000000000001"),
        "symbol": "AAA",
        "side": Side.BUY,
        "fill_quantity": Decimal("2"),
        "fill_price": Decimal("10"),
        "commission": Decimal("0.25"),
        "fill_timestamp": NOW,
        "received_at": NOW,
        "broker_sequence": 1,
    }
    values.update(changes)
    return BrokerFillEvent.create(**values)  # type: ignore[arg-type]


def _order() -> Order:
    return Order(
        order_id=UUID("10000000-0000-0000-0000-000000000001"),
        order_intent_id=UUID("20000000-0000-0000-0000-000000000001"),
        strategy_id="synthetic",
        symbol="AAA",
        side=Side.BUY,
        order_type=OrderType.MARKET,
        quantity=Decimal("10"),
        filled_quantity=Decimal("0"),
        status=OrderStatus.SUBMITTED,
        created_at=NOW,
        updated_at=NOW,
    )


def test_fill_and_trade_identity_are_stable_and_use_execution_time() -> None:
    first = _fill()
    second = _fill()
    assert first == second
    trade = create_trade(fill=first, order=_order())
    repeat = create_trade(fill=second, order=_order())
    assert trade == repeat and trade.timestamp == first.fill_timestamp
    assert trade.commission == Decimal("0.25") and trade.quantity == Decimal("2")


def test_missing_identity_and_invalid_financial_values_fail_closed() -> None:
    with pytest.raises(FillProcessingError) as missing:
        _fill(broker_fill_id=None)
    assert missing.value.code is FillErrorCode.FILL_IDENTITY_INSUFFICIENT
    for field, value in (
        ("fill_quantity", Decimal("0")),
        ("fill_price", Decimal("0")),
        ("commission", Decimal("-1")),
    ):
        with pytest.raises(ValidationError):
            _fill(**{field: value})


def test_side_symbol_and_order_mismatch_fail_closed() -> None:
    cases = (
        (_fill(side=Side.SELL), FillErrorCode.FILL_SIDE_MISMATCH),
        (_fill(symbol="BBB"), FillErrorCode.FILL_SYMBOL_MISMATCH),
        (
            _fill(order_id=UUID("30000000-0000-0000-0000-000000000001")),
            FillErrorCode.FILL_ORDER_MISMATCH,
        ),
    )
    for fill, code in cases:
        with pytest.raises(FillProcessingError) as caught:
            create_trade(fill=fill, order=_order())
        assert caught.value.code is code


def test_tampered_fill_hash_fails_validation() -> None:
    fill = _fill()
    with pytest.raises(ValidationError):
        BrokerFillEvent.model_validate(
            {**fill.model_dump(), "fill_price": Decimal("11")}
        )


def test_governance_artifacts_round_trip_and_zero_production(tmp_path: Path) -> None:
    values = create_m4_broker_fill_artifacts()
    store = M4BrokerFillArtifactStore(tmp_path / "m4-04")
    store.write_all(values)
    assert store.load_all() == values
    evaluation = values[2]
    assert len(evaluation.scenario_results) == 34
    assert (
        evaluation.real_broker_calls,
        evaluation.production_trades,
        evaluation.provider_calls,
        evaluation.paper_actions,
        evaluation.live_actions,
        evaluation.future_2027_access,
    ) == (0, 0, 0, 0, 0, 0)
    store.paths()[0].write_text("{}")
    with pytest.raises(M4BrokerFillArtifactError):
        store.load_all()
