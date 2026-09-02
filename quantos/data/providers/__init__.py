"""Built-in provider implementations that do not access external services."""

from quantos.data.providers.memory import MemoryDataProvider
from quantos.data.providers.parquet import ParquetDataProvider

__all__ = ["MemoryDataProvider", "ParquetDataProvider"]
