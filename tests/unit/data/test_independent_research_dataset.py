"""M1-17 independent research dataset foundation safety tests."""

from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from quantos.core.enums import (
    AdjustmentType,
    CorporateActionType,
    Timeframe,
)
from quantos.core.models import Bar, CorporateAction
from quantos.data.adapters import TiingoEodAdapter
from quantos.data.real_market.independent_research_artifacts import (
    IndependentResearchDatasetArtifactStore,
)
from quantos.data.real_market.independent_research_calendar import (
    EARLY_CLOSE_DATES,
    EXPECTED_SESSIONS_BY_YEAR,
    SPECIAL_CLOSURES,
    calendar_hash,
    reviewed_us_equity_sessions,
    utc_close_for,
)
from quantos.data.real_market.independent_research_models import (
    ResearchDatasetContextExtension,
    ResearchDatasetFoundationBinding,
)
from quantos.data.real_market.independent_research_qualification import (
    corporate_action_component,
    qualify_instrument_coverage,
    validate_raw_none_request,
    warmup_evidence,
)
from quantos.data.real_market.independent_research_scope import (
    ACQUISITION_END,
    ACQUISITION_ORDER,
    DEVELOPMENT_END,
    DEVELOPMENT_SNAPSHOT_END,
    DEVELOPMENT_SNAPSHOT_START,
    DEVELOPMENT_START,
    FUTURE_HOLDOUT_YEAR,
    IWM_KEY,
    QQQ_KEY,
    SPY_INSTRUMENT_ID,
    SPY_KEY,
    TECHNICAL_CONTEXT_START,
    VALIDATION_END,
    VALIDATION_SNAPSHOT_END,
    VALIDATION_SNAPSHOT_START,
    VALIDATION_START,
    acquisition_ingestion_request,
    independent_research_instruments,
)
from quantos.data.snapshot import (
    DatasetComponent,
    DatasetComponentType,
    DatasetSnapshotRequest,
)
from quantos.data.snapshot.hashing import compute_snapshot_hash

UTC = timezone.utc


def _bars(symbol: str = "SPY", exchange: str = "ARCX") -> tuple[Bar, ...]:
    return tuple(
        Bar(
            symbol=symbol,
            exchange=exchange,
            timestamp=session.close_time,
            open=Decimal("10"),
            high=Decimal("11"),
            low=Decimal("9"),
            close=Decimal("10"),
            volume=Decimal("100"),
            timeframe=Timeframe.ONE_DAY,
        )
        for session in reviewed_us_equity_sessions(exchange)
    )


def test_scope_context_and_complete_universe_are_frozen() -> None:
    assert TECHNICAL_CONTEXT_START == datetime(2009, 12, 1, tzinfo=UTC)
    assert DEVELOPMENT_START == datetime(2010, 1, 1, tzinfo=UTC)
    assert DEVELOPMENT_END == datetime(2018, 1, 1, tzinfo=UTC)
    assert VALIDATION_START == DEVELOPMENT_END
    assert VALIDATION_END == datetime(2022, 1, 1, tzinfo=UTC)
    assert DEVELOPMENT_SNAPSHOT_START == TECHNICAL_CONTEXT_START
    assert DEVELOPMENT_SNAPSHOT_END == DEVELOPMENT_END
    assert VALIDATION_SNAPSHOT_START == datetime(2017, 12, 1, tzinfo=UTC)
    assert VALIDATION_SNAPSHOT_END == VALIDATION_END
    assert ACQUISITION_ORDER == (SPY_KEY, QQQ_KEY, IWM_KEY)
    assert {(item.symbol, item.exchange) for item in ACQUISITION_ORDER} == {
        ("SPY", "ARCX"),
        ("QQQ", "XNAS"),
        ("IWM", "ARCX"),
    }
    assert FUTURE_HOLDOUT_YEAR == 2027


def test_requests_are_bounded_before_2022_and_never_include_2027() -> None:
    for key in ACQUISITION_ORDER:
        request = acquisition_ingestion_request(key)
        assert request.start == TECHNICAL_CONTEXT_START
        assert request.end == ACQUISITION_END
        assert request.end.year == 2022
        url = TiingoEodAdapter._prices_url(key.symbol, request)
        assert "startDate=2009-12-01" in url
        assert "endDate=2021-12-31" in url
        assert "2022-01-01" not in url
        assert "2027" not in url
    with pytest.raises(ValueError, match="outside"):
        acquisition_ingestion_request(type(SPY_KEY)(symbol="DIA", exchange="ARCX"))


