"""Offline Reference adapter boundary with no vendor assumptions."""

from abc import ABC, abstractmethod

from quantos.core.types import NonEmptyStr
from quantos.data.reference.raw import (
    RawAdjustmentFactorRecord,
    RawCorporateActionRecord,
    RawInstrumentRecord,
    RawTradingSessionRecord,
)


class ReferenceDataAdapter(ABC):
    @property
    @abstractmethod
    def source_name(self) -> str: ...

    @abstractmethod
    async def fetch_instruments(self) -> tuple[RawInstrumentRecord, ...]: ...

    @abstractmethod
    async def fetch_trading_sessions(
        self,
    ) -> tuple[RawTradingSessionRecord, ...]: ...

    @abstractmethod
    async def fetch_corporate_actions(
        self,
    ) -> tuple[RawCorporateActionRecord, ...]: ...

    @abstractmethod
    async def fetch_adjustment_factors(
        self,
    ) -> tuple[RawAdjustmentFactorRecord, ...]: ...


class MemoryReferenceDataAdapter(ReferenceDataAdapter):
    """Return only immutable synthetic inputs supplied by tests or callers."""

    def __init__(
        self,
        *,
        source_name: NonEmptyStr = "memory-reference-adapter",
        instruments: tuple[RawInstrumentRecord, ...] = (),
        trading_sessions: tuple[RawTradingSessionRecord, ...] = (),
        corporate_actions: tuple[RawCorporateActionRecord, ...] = (),
        adjustment_factors: tuple[RawAdjustmentFactorRecord, ...] = (),
    ) -> None:
        self._source_name = source_name.strip()
        if not self._source_name:
            raise ValueError("source_name must not be empty")
        self._instruments = instruments
        self._trading_sessions = trading_sessions
        self._corporate_actions = corporate_actions
        self._adjustment_factors = adjustment_factors

    @property
    def source_name(self) -> str:
        return self._source_name

    async def fetch_instruments(self) -> tuple[RawInstrumentRecord, ...]:
        return self._instruments

    async def fetch_trading_sessions(
        self,
    ) -> tuple[RawTradingSessionRecord, ...]:
        return self._trading_sessions

    async def fetch_corporate_actions(
        self,
    ) -> tuple[RawCorporateActionRecord, ...]:
        return self._corporate_actions

    async def fetch_adjustment_factors(
        self,
    ) -> tuple[RawAdjustmentFactorRecord, ...]:
        return self._adjustment_factors
