"""Contracts for the read-only Tiingo EOD Adapter."""

import asyncio
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

import pytest

from quantos.core.enums import CorporateActionType
from quantos.data.adapters import (
    ProviderInstrumentMappingRegistry,
    TiingoDataProviderError,
    TiingoEodAdapter,
    TiingoUrllibJsonTransport,
)
from quantos.data.real_market.verification_scope import live_spy_mapping
from quantos.data.reference import LocalTradingCalendarStore, ReferenceNormalizer
from tests.fixtures.tiingo import (
    StaticTiingoTransport,
    adapter_fixture,
    request,
    tiingo_metadata,
    tiingo_prices,
)


def test_valid_raw_record_ignores_adjusted_prices_and_maps_actions(
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        adapter, _ = await adapter_fixture(tmp_path)
        dataset = await adapter.fetch_dataset(request())

        assert dataset.provider_received_count == 3
        assert len(dataset.bars) == 3
        assert dataset.bars[0].raw_open == "470.10"
        assert dataset.bars[0].raw_open != dataset.records[0].adjusted_open
        assert dataset.bars[0].raw_volume == "80000000"
        assert dataset.bars[0].raw_timestamp == "2024-01-02T21:00:00+00:00"
        assert len(dataset.actions) == 2
        assert dataset.actions[0].raw_action_type is CorporateActionType.CASH_DIVIDEND
        assert dataset.actions[0].raw_cash_amount == "0.25"
        assert dataset.actions[1].raw_action_type is CorporateActionType.SPLIT
        assert dataset.actions[1].raw_ratio_numerator == "2"
        assert dataset.actions[1].raw_ratio_denominator == "1"
        domain_actions = ReferenceNormalizer().normalize_corporate_actions(
            dataset.actions
        )
        assert domain_actions[0].cash_amount == Decimal("0.25")
        assert domain_actions[1].ratio_numerator == Decimal("2")

    asyncio.run(scenario())


def test_float_and_string_numbers_are_stabilized_before_decimal(
    tmp_path: Path,
) -> None:
    prices = tiingo_prices()
    prices[0]["open"] = 470.125
    prices[0]["divCash"] = 0.0

    async def scenario() -> None:
        adapter, _ = await adapter_fixture(tmp_path, prices=prices)
        dataset = await adapter.fetch_dataset(request())
        assert dataset.bars[0].raw_open == "470.125"
        assert Decimal(str(dataset.bars[0].raw_open)) == Decimal("470.125")

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "field",
    ["date", "open", "high", "low", "close", "volume", "divCash", "splitFactor"],
)
def test_missing_core_or_action_field_fails_closed(tmp_path: Path, field: str) -> None:
    prices = tiingo_prices()
    del prices[0][field]

    async def scenario() -> None:
        adapter, _ = await adapter_fixture(tmp_path, prices=prices)
        with pytest.raises(TiingoDataProviderError, match="malformed"):
            await adapter.fetch_dataset(request())

    asyncio.run(scenario())


def test_duplicate_date_fails_and_reverse_order_is_normalized(tmp_path: Path) -> None:
    async def scenario() -> None:
        duplicate = tiingo_prices()
        duplicate.append(deepcopy(duplicate[0]))
        adapter, _ = await adapter_fixture(tmp_path, prices=duplicate)
        with pytest.raises(TiingoDataProviderError, match="duplicate"):
            await adapter.fetch_dataset(request())

        reversed_adapter, _ = await adapter_fixture(
            tmp_path / "reversed", prices=tiingo_prices(reverse=True)
        )
        dataset = await reversed_adapter.fetch_dataset(request())
        assert tuple(item.trading_date for item in dataset.records) == tuple(
            sorted(item.trading_date for item in dataset.records)
        )

    asyncio.run(scenario())


def test_out_of_range_rows_are_filtered_before_calendar_mapping(tmp_path: Path) -> None:
    prices = tiingo_prices()
    prices.insert(
        0,
        {
            **prices[0],
            "date": "2021-12-31T00:00:00.000Z",
        },
    )

    async def scenario() -> None:
        adapter, _ = await adapter_fixture(tmp_path, prices=prices)
        dataset = await adapter.fetch_dataset(request())
        assert dataset.provider_received_count == 4
        assert len(dataset.records) == 3

    asyncio.run(scenario())


def test_metadata_is_consistency_only_and_symbol_mismatch_fails(tmp_path: Path) -> None:
    async def scenario() -> None:
        adapter, _ = await adapter_fixture(tmp_path)
        metadata = await adapter.fetch_metadata("SPY", "ARCX")
        assert metadata.ticker == "SPY"
        assert metadata.exchange_code == "NYSE ARCA"

        changed = tiingo_metadata()
        changed["ticker"] = "OTHER"
        mismatched, _ = await adapter_fixture(tmp_path / "other", metadata=changed)
        with pytest.raises(TiingoDataProviderError, match="symbol"):
            await mismatched.fetch_metadata("SPY", "ARCX")

    asyncio.run(scenario())


def test_transport_failure_redacts_token_and_url(tmp_path: Path) -> None:
    class FailingTransport:
        async def get_json(
            self, url: str, *, token: str, timeout_seconds: float
        ) -> object:
            del timeout_seconds
            raise RuntimeError(f"{url} {token}")

    async def scenario() -> None:
        calendar = LocalTradingCalendarStore(tmp_path)
        adapter = TiingoEodAdapter(
            token="never-show-this-token",
            mappings=ProviderInstrumentMappingRegistry((live_spy_mapping(),)),
            calendar_store=calendar,
            transport=FailingTransport(),
        )
        with pytest.raises(TiingoDataProviderError) as captured:
            await adapter.fetch_metadata("SPY", "ARCX")
        message = str(captured.value)
        assert "never-show-this-token" not in message
        assert "https://" not in message

    asyncio.run(scenario())


def test_header_authentication_keeps_token_out_of_url(tmp_path: Path) -> None:
    async def scenario() -> None:
        adapter, transport = await adapter_fixture(tmp_path)
        await adapter.fetch_dataset(request())
        assert all("fixture-tiingo-token" not in url for url, _ in transport.calls)
        assert all(token == "fixture-tiingo-token" for _, token in transport.calls)

    asyncio.run(scenario())


def test_environment_constructor_fails_closed_without_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("QUANTOS_TIINGO_API_TOKEN", raising=False)
    with pytest.raises(TiingoDataProviderError, match="environment"):
        TiingoEodAdapter.from_environment(
            mappings=ProviderInstrumentMappingRegistry((live_spy_mapping(),)),
            calendar_store=LocalTradingCalendarStore(tmp_path),
            transport=StaticTiingoTransport(),
        )


def test_unexpected_content_type_never_exposes_token_or_url(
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
        "quantos.data.adapters.tiingo.urlopen",
        lambda *args, **kwargs: Response(),
    )
    with pytest.raises(TiingoDataProviderError) as captured:
        TiingoUrllibJsonTransport._get_json(
            "https://example.invalid/prices",
            "never-show-this-token",
            1.0,
        )
    message = str(captured.value)
    assert "never-show-this-token" not in message
    assert "https://" not in message


def test_action_content_hash_is_deterministic(tmp_path: Path) -> None:
    async def scenario() -> None:
        first, _ = await adapter_fixture(tmp_path / "first")
        second, _ = await adapter_fixture(tmp_path / "second")
        one = await first.fetch_dataset(request())
        two = await second.fetch_dataset(request())
        assert one.bar_content_hash == two.bar_content_hash
        assert one.action_content_hash == two.action_content_hash

    asyncio.run(scenario())