def test_instrument_master_facts_precede_scope_and_keep_real_exchanges() -> None:
    instruments = independent_research_instruments()
    assert tuple(item.symbol for item in instruments) == ("SPY", "QQQ", "IWM")
    assert tuple(item.exchange for item in instruments) == ("ARCX", "XNAS", "ARCX")
    assert all(
        item.listing_date is not None and item.listing_date < date(2010, 1, 1)
        for item in instruments
    )
    assert all(item.currency == "USD" for item in instruments)
    assert all(item.lot_size == Decimal("1") for item in instruments)
    assert all(item.tick_size == Decimal("0.01") for item in instruments)


@pytest.mark.parametrize("exchange", ["ARCX", "XNAS"])
def test_reviewed_calendar_is_multi_year_and_deterministic(exchange: str) -> None:
    sessions = reviewed_us_equity_sessions(exchange)
    counts = {
        year: sum(item.trading_date.year == year for item in sessions)
        for year in EXPECTED_SESSIONS_BY_YEAR
    }
    assert counts == EXPECTED_SESSIONS_BY_YEAR
    assert calendar_hash(sessions) == calendar_hash(
        reviewed_us_equity_sessions(exchange)
    )
    assert not ({item.trading_date for item in sessions} & SPECIAL_CLOSURES)
    actual_early = {
        item.trading_date
        for item in sessions
        if (item.close_time - item.open_time).total_seconds() < 6.5 * 60 * 60
    }
    assert actual_early == EARLY_CLOSE_DATES


def test_calendar_handles_dst_and_special_closures() -> None:
    sessions = reviewed_us_equity_sessions("ARCX")
    assert utc_close_for(sessions, date(2021, 1, 4)).hour == 21
    assert utc_close_for(sessions, date(2021, 7, 1)).hour == 20
    assert utc_close_for(sessions, date(2021, 11, 26)).hour == 18
    dates = {item.trading_date for item in sessions}
    assert date(2012, 10, 29) not in dates
    assert date(2012, 10, 30) not in dates
    assert date(2018, 12, 5) not in dates


def test_complete_per_year_coverage_passes() -> None:
    coverage = qualify_instrument_coverage(
        instrument=SPY_KEY,
        sessions=reviewed_us_equity_sessions("ARCX"),
        bars=_bars(),
    )
    assert len(coverage) == 13
    assert all(item.complete for item in coverage)
    assert {item.year: item.expected for item in coverage} == EXPECTED_SESSIONS_BY_YEAR


def test_missing_duplicate_and_invalid_coverage_fail_closed() -> None:
    sessions = reviewed_us_equity_sessions("ARCX")
    bars = _bars()
    with pytest.raises(ValueError, match="coverage"):
        qualify_instrument_coverage(
            instrument=SPY_KEY, sessions=sessions, bars=bars[:-1]
        )
    with pytest.raises(ValueError, match="coverage"):
        qualify_instrument_coverage(
            instrument=SPY_KEY, sessions=sessions, bars=(*bars, bars[-1])
        )
    invalid = bars[0].model_copy(update={"symbol": "QQQ", "exchange": "XNAS"})
    with pytest.raises(ValueError, match="coverage"):
        qualify_instrument_coverage(
            instrument=SPY_KEY, sessions=sessions, bars=(invalid, *bars[1:])
        )


def test_actions_support_explicit_empty_and_block_unsupported() -> None:
    empty = corporate_action_component(
        instrument=SPY_KEY, actions=(), content_hash="a" * 64
    )
    assert empty.explicit_component is True
    assert empty.total_count == 0
    dividend = CorporateAction(
        instrument_id=SPY_INSTRUMENT_ID,
        symbol="SPY",
        exchange="ARCX",
        action_type=CorporateActionType.CASH_DIVIDEND,
        ex_date=date(2010, 1, 4),
        cash_amount=Decimal("1"),
        currency="USD",
        source="tiingo:eod:v1",
    )
    supported = corporate_action_component(
        instrument=SPY_KEY, actions=(dividend,), content_hash="b" * 64
    )
    assert supported.cash_dividend_count == 1
    unsupported = CorporateAction(
        instrument_id=SPY_INSTRUMENT_ID,
        symbol="SPY",
        exchange="ARCX",
        action_type=CorporateActionType.STOCK_DIVIDEND,
        ex_date=date(2010, 1, 4),
        ratio_numerator=Decimal("2"),
        ratio_denominator=Decimal("1"),
        source="tiingo:eod:v1",
    )
    with pytest.raises(ValueError, match="Unsupported"):
        corporate_action_component(
            instrument=SPY_KEY,
            actions=(unsupported,),
            content_hash="c" * 64,
        )


