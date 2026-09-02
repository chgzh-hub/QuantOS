"""Versioned Arrow conversion for explicit Trading Sessions."""

from collections.abc import Sequence
from datetime import timezone

import pyarrow as pa  # type: ignore[import-untyped]

from quantos.data.calendar import TradingSession
from quantos.data.exceptions import UnsupportedSchemaVersionError
from quantos.data.reference.exceptions import ReferenceDataCorruptionError

TRADING_SESSION_SCHEMA_VERSION = 1
_BASE_METADATA = {
    b"quantos_schema": b"trading_sessions",
    b"schema_version": str(TRADING_SESSION_SCHEMA_VERSION).encode(),
}
TRADING_SESSION_ARROW_SCHEMA = pa.schema(
    [
        pa.field("session_id", pa.string(), nullable=False),
        pa.field("session_name", pa.string(), nullable=False),
        pa.field("exchange", pa.string(), nullable=False),
        pa.field("trading_date", pa.date32(), nullable=False),
        pa.field("open_time", pa.timestamp("us", tz="UTC"), nullable=False),
        pa.field("close_time", pa.timestamp("us", tz="UTC"), nullable=False),
    ],
    metadata=_BASE_METADATA,
)


class TradingSessionParquetCodec:
    """Round-trip Domain sessions without guessing dates or timezones."""

    @property
    def schema(self) -> pa.Schema:
        return TRADING_SESSION_ARROW_SCHEMA

    def sessions_to_table(self, sessions: Sequence[TradingSession]) -> pa.Table:
        values = {
            "session_id": [str(session.session_id) for session in sessions],
            "session_name": [session.session_name for session in sessions],
            "exchange": [session.exchange for session in sessions],
            "trading_date": [session.trading_date for session in sessions],
            "open_time": [
                session.open_time.astimezone(timezone.utc) for session in sessions
            ],
            "close_time": [
                session.close_time.astimezone(timezone.utc) for session in sessions
            ],
        }
        try:
            return pa.Table.from_pydict(values, schema=TRADING_SESSION_ARROW_SCHEMA)
        except (pa.ArrowException, ValueError) as error:
            raise ReferenceDataCorruptionError(
                "Trading Session values do not fit the Reference schema."
            ) from error

    def table_to_sessions(self, table: pa.Table) -> tuple[TradingSession, ...]:
        self.validate_schema(table.schema)
        columns = table.to_pydict()
        try:
            return tuple(
                TradingSession(
                    session_id=columns["session_id"][index],
                    session_name=columns["session_name"][index],
                    exchange=columns["exchange"][index],
                    trading_date=columns["trading_date"][index],
                    open_time=columns["open_time"][index],
                    close_time=columns["close_time"][index],
                )
                for index in range(table.num_rows)
            )
        except (KeyError, TypeError, ValueError) as error:
            raise ReferenceDataCorruptionError(
                "Parquet rows cannot be decoded as Trading Sessions."
            ) from error

    def validate_schema(self, schema: pa.Schema) -> None:
        metadata = schema.metadata or {}
        if metadata.get(b"quantos_schema") != b"trading_sessions":
            raise ReferenceDataCorruptionError(
                "Trading Session quantos_schema metadata is invalid."
            )
        raw_version = metadata.get(b"schema_version")
        try:
            version = int(raw_version) if raw_version is not None else None
        except ValueError as error:
            raise ReferenceDataCorruptionError(
                "Trading Session schema_version metadata is invalid."
            ) from error
        if version != TRADING_SESSION_SCHEMA_VERSION:
            raise UnsupportedSchemaVersionError(
                f"Unsupported Trading Session schema version: {version}."
            )
        if not schema.remove_metadata().equals(
            TRADING_SESSION_ARROW_SCHEMA.remove_metadata()
        ):
            raise ReferenceDataCorruptionError(
                "Trading Session Parquet fields do not match the schema."
            )
