"""Deterministic offline Raw Bar adapter for tests and local development."""

from datetime import datetime

from quantos.core.enums import DataSourceType, Timeframe
from quantos.core.time import is_timezone_aware
from quantos.data.adapters.base import DataSourceAdapter
from quantos.data.contracts import DataSourceInfo
from quantos.data.ingestion.models import IngestionRequest, RawBarRecord


class MemoryBarAdapter(DataSourceAdapter):
    """Filter an immutable in-memory Raw Bar collection without side effects."""

    _SOURCE_INFO = DataSourceInfo(
        provider_name="memory-bar-adapter",
        source_type=DataSourceType.MEMORY,
        version="1.0.0",
        description="Deterministic offline Raw Bar adapter.",
    )

    def __init__(self, records: tuple[RawBarRecord, ...]) -> None:
        self._records = records

    @property
    def adapter_name(self) -> str:
        return self._SOURCE_INFO.provider_name

    @property
    def source_info(self) -> DataSourceInfo:
        return self._SOURCE_INFO

    async def fetch_bars(self, request: IngestionRequest) -> tuple[RawBarRecord, ...]:
        requested_symbols = set(request.requested_symbols)
        selected: list[RawBarRecord] = []
        for record in self._records:
            timestamp = self._parse_timestamp(record.raw_timestamp)
            if timestamp is not None and not (request.start <= timestamp < request.end):
                continue
            exchange = record.raw_exchange.strip().upper()
            if exchange and exchange != request.exchange:
                continue
            timeframe = self._parse_timeframe(record.raw_timeframe)
            if timeframe is not None and timeframe is not request.timeframe:
                continue
            symbol = record.raw_symbol.strip()
            if requested_symbols and symbol and symbol not in requested_symbols:
                continue
            selected.append(record)
        return tuple(selected)

    @staticmethod
    def _parse_timestamp(value: datetime | str) -> datetime | None:
        if isinstance(value, datetime):
            parsed = value
        else:
            try:
                parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            except ValueError:
                return None
        return parsed if is_timezone_aware(parsed) else None

    @staticmethod
    def _parse_timeframe(value: Timeframe | str) -> Timeframe | None:
        if isinstance(value, Timeframe):
            return value
        try:
            return Timeframe(value.strip())
        except ValueError:
            return None
