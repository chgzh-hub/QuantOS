"""M1-09 Corporate Action portfolio accounting and frozen-ledger tests."""

import asyncio
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pyarrow.parquet as pq  # type: ignore[import-untyped]
import pytest

from quantos.backtest import (
    BacktestEngine,
    CorporateActionAccountingError,
    CorporateActionLedger,
    CorporateActionSnapshotError,
    PortfolioAccounting,
    ScheduledCorporateAction,
    corporate_action_hash,
)
from quantos.core.enums import (
    AdjustmentType,
    BacktestRunStatus,
    CorporateActionAccountingMode,
    CorporateActionType,
    Side,
)
from quantos.core.models import CorporateAction, Trade
from quantos.data.calendar import TradingCalendarRequest, TradingSession
from quantos.data.reference import (
    CORPORATE_ACTION_SCHEMA_VERSION,
    CorporateActionParquetCodec,
    LocalCorporateActionStore,
)
from quantos.data.snapshot import (
    DatasetComponent,
    DatasetComponentType,
    DatasetSnapshot,
    SnapshotDataProvider,
)
from quantos.data.snapshot.hashing import (
    compute_snapshot_hash,
    instrument_component,
)
from quantos.data.storage import compute_file_sha256
from tests.unit.backtest.helpers import (
    FIRST_BAR_TIME,
    SECOND_BAR_TIME,
    SnapshotFixture,
    make_bar,
    make_config,
    make_run_input,
    make_strategy_version,
    snapshot_fixture,
)
from tests.unit.backtest.test_engine_execution import BuyFirstBar


def snapshot_sessions(
    snapshot: DatasetSnapshot, fixture: SnapshotFixture
) -> tuple[TradingSession, ...]:
    result = asyncio.run(
        SnapshotDataProvider(snapshot.snapshot_id, fixture.store).get_trading_calendar(
            TradingCalendarRequest(
                exchange="TESTEX",
                start=snapshot.scope.start.date(),
                end=(snapshot.scope.end - timedelta(microseconds=1)).date(),
            )
        )
    )
    return result.sessions


def action(
    fixture: SnapshotFixture,
    action_type: CorporateActionType,
    *,
    ex_date: date = date(2026, 1, 6),
    action_id: UUID | None = None,
    cash_amount: Decimal | None = None,
    currency: str | None = None,
    numerator: Decimal | None = None,
    denominator: Decimal | None = None,
) -> CorporateAction:
    values: dict[str, object] = {
        "instrument_id": fixture.instruments[0].instrument_id,
        "symbol": fixture.instruments[0].symbol,
        "exchange": fixture.instruments[0].exchange,
        "action_type": action_type,
        "ex_date": ex_date,
        "source": "synthetic-m1-09",
    }
    if action_id is not None:
        values["action_id"] = action_id
    if cash_amount is not None:
        values["cash_amount"] = cash_amount
        values["currency"] = currency or fixture.instruments[0].currency
    if numerator is not None:
        values["ratio_numerator"] = numerator
        values["ratio_denominator"] = denominator
    return CorporateAction.model_validate(values)


def attach_action_component(
    fixture: SnapshotFixture,
    actions: tuple[CorporateAction, ...],
) -> tuple[DatasetSnapshot, CorporateActionLedger]:
    relative_path = Path("reference") / "corporate_actions" / f"m1-09-{uuid4()}.parquet"
    path = fixture.root / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(CorporateActionParquetCodec().actions_to_table(actions), path)
    component = DatasetComponent(
        component_type=DatasetComponentType.CORPORATE_ACTION_FILE,
        source="synthetic-m1-09",
        relative_path=relative_path.as_posix(),
        content_hash=compute_file_sha256(path),
        schema_name="corporate_actions",
        schema_version=CORPORATE_ACTION_SCHEMA_VERSION,
        record_count=len(actions),
        exchange="TESTEX",
        year=2026,
    )
    snapshot_id = uuid4()
    components = tuple(
        sorted(
            (
                *(
                    item
                    for item in fixture.snapshot.components
                    if item.component_type is not DatasetComponentType.INSTRUMENT_MASTER
                ),
                component,
                instrument_component(
                    snapshot_id=snapshot_id,
                    instruments=fixture.instruments,
                ),
            ),
            key=lambda item: (
                item.component_type.value,
                item.relative_path,
                item.content_hash,
            ),
        )
    )
    snapshot = DatasetSnapshot(
        snapshot_id=snapshot_id,
        name="M1-09 synthetic action snapshot",
        created_by="test-suite",
        scope=fixture.snapshot.scope,
        components=components,
        instrument_fingerprint=fixture.snapshot.instrument_fingerprint,
        snapshot_hash=compute_snapshot_hash(
            scope=fixture.snapshot.scope,
            components=components,
        ),
    )
    fixture.store.create(snapshot, fixture.instruments)
    ledger = CorporateActionLedger.from_snapshot(
        snapshot=snapshot,
        store=fixture.store,
        mode=CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS,
    )
    return snapshot, ledger


