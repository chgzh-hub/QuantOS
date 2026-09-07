"""Contracts for the first read-only real-market Provider boundary."""

import asyncio
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from quantos.core.enums import AdjustmentType, Timeframe
from quantos.data.adapters import (
    AlphaVantageDailyAdapter,
    ExternalDataProviderError,
    ProviderInstrumentMappingRegistry,
    UrllibJsonTransport,
)
from quantos.data.ingestion import IngestionRequest
from quantos.data.real_market import RealMarketDatasetRequest
from tests.fixtures.real_market import (
    SESSION_DATES,
    SPY_KEY,
    StaticJsonTransport,
    alpha_vantage_payload,
    real_market_components,
    regular_session,
    spy_mapping,
)


def ingestion_request(**changes: object) -> IngestionRequest:
    values: dict[str, object] = {
        "source": "alpha_vantage",
        "exchange": "ARCX",
        "timeframe": Timeframe.ONE_DAY,
        "start": datetime(2024, 1, 2, tzinfo=timezone.utc),
        "end": datetime(2024, 1, 17, tzinfo=timezone.utc),
        "requested_symbols": ("SPY",),
    }
    values.update(changes)
    return IngestionRequest.model_validate(values)


def request() -> RealMarketDatasetRequest:
    return RealMarketDatasetRequest.create(
        instruments=(SPY_KEY,),
        start=datetime(2024, 1, 2, tzinfo=timezone.utc),
        end=datetime(2024, 1, 17, tzinfo=timezone.utc),
        created_by="human:test",
    )


def test_request_is_frozen_and_hash_deterministic() -> None:
    first = request()
    second = request().model_copy(update={"created_by": "human:other"})
    assert first.request_hash == second.request_hash
    assert first.timeframe is Timeframe.ONE_DAY
    assert first.adjustment is AdjustmentType.NONE
    with pytest.raises(ValidationError, match="frozen"):
        first.created_by = "changed"


@pytest.mark.parametrize(
    "changes",
    [
        {"timeframe": Timeframe.ONE_HOUR},
        {"adjustment": AdjustmentType.FORWARD},
        {"adapter_version": 99},
        {"request_hash": "f" * 64},
    ],
)
def test_request_rejects_scope_or_hash_tampering(changes: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        RealMarketDatasetRequest.model_validate({**request().model_dump(), **changes})


def test_request_rejects_naive_time_and_duplicate_identity() -> None:
    with pytest.raises(ValueError, match="timezone"):
        RealMarketDatasetRequest.create(
            instruments=(SPY_KEY,),
            start=datetime(2024, 1, 2),
            end=datetime(2024, 1, 17, tzinfo=timezone.utc),
            created_by="human:test",
        )
    with pytest.raises(ValidationError, match="distinct"):
        RealMarketDatasetRequest.create(
            instruments=(SPY_KEY, SPY_KEY),
            start=datetime(2024, 1, 2, tzinfo=timezone.utc),
            end=datetime(2024, 1, 17, tzinfo=timezone.utc),
            created_by="human:test",
        )


def test_mapping_is_explicit_and_unknown_identity_fails() -> None:
    registry = ProviderInstrumentMappingRegistry((spy_mapping(),))
    assert registry.resolve("SPY", "arcx").provider_symbol == "SPY"
    with pytest.raises(ExternalDataProviderError, match="explicit"):
        registry.resolve("SPY", "XNYS")
    with pytest.raises(ValueError, match="unique"):
        ProviderInstrumentMappingRegistry((spy_mapping(), spy_mapping()))


def test_adapter_maps_exact_decimal_volume_and_session_close(tmp_path: Path) -> None:
    async def scenario() -> None:
        components = await real_market_components(tmp_path)
        records = await components.adapter.fetch_bars(ingestion_request())
        assert len(records) == 10
        assert records[0].raw_open == "470.00"
        assert records[0].raw_close == "470.50"
        assert records[0].raw_volume == "80000000"
        assert records[0].raw_timestamp == "2024-01-02T21:00:00+00:00"
        assert Decimal(str(records[0].raw_open)) == Decimal("470.00")

    asyncio.run(scenario())


def test_provider_float_is_stabilized_before_decimal_conversion(tmp_path: Path) -> None:
    async def scenario() -> None:
        payload = alpha_vantage_payload(dates=(SESSION_DATES[0],), prices=("470",))
        series = payload["Time Series (Daily)"]
        assert isinstance(series, dict)
        record = series[SESSION_DATES[0].isoformat()]
        assert isinstance(record, dict)
        record["1. open"] = 470.125
        components = await real_market_components(
            tmp_path, payload=payload, dates=(SESSION_DATES[0],)
        )
        records = await components.adapter.fetch_bars(ingestion_request())
        assert records[0].raw_open == "470.125"
        assert Decimal(str(records[0].raw_open)) == Decimal("470.125")

    asyncio.run(scenario())


def test_daily_close_uses_exchange_dst_rules() -> None:
    winter = regular_session(SESSION_DATES[0])
    summer = regular_session(SESSION_DATES[0].replace(month=7, day=2))
    assert winter.close_time.astimezone(timezone.utc).hour == 21
    assert summer.close_time.astimezone(timezone.utc).hour == 20


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"Error Message": "bad request"},
        {
            "Meta Data": {
                "2. Symbol": "OTHER",
                "5. Time Zone": "US/Eastern",
            },
            "Time Series (Daily)": {},
        },
    ],
)
def test_malformed_or_provider_error_response_fails_safely(
    tmp_path: Path, payload: object
) -> None:
    async def scenario() -> None:
        components = await real_market_components(tmp_path, payload=payload)
        with pytest.raises(ExternalDataProviderError):
            await components.adapter.fetch_bars(ingestion_request())

    asyncio.run(scenario())


