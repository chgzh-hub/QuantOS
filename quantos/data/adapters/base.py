"""Adapter contract that stops raw source data at the ingestion boundary."""

from abc import ABC, abstractmethod

from quantos.data.contracts import DataSourceInfo
from quantos.data.ingestion.models import IngestionRequest, RawBarRecord


class DataSourceAdapter(ABC):
    """Fetch raw Bars only; adapters never persist or expose domain Bars."""

    @property
    @abstractmethod
    def adapter_name(self) -> str:
        """Return a non-secret identifier suitable for batch-level logs."""

    @property
    @abstractmethod
    def source_info(self) -> DataSourceInfo:
        """Describe this source without credentials or request payloads."""

    @abstractmethod
    async def fetch_bars(self, request: IngestionRequest) -> tuple[RawBarRecord, ...]:
        """Return raw records matching a left-closed, right-open request."""