def scheduled(action_value: CorporateAction) -> ScheduledCorporateAction:
    return ScheduledCorporateAction(
        action=action_value,
        effective_timestamp=SECOND_BAR_TIME,
        source_action_hash=corporate_action_hash(action_value),
    )


def buy(accounting: PortfolioAccounting, quantity: str = "10") -> None:
    accounting.apply_trade(
        Trade(
            order_id=uuid4(),
            symbol="TEST_A",
            side=Side.BUY,
            quantity=Decimal(quantity),
            price=Decimal("100"),
            timestamp=FIRST_BAR_TIME,
            commission=Decimal("0"),
            strategy_id="synthetic-m1-09",
        ),
        exchange="TESTEX",
    )


def test_cash_dividend_is_exact_separate_income_and_conserved(
    tmp_path: Path,
) -> None:
    fixture = snapshot_fixture(tmp_path)
    accounting = PortfolioAccounting(Decimal("2000"), "CNY")
    buy(accounting)
    dividend = action(
        fixture,
        CorporateActionType.CASH_DIVIDEND,
        cash_amount=Decimal("2"),
    )

    event = accounting.apply_corporate_action(scheduled(dividend), sequence=1)
    snapshot = accounting.mark(
        make_bar(timestamp=SECOND_BAR_TIME).model_copy(
            update={
                "open": Decimal("98"),
                "high": Decimal("98"),
                "low": Decimal("98"),
                "close": Decimal("98"),
            }
        )
    )

    assert event.dividend_income == Decimal("20")
    assert event.quantity_before == event.quantity_after == Decimal("10")
    assert snapshot.cash == Decimal("1020")
    assert snapshot.dividend_income == Decimal("20")
    assert snapshot.realized_pnl == Decimal("0")
    assert snapshot.unrealized_pnl == Decimal("-20")
    assert snapshot.equity == snapshot.initial_cash


def test_dividend_without_position_has_zero_cash_effect(tmp_path: Path) -> None:
    fixture = snapshot_fixture(tmp_path)
    accounting = PortfolioAccounting(Decimal("1000"), "CNY")
    dividend = action(
        fixture,
        CorporateActionType.CASH_DIVIDEND,
        cash_amount=Decimal("1.25"),
    )

    event = accounting.apply_corporate_action(scheduled(dividend), sequence=1)

    assert event.quantity_before == Decimal("0")
    assert event.dividend_income == Decimal("0")
    assert event.cash_before == event.cash_after == Decimal("1000")


@pytest.mark.parametrize(
    ("action_type", "numerator", "denominator", "expected_quantity", "expected_cost"),
    [
        (CorporateActionType.SPLIT, "2", "1", "20", "50"),
        (CorporateActionType.REVERSE_SPLIT, "1", "2", "5", "200"),
    ],
)
def test_split_transforms_quantity_and_average_cost_without_cash_or_basis_change(
    tmp_path: Path,
    action_type: CorporateActionType,
    numerator: str,
    denominator: str,
    expected_quantity: str,
    expected_cost: str,
) -> None:
    fixture = snapshot_fixture(tmp_path)
    accounting = PortfolioAccounting(Decimal("2000"), "CNY")
    buy(accounting)
    before = accounting.snapshot()
    split = action(
        fixture,
        action_type,
        numerator=Decimal(numerator),
        denominator=Decimal(denominator),
    )

    event = accounting.apply_corporate_action(scheduled(split), sequence=1)
    position = accounting.snapshot().get_position("TEST_A", "TESTEX")

    assert position is not None
    assert position.quantity == Decimal(expected_quantity)
    assert position.average_price == Decimal(expected_cost)
    assert position.quantity * position.average_price == Decimal("1000")
    assert event.cash_before == event.cash_after == before.cash