def test_warmup_is_exactly_five_pre_start_bars_and_context_only() -> None:
    evidence = warmup_evidence(
        instrument=SPY_KEY,
        evaluation_start=DEVELOPMENT_START,
        bars=_bars(),
    )
    assert len(evidence.last_five_session_timestamps) == 5
    assert all(
        item < DEVELOPMENT_START for item in evidence.last_five_session_timestamps
    )
    assert evidence.context_only is True
    assert evidence.included_in_metrics is False
    extension = ResearchDatasetContextExtension(
        original_evaluation_start=DEVELOPMENT_START,
        technical_context_start=TECHNICAL_CONTEXT_START,
    )
    assert extension.context_in_metrics is False
    assert extension.changes_evaluation_range is False


def test_raw_none_is_the_only_allowed_adjustment() -> None:
    validate_raw_none_request(adjustment=AdjustmentType.NONE)
    with pytest.raises(ValueError, match="raw/NONE"):
        validate_raw_none_request(adjustment=AdjustmentType.BACKWARD)


def test_multi_instrument_snapshot_hash_and_binding_are_deterministic() -> None:
    request = DatasetSnapshotRequest(
        name="m1-17-test",
        created_by="test",
        instruments=ACQUISITION_ORDER,
        start=DEVELOPMENT_SNAPSHOT_START,
        end=DEVELOPMENT_SNAPSHOT_END,
        timeframe=Timeframe.ONE_DAY,
        adjustment=AdjustmentType.NONE,
    )
    components = tuple(
        DatasetComponent(
            component_type=DatasetComponentType.BAR_FILE,
            source="tiingo",
            relative_path=f"{key.exchange}/{key.symbol}.parquet",
            content_hash=str(index) * 64,
            schema_name="bars",
            schema_version=1,
            record_count=1,
            exchange=key.exchange,
            timeframe=Timeframe.ONE_DAY,
            year=2010,
        )
        for index, key in enumerate(ACQUISITION_ORDER, start=1)
    )
    first_hash = compute_snapshot_hash(scope=request, components=components)
    second_hash = compute_snapshot_hash(scope=request, components=components)
    assert first_hash == second_hash
    assert len(request.instruments) == 3
    first = ResearchDatasetFoundationBinding.create(
        ledger_hash="a" * 64,
        development_snapshot_hash=first_hash,
        validation_snapshot_hash="b" * 64,
        qualification_hash="c" * 64,
        revision_registry_hash="d" * 64,
        development_revision_binding_hash="e" * 64,
        validation_revision_binding_hash="f" * 64,
    )
    second = ResearchDatasetFoundationBinding.create(
        ledger_hash="a" * 64,
        development_snapshot_hash=second_hash,
        validation_snapshot_hash="b" * 64,
        qualification_hash="c" * 64,
        revision_registry_hash="d" * 64,
        development_revision_binding_hash="e" * 64,
        validation_revision_binding_hash="f" * 64,
    )
    assert first.binding_hash == second.binding_hash


def test_artifact_store_rejects_conflicting_binding(tmp_path: Path) -> None:
    store = IndependentResearchDatasetArtifactStore(tmp_path)
    first = ResearchDatasetFoundationBinding.create(
        ledger_hash="a" * 64,
        development_snapshot_hash="b" * 64,
        validation_snapshot_hash="c" * 64,
        qualification_hash="d" * 64,
        revision_registry_hash="e" * 64,
        development_revision_binding_hash="f" * 64,
        validation_revision_binding_hash="a" * 64,
    )
    second = ResearchDatasetFoundationBinding.create(
        ledger_hash="a" * 64,
        development_snapshot_hash="b" * 64,
        validation_snapshot_hash="c" * 64,
        qualification_hash="e" * 64,
        revision_registry_hash="e" * 64,
        development_revision_binding_hash="f" * 64,
        validation_revision_binding_hash="a" * 64,
    )
    store.write_binding(first)
    with pytest.raises(Exception, match="identity conflict"):
        store.write_binding(second)


def test_m1_17_has_no_execution_side_effect_imports() -> None:
    source = (
        Path(__file__).resolve().parents[3]
        / "scripts"
        / "acquire_independent_research_dataset.py"
    ).read_text(encoding="utf-8")
    forbidden = (
        "BacktestEngine(",
        "SimpleTrendFilter",
        "BenchmarkRunner",
        "ResearchComparison",
        "StrategyRuntimeFactory(",
    )
    assert all(value not in source for value in forbidden)
    assert '"strategy_invocations": 0' in source
    assert '"benchmark_invocations": 0' in source
    assert '"backtest_run_delta": 0' in source
    assert '"metrics_delta": 0' in source
    assert '"year_2027": "NOT_FETCHED / NOT_OBSERVED"' in source
