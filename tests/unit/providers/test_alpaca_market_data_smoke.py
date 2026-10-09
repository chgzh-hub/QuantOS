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
    AlpacaMarketDataHttpClient,
    AlpacaReadOnlyValidator,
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
            "SPY": {"t": at.isoformat(), "bp": 680.12, "ap": 680.13},
            "QQQ": {"t": at.isoformat(), "bp": 610.21, "ap": 610.22},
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

    quotes = asyncio.run(client.latest_quotes(("SPY", "QQQ")))

    assert tuple(item.symbol for item in quotes) == ("SPY", "QQQ")
    assert quotes[0].bid == Decimal("680.12")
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
        payload = (
            _quotes(current) if "quotes" in request.full_url else _bars(current)
        )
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
    assert "SPY quote: PASS" in output
    assert "QQQ quote: PASS" in output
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