def test_missing_action_component_fails_closed(tmp_path: Path) -> None:
    fixture = snapshot_fixture(tmp_path)

    with pytest.raises(CorporateActionSnapshotError, match="requires"):
        CorporateActionLedger.from_snapshot(
            snapshot=fixture.snapshot,
            store=fixture.store,
            mode=CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS,
        )


def test_explicit_empty_action_component_is_valid(tmp_path: Path) -> None:
    fixture = snapshot_fixture(tmp_path)
    snapshot, ledger = attach_action_component(fixture, ())

    ledger.prepare(
        start=snapshot.scope.start,
        end=snapshot.scope.end,
        sessions=snapshot_sessions(snapshot, fixture),
        instruments=fixture.instruments,
        base_currency="CNY",
    )

    assert ledger.provenance.source_record_count == 0
    assert ledger.actions_for(exchange="TESTEX", trading_date=date(2026, 1, 6)) == ()


def test_tampered_action_component_fails_snapshot_validation(tmp_path: Path) -> None:
    fixture = snapshot_fixture(tmp_path)
    dividend = action(
        fixture,
        CorporateActionType.CASH_DIVIDEND,
        cash_amount=Decimal("1"),
    )
    snapshot, _ = attach_action_component(fixture, (dividend,))
    component = next(
        item
        for item in snapshot.components
        if item.component_type is DatasetComponentType.CORPORATE_ACTION_FILE
    )
    fixture.store.component_path(component).write_bytes(b"tampered-test-data")

    with pytest.raises(CorporateActionSnapshotError, match="failed validation"):
        CorporateActionLedger.from_snapshot(
            snapshot=snapshot,
            store=fixture.store,
            mode=CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS,
        )


def test_mixed_action_types_same_date_fail_closed(tmp_path: Path) -> None:
    fixture = snapshot_fixture(tmp_path)
    actions = (
        action(
            fixture,
            CorporateActionType.CASH_DIVIDEND,
            cash_amount=Decimal("1"),
        ),
        action(
            fixture,
            CorporateActionType.SPLIT,
            numerator=Decimal("2"),
            denominator=Decimal("1"),
        ),
    )
    snapshot, ledger = attach_action_component(fixture, actions)

    with pytest.raises(CorporateActionAccountingError, match="Mixed"):
        ledger.prepare(
            start=snapshot.scope.start,
            end=snapshot.scope.end,
            sessions=snapshot_sessions(snapshot, fixture),
            instruments=fixture.instruments,
            base_currency="CNY",
        )


def test_explicit_accounting_rejects_adjusted_config() -> None:
    with pytest.raises(ValueError, match="raw/NONE"):
        make_config(
            adjustment=AdjustmentType.FORWARD,
            corporate_action_accounting=(
                CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS
            ),
        )


def test_engine_applies_dividend_before_ex_date_fill_and_bar(tmp_path: Path) -> None:
    fixture = snapshot_fixture(tmp_path)
    dividend = action(
        fixture,
        CorporateActionType.CASH_DIVIDEND,
        cash_amount=Decimal("2"),
    )
    snapshot, ledger = attach_action_component(fixture, (dividend,))
    config = make_config(
        initial_cash=Decimal("1000"),
        corporate_action_accounting=(
            CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS
        ),
    )
    version = make_strategy_version()
    execution = asyncio.run(
        BacktestEngine(
            SnapshotDataProvider(snapshot.snapshot_id, fixture.store),
            corporate_action_ledger=ledger,
        ).execute(
            run_input=make_run_input(
                version,
                snapshot,
                config,
                corporate_action_component_hash=ledger.provenance.component_hash,
            ),
            snapshot=snapshot,
            strategy_version=version,
            strategy=BuyFirstBar(version),
        )
    )

    assert execution.result.status is BacktestRunStatus.SUCCEEDED
    assert execution.result.dividend_income == Decimal("0")
    assert execution.corporate_action_events[0].quantity_before == Decimal("0")
    trace_day_two = tuple(
        item.event_type
        for item in execution.trace
        if item.timestamp.date() == SECOND_BAR_TIME.date()
    )
    assert trace_day_two[:2] == ("corporate_action_applied", "bar")