def test_provider_bar_without_explicit_session_is_rejected(tmp_path: Path) -> None:
    async def scenario() -> None:
        holiday = SESSION_DATES[-1].replace(day=15)
        payload = alpha_vantage_payload(
            dates=SESSION_DATES + (holiday,),
            prices=("470",) * 11,
        )
        components = await real_market_components(tmp_path, payload=payload)
        with pytest.raises(ExternalDataProviderError, match="Trading Session"):
            await components.adapter.fetch_bars(ingestion_request())

    asyncio.run(scenario())


def test_transport_exception_never_exposes_credential(tmp_path: Path) -> None:
    class FailingTransport:
        async def get_json(self, url: str, *, timeout_seconds: float) -> object:
            del timeout_seconds
            raise RuntimeError(url)

    async def scenario() -> None:
        components = await real_market_components(tmp_path)
        adapter = AlphaVantageDailyAdapter(
            api_key="do-not-leak-this",
            mappings=components.mappings,
            calendar_store=components.calendar,
            transport=FailingTransport(),
        )
        with pytest.raises(ExternalDataProviderError) as captured:
            await adapter.fetch_bars(ingestion_request())
        assert "do-not-leak-this" not in str(captured.value)
        assert "https://" not in str(captured.value)

    asyncio.run(scenario())


def test_environment_constructor_fails_closed_without_credential(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def scenario() -> None:
        components = await real_market_components(tmp_path)
        monkeypatch.delenv("QUANTOS_ALPHA_VANTAGE_API_KEY", raising=False)
        with pytest.raises(ExternalDataProviderError, match="environment"):
            AlphaVantageDailyAdapter.from_environment(
                mappings=components.mappings,
                calendar_store=components.calendar,
                transport=StaticJsonTransport(alpha_vantage_payload()),
            )

    asyncio.run(scenario())


def test_unexpected_http_content_type_redacts_credential(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Headers:
        def get_content_type(self) -> str:
            return "text/html"

    class Response:
        headers = Headers()

        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self) -> bytes:
            return b"not-json"

    monkeypatch.setattr(
        "quantos.data.adapters.alpha_vantage.urlopen",
        lambda *args, **kwargs: Response(),
    )
    with pytest.raises(ExternalDataProviderError) as captured:
        UrllibJsonTransport._get_json(
            "https://example.invalid/query?apikey=do-not-leak", 1.0
        )
    assert "do-not-leak" not in str(captured.value)
    assert "https://" not in str(captured.value)


def test_fixture_calendar_excludes_weekend_and_mlk_holiday() -> None:
    excluded = {
        datetime(2024, 1, 6).date(),
        datetime(2024, 1, 7).date(),
        datetime(2024, 1, 15).date(),
    }
    assert excluded.isdisjoint(SESSION_DATES)
