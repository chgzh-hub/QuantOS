"""Internal parameterized DuckDB queries over trusted Parquet paths."""

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

import duckdb

from quantos.core.enums import Timeframe
from quantos.core.models import Bar
from quantos.data.exceptions import DataStorageError


class DuckDBBarQuery:
    """Query selected files with one short-lived in-memory connection."""

    def query(
        self,
        paths: Sequence[Path],
        *,
        symbols: Sequence[str],
        exchange: str | None,
        timeframe: Timeframe,
        start: datetime,
        end: datetime,
        limit: int | None,
    ) -> tuple[Bar, ...]:
        if not paths:
            return ()
        symbol_placeholders = ", ".join("?" for _ in symbols)
        exchange_clause = "" if exchange is None else " AND exchange = ?"
        limit_clause = "" if limit is None else " LIMIT ?"
        sql = f"""
            SELECT symbol, exchange, timestamp, timeframe,
                   open, high, low, close, volume
            FROM read_parquet(?)
            WHERE symbol IN ({symbol_placeholders})
              AND timeframe = ?
              AND timestamp >= ?
              AND timestamp < ?
              {exchange_clause}
            ORDER BY symbol, timestamp, exchange
            {limit_clause}
        """
        parameters: list[object] = [
            [str(path) for path in paths],
            *symbols,
            timeframe.value,
            start,
            end,
        ]
        if exchange is not None:
            parameters.append(exchange)
        if limit is not None:
            parameters.append(limit)
        connection = duckdb.connect(database=":memory:")
        try:
            rows = connection.execute(sql, parameters).fetchall()
        except duckdb.Error as error:
            raise DataStorageError("DuckDB could not query local Bar files.") from error
        finally:
            connection.close()
        try:
            return tuple(
                Bar(
                    symbol=row[0],
                    exchange=row[1],
                    timestamp=row[2],
                    timeframe=Timeframe(row[3]),
                    open=row[4],
                    high=row[5],
                    low=row[6],
                    close=row[7],
                    volume=row[8],
                )
                for row in rows
            )
        except (TypeError, ValueError) as error:
            raise DataStorageError("DuckDB returned invalid Bar data.") from error
