from __future__ import annotations

import asyncio
import json
import os
from datetime import datetime, timezone
from decimal import Decimal
from email.message import Message
from types import TracebackType
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse
from urllib.request import Request

import pytest
from pydantic import SecretStr

from quantos.cli import main
from quantos.providers.alpaca.adapter import AlpacaCredentials, AlpacaFeedClass
from quantos.providers.alpaca.read_only_validator import (
    AlpacaBulkBarResult,
    AlpacaBulkQuoteResult,
    AlpacaMarketDataHttpClient,
    AlpacaReadOnlyValidator,
    AlpacaSmokeContainerError,
    QuoteSideAvailability,
)
from quantos.providers.smoke import ProviderSmokeOutcome, SmokeCheckState

NOW = datetime(2026, 10, 9, 14, 0, tzinfo=timezone.utc)
TEST_KEY = "TEST_ONLY_ALPACA_KEY"
TEST_SECRET = "TEST_ONLY_ALPACA_SECRET"


class StubResponse:
    def __init__(self, payload: dict[str, object]) -> None:
        self._body = json.dumps(payload).encode()

    def __enter__(self) -> StubResponse:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        return None

    def read(self) -> bytes:
        return self._body


def _credentials() -> AlpacaCredentials:
    return AlpacaCredentials(
        api_key=SecretStr(TEST_KEY), api_secret=SecretStr(TEST_SECRET)
    )


def _quotes(at: datetime = NOW) -> dict[str, object]:
    return {
        "quotes": {
            "SPY": {
                "t": at.isoformat(),
                "bp": 680.12,
                "ap": 680.13,
                "bs": 100,
                "as": 100,
                "bx": "V",
                "ax": "V",
            },
            "QQQ": {
                "t": at.isoformat(),
                "bp": 610.21,
                "ap": 610.22,
                "bs": 100,
                "as": 100,
                "bx": "V",
                "ax": "V",
            },
        },
        "credential_echo": TEST_SECRET,
    }


def _bars(at: datetime = NOW) -> dict[str, object]:
    return {
        "bars": {
            "SPY": {
                "t": at.isoformat(),
                "o": 679.1,
                "h": 681.2,
                "l": 678.9,
                "c": 680.2,
                "v": 12345,
            },
            "QQQ": {
                "t": at.isoformat(),
                "o": 609.1,
                "h": 611.2,
                "l": 608.9,
                "c": 610.2,
                "v": 23456,
            },
        }
    }


