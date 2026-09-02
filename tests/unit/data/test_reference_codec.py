"""Versioned Trading Session Arrow/Parquet codec tests."""

from datetime import date

import pyarrow as pa  # type: ignore[import-untyped]
import pytest

from quantos.data.exceptions import UnsupportedSchemaVersionError
from quantos.data.reference.codec import TradingSessionParquetCodec
from tests.unit.data.reference_helpers import make_reference_session


def test_codec_round_trip_preserves_uuid_name_date_and_utc_instants() -> None:
    sessions = (
        make_reference_session(),
        make_reference_session(session_name="afternoon", open_hour=15, close_hour=17),
    )
    codec = TradingSessionParquetCodec()

    restored = codec.table_to_sessions(codec.sessions_to_table(sessions))

    assert restored == sessions
    assert restored[0].open_time.isoformat() == "2026-01-05T01:30:00+00:00"


def test_codec_declares_required_schema_metadata_and_date_type() -> None:
    table = TradingSessionParquetCodec().sessions_to_table((make_reference_session(),))

    assert table.schema.metadata[b"quantos_schema"] == b"trading_sessions"
    assert table.schema.metadata[b"schema_version"] == b"1"
    assert table.schema.field("trading_date").type == pa.date32()
    assert table.schema.field("open_time").type == pa.timestamp("us", tz="UTC")


def test_codec_rejects_unknown_schema_version() -> None:
    codec = TradingSessionParquetCodec()
    table = codec.sessions_to_table((make_reference_session(),))
    metadata = dict(table.schema.metadata or {})
    metadata[b"schema_version"] = b"999"

    with pytest.raises(UnsupportedSchemaVersionError):
        codec.table_to_sessions(table.replace_schema_metadata(metadata))


def test_codec_keeps_trading_date_independent_from_utc_date() -> None:
    session = make_reference_session(
        trading_date=date(2026, 1, 5), open_hour=0, close_hour=1
    )
    restored = TradingSessionParquetCodec().table_to_sessions(
        TradingSessionParquetCodec().sessions_to_table((session,))
    )[0]

    assert restored.trading_date == date(2026, 1, 5)
    assert restored.open_time.date() == date(2026, 1, 4)