def test_pending_order_at_split_boundary_fails_closed(tmp_path: Path) -> None:
    fixture = snapshot_fixture(tmp_path)
    split = action(
        fixture,
        CorporateActionType.SPLIT,
        numerator=Decimal("2"),
        denominator=Decimal("1"),
    )
    snapshot, ledger = attach_action_component(fixture, (split,))
    config = make_config(
        corporate_action_accounting=(CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS)
    )
    version = make_strategy_version()
    execution = asyncio.run(
        BacktestEngine(
            SnapshotDataProvider(snapshot.snapshot_id, fixture.store),
            corporate_action_ledger=ledger,
        ).execute(
            run_input=make_run_input(
                version,
                snapshot,
                config,
                corporate_action_component_hash=ledger.provenance.component_hash,
            ),
            snapshot=snapshot,
            strategy_version=version,
            strategy=BuyFirstBar(version),
        )
    )

    assert execution.result.status is BacktestRunStatus.FAILED
    assert execution.result.error_code == "backtest_execution_failed"
    assert execution.corporate_action_events == ()


def test_ledger_exactly_once_and_reusable_per_run(tmp_path: Path) -> None:
    fixture = snapshot_fixture(tmp_path)
    dividend = action(
        fixture,
        CorporateActionType.CASH_DIVIDEND,
        cash_amount=Decimal("1"),
    )
    snapshot, ledger = attach_action_component(fixture, (dividend,))
    sessions = snapshot_sessions(snapshot, fixture)
    ledger.prepare(
        start=snapshot.scope.start,
        end=snapshot.scope.end,
        sessions=sessions,
        instruments=fixture.instruments,
        base_currency="CNY",
    )
    item = ledger.actions_for(exchange="TESTEX", trading_date=date(2026, 1, 6))[0]
    ledger.mark_applied(item)
    assert ledger.actions_for(exchange="TESTEX", trading_date=date(2026, 1, 6)) == ()

    ledger.prepare(
        start=snapshot.scope.start,
        end=snapshot.scope.end,
        sessions=sessions,
        instruments=fixture.instruments,
        base_currency="CNY",
    )
    assert (
        len(ledger.actions_for(exchange="TESTEX", trading_date=date(2026, 1, 6))) == 1
    )


def test_action_component_provenance_changes_input_hash(tmp_path: Path) -> None:
    fixture = snapshot_fixture(tmp_path)
    first_snapshot, first_ledger = attach_action_component(fixture, ())
    second_snapshot, second_ledger = attach_action_component(
        fixture,
        (
            action(
                fixture,
                CorporateActionType.CASH_DIVIDEND,
                cash_amount=Decimal("1"),
            ),
        ),
    )
    version = make_strategy_version()
    config = make_config(
        corporate_action_accounting=(CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS)
    )

    first = make_run_input(
        version,
        first_snapshot,
        config,
        corporate_action_component_hash=first_ledger.provenance.component_hash,
    )
    second = make_run_input(
        version,
        second_snapshot,
        config,
        corporate_action_component_hash=second_ledger.provenance.component_hash,
    )

    assert (
        first.corporate_action_component_hash != second.corporate_action_component_hash
    )
    assert first.input_hash != second.input_hash


def test_current_action_store_drift_does_not_change_frozen_snapshot(
    tmp_path: Path,
) -> None:
    fixture = snapshot_fixture(tmp_path)
    frozen_action = action(
        fixture,
        CorporateActionType.CASH_DIVIDEND,
        action_id=UUID("00000000-0000-0000-0000-000000000991"),
        cash_amount=Decimal("1"),
    )
    snapshot, ledger_before = attach_action_component(fixture, (frozen_action,))
    drift_action = action(
        fixture,
        CorporateActionType.CASH_DIVIDEND,
        action_id=UUID("00000000-0000-0000-0000-000000000992"),
        cash_amount=Decimal("9"),
    )
    asyncio.run(
        LocalCorporateActionStore(fixture.root).write_corporate_actions(
            (drift_action,),
            source="synthetic-m1-09",
        )
    )
    ledger_after = CorporateActionLedger.from_snapshot(
        snapshot=snapshot,
        store=fixture.store,
        mode=CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS,
    )
    sessions = snapshot_sessions(snapshot, fixture)
    for ledger in (ledger_before, ledger_after):
        ledger.prepare(
            start=snapshot.scope.start,
            end=snapshot.scope.end,
            sessions=sessions,
            instruments=fixture.instruments,
            base_currency="CNY",
        )

    before = ledger_before.actions_for(exchange="TESTEX", trading_date=date(2026, 1, 6))
    after = ledger_after.actions_for(exchange="TESTEX", trading_date=date(2026, 1, 6))
    assert ledger_after.provenance == ledger_before.provenance
    assert tuple(item.action.action_id for item in after) == (frozen_action.action_id,)
    assert after == before
