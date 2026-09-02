"""Precise conversion between QuantOS Bar objects and Arrow tables."""

from collections.abc import Sequence
from datetime import timezone

import pyarrow as pa  # type: ignore[import-untyped]

from quantos.core.enums import Timeframe
from quantos.core.models import Bar
from quantos.data.exceptions import (
    CorruptDataFileError,
    UnsupportedSchemaVersionError,
)

BAR_SCHEMA_VERSION = 1
_DECIMAL_TYPE = pa.decimal128(38, 18)
_BASE_METADATA = {
    b"quantos_schema": b"bars",
    b"schema_version": str(BAR_SCHEMA_VERSION).encode(),
}
BAR_ARROW_SCHEMA = pa.schema(
    [
        pa.field("symbol", pa.string(), nullable=False),
        pa.field("exchange", pa.string(), nullable=False),
        pa.field("timestamp", pa.timestamp("us", tz="UTC"), nullable=False),
        pa.field("timeframe", pa.string(), nullable=False),
        pa.field("open", _DECIMAL_TYPE, nullable=False),
        pa.field("high", _DECIMAL_TYPE, nullable=False),
        pa.field("low", _DECIMAL_TYPE, nullable=False),
        pa.field("close", _DECIMAL_TYPE, nullable=False),
        pa.field("volume", _DECIMAL_TYPE, nullable=False),
    ],
    metadata=_BASE_METADATA,
)


class BarParquetCodec:
    """Encode and decode only the stable, versioned Bar schema."""

    @property
    def schema(self) -> pa.Schema:
        return BAR_ARROW_SCHEMA

    def bars_to_table(self, bars: Sequence[Bar]) -> pa.Table:
        """Convert validated domain Bars without passing through float."""
        values = {
            "symbol": [bar.symbol for bar in bars],
            "exchange": [bar.exchange for bar in bars],
            "timestamp": [bar.timestamp.astimezone(timezone.utc) for bar in bars],
            "timeframe": [bar.timeframe.value for bar in bars],
            "open": [bar.open for bar in bars],
            "high": [bar.high for bar in bars],
            "low": [bar.low for bar in bars],
            "close": [bar.close for bar in bars],
            "volume": [bar.volume for bar in bars],
        }
        try:
            return pa.Table.from_pydict(values, schema=BAR_ARROW_SCHEMA)
        except (pa.ArrowException, ValueError) as error:
            raise CorruptDataFileError(
                "Bar values do not fit the QuantOS Parquet schema."
            ) from error

    def table_to_bars(self, table: pa.Table) -> tuple[Bar, ...]:
        """Validate schema and rebuild immutable domain objects."""
        self.validate_schema(table.schema)
        columns = table.to_pydict()
        try:
            return tuple(
                Bar(
                    symbol=columns["symbol"][index],
                    exchange=columns["exchange"][index],
                    timestamp=columns["timestamp"][index],
                    timeframe=Timeframe(columns["timeframe"][index]),
                    open=columns["open"][index],
                    high=columns["high"][index],
                    low=columns["low"][index],
                    close=columns["close"][index],
                    volume=columns["volume"][index],
                )
                for index in range(table.num_rows)
            )
        except (KeyError, TypeError, ValueError) as error:
            raise CorruptDataFileError(
                "Parquet rows cannot be decoded as QuantOS Bars."
            ) from error

    def validate_schema(self, schema: pa.Schema) -> None:
        """Reject unknown versions and any field-level schema drift."""
        metadata = schema.metadata or {}
        if metadata.get(b"quantos_schema") != b"bars":
            raise CorruptDataFileError("Parquet quantos_schema metadata is invalid.")
        raw_version = metadata.get(b"schema_version")
        try:
            version = int(raw_version) if raw_version is not None else None
        except ValueError as error:
            raise CorruptDataFileError(
                "Parquet schema_version metadata is invalid."
            ) from error
        if version != BAR_SCHEMA_VERSION:
            raise UnsupportedSchemaVersionError(
                f"Unsupported Bar schema version: {version}."
            )
        if not schema.remove_metadata().equals(BAR_ARROW_SCHEMA.remove_metadata()):
            raise CorruptDataFileError("Parquet Bar fields do not match the schema.")
