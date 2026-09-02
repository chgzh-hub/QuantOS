"""Reusable authoritative Instrument lookup contract."""

import asyncio

from quantos.data import DataProvider


def assert_instrument_provider_contract(provider: DataProvider) -> None:
    found = asyncio.run(provider.get_instrument(" AAA ", " xtest "))
    missing_symbol = asyncio.run(provider.get_instrument("MISSING", "XTEST"))
    wrong_exchange = asyncio.run(provider.get_instrument("AAA", "OTHER"))

    assert found is not None
    assert found.symbol == "AAA"
    assert found.exchange == "XTEST"
    assert missing_symbol is None
    assert wrong_exchange is None