@pytest.mark.parametrize(
    ("feed", "query_value"),
    (
        (AlpacaFeedClass.IEX_LIMITED, "iex"),
        (AlpacaFeedClass.SIP_CONSOLIDATED, "sip"),
    ),
)
def test_market_data_request_headers_endpoint_and_feed_mapping(
    feed: AlpacaFeedClass,
    query_value: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests: list[Request] = []

    def fake_urlopen(request: Request, *, timeout: int) -> StubResponse:
        assert timeout == 10
        requests.append(request)
        return StubResponse(_quotes())

    monkeypatch.setattr(
        "quantos.providers.alpaca.read_only_validator.urlopen", fake_urlopen
    )
    client = AlpacaMarketDataHttpClient(
        endpoint="https://data.alpaca.markets/",
        feed=feed,
        credentials=_credentials(),
    )

    batch = asyncio.run(client.latest_quotes(("SPY", "QQQ")))

    assert isinstance(batch, AlpacaBulkQuoteResult)
    assert tuple(item.symbol for item in batch.quotes) == ("SPY", "QQQ")
    assert batch.quotes[0].bid == Decimal("680.12")
    assert len(requests) == 1
    parsed = urlparse(requests[0].full_url)
    assert parsed.scheme == "https"
    assert parsed.netloc == "data.alpaca.markets"
    assert parsed.path == "/v2/stocks/quotes/latest"
    assert "//v2" not in parsed.path
    assert parse_qs(parsed.query) == {
        "symbols": ["SPY,QQQ"],
        "feed": [query_value],
    }
    headers = {name.lower(): value for name, value in requests[0].header_items()}
    assert headers["apca-api-key-id"] == TEST_KEY
    assert headers["apca-api-secret-key"] == TEST_SECRET
    assert TEST_KEY not in requests[0].full_url
    assert TEST_SECRET not in requests[0].full_url


def test_spy_qqq_quote_bar_mapping_and_raw_response_safety(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests: list[Request] = []

    def fake_urlopen(request: Request, *, timeout: int) -> StubResponse:
        del timeout
        requests.append(request)
        payload = _quotes() if "quotes" in request.full_url else _bars()
        return StubResponse(payload)

    monkeypatch.setattr(
        "quantos.providers.alpaca.read_only_validator.urlopen", fake_urlopen
    )
    client = AlpacaMarketDataHttpClient(
        endpoint="https://data.alpaca.markets",
        feed=AlpacaFeedClass.IEX_LIMITED,
        credentials=_credentials(),
    )

    report = asyncio.run(
        AlpacaReadOnlyValidator(
            client=client,
            feed=AlpacaFeedClass.IEX_LIMITED,
            clock=lambda: NOW,
        ).validate_report()
    )

    assert report.result.outcome is ProviderSmokeOutcome.PASSED
    assert report.result.authentication is SmokeCheckState.PASS
    assert report.result.freshness is SmokeCheckState.PASS
    assert report.result.mapping is SmokeCheckState.PASS
    assert report.quote_instruments == ("SPY", "QQQ")
    assert report.bar_instruments == ("SPY", "QQQ")
    assert tuple(urlparse(item.full_url).path for item in requests) == (
        "/v2/stocks/quotes/latest",
        "/v2/stocks/bars/latest",
    )
    serialized = report.model_dump_json()
    assert TEST_KEY not in serialized
    assert TEST_SECRET not in serialized
    assert report.result.trading_calls == 0


def test_provider_doctor_smoke_reports_each_market_data_step(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    current = datetime.now(timezone.utc)

    def fake_urlopen(request: Request, *, timeout: int) -> StubResponse:
        del timeout
        if "quotes" in request.full_url:
            payload = _quotes(current)
            quotes = payload["quotes"]
            assert isinstance(quotes, dict)
            quotes["SPY"] = {
                "t": current.isoformat(),
                "bp": 774.21,
                "bs": 1480,
                "bx": "V",
                "ap": 0,
                "as": 0,
                "ax": " ",
            }
        else:
            payload = _bars(current)
        return StubResponse(payload)

    monkeypatch.setattr(
        "quantos.providers.alpaca.read_only_validator.urlopen", fake_urlopen
    )
    environment = {
        "QUANTOS_ALPACA_API_KEY": TEST_KEY,
        "QUANTOS_ALPACA_API_SECRET": TEST_SECRET,
        "QUANTOS_ALPACA_FEED": "IEX_LIMITED",
        "QUANTOS_ALPACA_MARKET_DATA_ENDPOINT": "https://data.alpaca.markets",
    }

    with patch.dict(os.environ, environment, clear=True):
        assert main(["provider", "doctor", "--provider", "alpaca", "--smoke"]) == 0

    output = capsys.readouterr().out
    assert "Alpaca auth: PASS" in output
    assert "Feed: IEX_LIMITED" in output
    assert "SPY quote parse: PASS" in output
    assert "SPY quote usability: BID_ONLY" in output
    assert "QQQ quote parse: PASS" in output
    assert "QQQ quote usability: BOTH_SIDES" in output
    assert "SPY bar: PASS" in output
    assert "QQQ bar: PASS" in output
    assert "Freshness: PASS" in output
    assert "Mapping: PASS" in output
    assert "Trading API calls: 0" in output
    assert TEST_KEY not in output
    assert TEST_SECRET not in output


@pytest.mark.parametrize(
    "endpoint",
    (
        "https://api.alpaca.markets",
        "https://paper-api.alpaca.markets",
    ),
)
def test_trading_api_hosts_are_rejected_before_network(
    endpoint: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    called = False

    def forbidden_urlopen(request: Request, *, timeout: int) -> StubResponse:
        nonlocal called
        del request, timeout
        called = True
        raise AssertionError("Trading API must never be called")

    monkeypatch.setattr(
        "quantos.providers.alpaca.read_only_validator.urlopen", forbidden_urlopen
    )
    with pytest.raises(ValueError, match="ALPACA_TRADING_ENDPOINT_REJECTED"):
        AlpacaMarketDataHttpClient(
            endpoint=endpoint,
            feed=AlpacaFeedClass.IEX_LIMITED,
            credentials=_credentials(),
        )
    assert not called


@pytest.mark.parametrize(
    "endpoint",
    (
        "https://data.alpaca.markets/v2",
        "[Alpaca](https://data.alpaca.markets)",
        "https://example.invalid",
    ),
)
def test_non_origin_market_data_endpoints_are_rejected(endpoint: str) -> None:
    with pytest.raises(ValueError, match="ALPACA_MARKET_DATA_ENDPOINT_INVALID"):
        AlpacaMarketDataHttpClient(
            endpoint=endpoint,
            feed=AlpacaFeedClass.IEX_LIMITED,
            credentials=_credentials(),
        )


def test_auth_failure_is_sanitized(monkeypatch: pytest.MonkeyPatch) -> None:
    def unauthorized(request: Request, *, timeout: int) -> StubResponse:
        del timeout
        raise HTTPError(request.full_url, 401, "unauthorized", Message(), None)

    monkeypatch.setattr(
        "quantos.providers.alpaca.read_only_validator.urlopen", unauthorized
    )
    client = AlpacaMarketDataHttpClient(
        endpoint="https://data.alpaca.markets",
        feed=AlpacaFeedClass.IEX_LIMITED,
        credentials=_credentials(),
    )

    report = asyncio.run(
        AlpacaReadOnlyValidator(
            client=client,
            feed=AlpacaFeedClass.IEX_LIMITED,
            clock=lambda: NOW,
        ).validate_report()
    )

    assert report.result.authentication is SmokeCheckState.FAIL
    assert report.quote_check is SmokeCheckState.FAIL
    assert report.bar_check is SmokeCheckState.NOT_RUN
    assert report.result.reason_codes == (
        "ALPACA_MARKET_DATA_AUTHENTICATION_FAILED",
    )
    serialized = report.model_dump_json()
    assert TEST_KEY not in serialized
    assert TEST_SECRET not in serialized


def test_bar_failure_preserves_successful_quote_authentication(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    def quote_then_bar_failure(request: Request, *, timeout: int) -> StubResponse:
        nonlocal calls
        del timeout
        calls += 1
        if calls == 1:
            return StubResponse(_quotes())
        raise HTTPError(request.full_url, 500, "server error", Message(), None)

    monkeypatch.setattr(
        "quantos.providers.alpaca.read_only_validator.urlopen",
        quote_then_bar_failure,
    )
    client = AlpacaMarketDataHttpClient(
        endpoint="https://data.alpaca.markets",
        feed=AlpacaFeedClass.IEX_LIMITED,
        credentials=_credentials(),
    )

    report = asyncio.run(
        AlpacaReadOnlyValidator(
            client=client,
            feed=AlpacaFeedClass.IEX_LIMITED,
            clock=lambda: NOW,
        ).validate_report()
    )

    assert report.result.authentication is SmokeCheckState.PASS
    assert report.quote_check is SmokeCheckState.PASS
    assert report.bar_check is SmokeCheckState.FAIL
    assert report.result.reason_codes == ("ALPACA_BAR_REQUEST_FAILED",)
    assert report.result.trading_calls == 0


@pytest.mark.parametrize(
    ("payload", "reason_code"),
    (
        ({}, "ALPACA_QUOTES_CONTAINER_MISSING"),
        ({"quotes": []}, "ALPACA_QUOTES_CONTAINER_INVALID"),
        ([], "ALPACA_QUOTES_CONTAINER_INVALID"),
    ),
)
def test_bulk_quote_container_failures_are_distinct(
    payload: object, reason_code: str
) -> None:
    with pytest.raises(AlpacaSmokeContainerError, match=reason_code):
        AlpacaMarketDataHttpClient.parse_bulk_quotes(payload, ("SPY", "QQQ"))


def test_bulk_quotes_parse_each_requested_symbol_with_decimal_precision() -> None:
    batch = AlpacaMarketDataHttpClient.parse_bulk_quotes(
        {
            "quotes": {
                "SPY": {
                    "t": NOW.isoformat(),
                    "bp": "680.1200",
                    "ap": "680.1300",
                    "bs": "1",
                    "as": "2",
                    "bx": "V",
                    "ax": "V",
                },
                "QQQ": {
                    "t": NOW.isoformat(),
                    "bp": "610.2100",
                    "ap": "610.2200",
                    "bs": "3",
                    "as": "4",
                    "bx": "V",
                    "ax": "V",
                },
            }
        },
        ("SPY", "QQQ"),
    )

    assert batch.issues == ()
    assert tuple(item.symbol for item in batch.quotes) == ("SPY", "QQQ")
    assert batch.quotes[0].bid == Decimal("680.1200")
    assert batch.quotes[1].ask == Decimal("610.2200")


def test_bulk_quote_missing_symbol_preserves_other_symbol() -> None:
    payload = _quotes()
    quotes = payload["quotes"]
    assert isinstance(quotes, dict)
    del quotes["SPY"]

    batch = AlpacaMarketDataHttpClient.parse_bulk_quotes(
        json.loads(json.dumps(payload), parse_float=Decimal), ("SPY", "QQQ")
    )

    assert tuple(item.symbol for item in batch.quotes) == ("QQQ",)
    assert tuple(item.reason_code for item in batch.issues) == (
        "ALPACA_QUOTE_SYMBOL_MISSING",
    )


def test_bulk_quote_malformed_and_unexpected_symbols_do_not_hide_qqq() -> None:
    payload = _quotes()
    quotes = payload["quotes"]
    assert isinstance(quotes, dict)
    quotes["SPY"] = {"t": NOW.isoformat(), "bp": "bad"}
    quotes["DIA"] = quotes["QQQ"]

    batch = AlpacaMarketDataHttpClient.parse_bulk_quotes(
        json.loads(json.dumps(payload), parse_float=Decimal), ("SPY", "QQQ")
    )

    assert tuple(item.symbol for item in batch.quotes) == ("QQQ",)
    assert {item.reason_code for item in batch.issues} == {
        "ALPACA_QUOTE_UNEXPECTED_SYMBOL",
        "ALPACA_QUOTE_SYMBOL_PAYLOAD_INVALID",
    }
    assert all(item.symbol != "DIA" for item in batch.issues)


def test_real_shape_bulk_quotes_classify_one_sided_rows() -> None:
    batch = AlpacaMarketDataHttpClient.parse_bulk_quotes(
        {
            "quotes": {
                "SPY": {
                    "t": NOW.isoformat(),
                    "bp": "679.60",
                    "ap": "0",
                    "bs": "1",
                    "as": "0",
                    "bx": "V",
                    "ax": " ",
                },
                "QQQ": {
                    "t": NOW.isoformat(),
                    "bp": "610.21",
                    "ap": "610.22",
                    "bs": "1",
                    "as": "1",
                    "bx": "V",
                    "ax": "V",
                },
            }
        },
        ("SPY", "QQQ"),
    )

    assert batch.issues == ()
    assert batch.quotes[0].side_availability is QuoteSideAvailability.BID_ONLY
    assert batch.quotes[1].side_availability is QuoteSideAvailability.BOTH_SIDES


def test_one_sided_spy_keeps_auth_pass_and_qqq_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def real_shape_quotes_then_bars(
        request: Request, *, timeout: int
    ) -> StubResponse:
        del timeout
        if "bars" in request.full_url:
            return StubResponse(_bars())
        payload = _quotes()
        quotes = payload["quotes"]
        assert isinstance(quotes, dict)
        quotes["SPY"] = {
            "t": NOW.isoformat(),
            "bp": 774.21,
            "bs": 1480,
            "bx": "V",
            "ap": 0,
            "as": 0,
            "ax": " ",
        }
        return StubResponse(payload)

    monkeypatch.setattr(
        "quantos.providers.alpaca.read_only_validator.urlopen",
        real_shape_quotes_then_bars,
    )
    report = asyncio.run(
        AlpacaReadOnlyValidator(
            client=AlpacaMarketDataHttpClient(
                endpoint="https://data.alpaca.markets",
                feed=AlpacaFeedClass.IEX_LIMITED,
                credentials=_credentials(),
            ),
            feed=AlpacaFeedClass.IEX_LIMITED,
            clock=lambda: NOW,
        ).validate_report()
    )

    spy, qqq = report.instrument_evidence
    assert report.result.authentication is SmokeCheckState.PASS
    assert report.result.outcome is ProviderSmokeOutcome.PASSED
    assert spy.quote_parse is SmokeCheckState.PASS
    assert spy.quote_availability is QuoteSideAvailability.BID_ONLY
    assert spy.bar_parse is SmokeCheckState.PASS
    assert qqq.quote_parse is SmokeCheckState.PASS
    assert qqq.quote_availability is QuoteSideAvailability.BOTH_SIDES
    assert qqq.bar_parse is SmokeCheckState.PASS
    assert report.result.trading_calls == 0


@pytest.mark.parametrize(
    ("bp", "ap", "bs", "ask_size", "bx", "ax", "expected"),
    (
        ("0", "10", "0", "1", " ", "V", QuoteSideAvailability.ASK_ONLY),
        (
            "0",
            "0",
            "0",
            "0",
            " ",
            " ",
            QuoteSideAvailability.NO_VALID_SIDES,
        ),
    ),
)
def test_quote_side_availability_variants(
    bp: str,
    ap: str,
    bs: str,
    ask_size: str,
    bx: str,
    ax: str,
    expected: QuoteSideAvailability,
) -> None:
    batch = AlpacaMarketDataHttpClient.parse_bulk_quotes(
        {
            "quotes": {
                "SPY": {
                    "t": NOW.isoformat(),
                    "bp": bp,
                    "ap": ap,
                    "bs": bs,
                    "as": ask_size,
                    "bx": bx,
                    "ax": ax,
                }
            }
        },
        ("SPY",),
    )
    assert batch.quotes[0].side_availability is expected


@pytest.mark.parametrize(
    ("payload", "reason_code"),
    (
        ({}, "ALPACA_BARS_CONTAINER_MISSING"),
        ({"bars": []}, "ALPACA_BARS_CONTAINER_INVALID"),
    ),
)
def test_bulk_bar_container_failures_are_distinct(
    payload: object, reason_code: str
) -> None:
    with pytest.raises(AlpacaSmokeContainerError, match=reason_code):
        AlpacaMarketDataHttpClient.parse_bulk_bars(payload, ("SPY", "QQQ"))


def test_bulk_bars_parse_both_symbols_with_decimal_timestamp_and_volume() -> None:
    batch = AlpacaMarketDataHttpClient.parse_bulk_bars(
        json.loads(json.dumps(_bars()), parse_float=Decimal), ("SPY", "QQQ")
    )

    assert isinstance(batch, AlpacaBulkBarResult)
    assert batch.issues == ()
    assert tuple(item.symbol for item in batch.bars) == ("SPY", "QQQ")
    assert batch.bars[0].open == Decimal("679.1")
    assert batch.bars[0].timestamp == NOW
    assert batch.bars[1].volume == Decimal("23456")


@pytest.mark.parametrize("mode", ("missing", "malformed"))
def test_bulk_bar_partial_failure_preserves_qqq(mode: str) -> None:
    payload = _bars()
    bars = payload["bars"]
    assert isinstance(bars, dict)
    if mode == "missing":
        del bars["SPY"]
        expected = "ALPACA_BAR_SYMBOL_MISSING"
    else:
        bars["SPY"] = {"t": NOW.isoformat(), "o": "bad"}
        expected = "ALPACA_BAR_SYMBOL_PAYLOAD_INVALID"

    batch = AlpacaMarketDataHttpClient.parse_bulk_bars(
        json.loads(json.dumps(payload), parse_float=Decimal), ("SPY", "QQQ")
    )

    assert tuple(item.symbol for item in batch.bars) == ("QQQ",)
    assert tuple(item.reason_code for item in batch.issues) == (expected,)


def test_partial_quote_failure_keeps_auth_and_runs_bars(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    def partial_quote_then_bars(request: Request, *, timeout: int) -> StubResponse:
        nonlocal calls
        del timeout
        calls += 1
        if "quotes" in request.full_url:
            payload = _quotes()
            quotes = payload["quotes"]
            assert isinstance(quotes, dict)
            quotes["SPY"] = {"t": NOW.isoformat(), "bp": "bad"}
            return StubResponse(payload)
        return StubResponse(_bars())

    monkeypatch.setattr(
        "quantos.providers.alpaca.read_only_validator.urlopen",
        partial_quote_then_bars,
    )
    report = asyncio.run(
        AlpacaReadOnlyValidator(
            client=AlpacaMarketDataHttpClient(
                endpoint="https://data.alpaca.markets",
                feed=AlpacaFeedClass.IEX_LIMITED,
                credentials=_credentials(),
            ),
            feed=AlpacaFeedClass.IEX_LIMITED,
            clock=lambda: NOW,
        ).validate_report()
    )

    spy, qqq = report.instrument_evidence
    assert calls == 2
    assert report.result.authentication is SmokeCheckState.PASS
    assert report.quote_check is SmokeCheckState.FAIL
    assert report.bar_check is SmokeCheckState.PASS
    assert spy.quote_parse is SmokeCheckState.FAIL
    assert spy.bar_parse is SmokeCheckState.PASS
    assert qqq.quote_parse is SmokeCheckState.PASS
    assert qqq.bar_parse is SmokeCheckState.PASS
    assert "ALPACA_QUOTE_SYMBOL_PAYLOAD_INVALID" in report.result.reason_codes
    assert report.result.trading_calls == 0
