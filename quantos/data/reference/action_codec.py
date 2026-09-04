"""Versioned Arrow codecs for Corporate Actions and cumulative Factors."""

from collections.abc import Sequence
from datetime import timezone

import pyarrow as pa  # type: ignore[import-untyped]

from quantos.core.models import AdjustmentFactor, CorporateAction
from quantos.data.exceptions import UnsupportedSchemaVersionError
from quantos.data.reference.exceptions import ReferenceDataCorruptionError

CORPORATE_ACTION_SCHEMA_VERSION = 1
ADJUSTMENT_FACTOR_SCHEMA_VERSION = 1
_DECIMAL = pa.decimal128(38, 18)

CORPORATE_ACTION_ARROW_SCHEMA = pa.schema(
    [
        pa.field("action_id", pa.string(), nullable=False),
        pa.field("instrument_id", pa.string(), nullable=False),
        pa.field("symbol", pa.string(), nullable=False),
        pa.field("exchange", pa.string(), nullable=False),
        pa.field("action_type", pa.string(), nullable=False),
        pa.field("ex_date", pa.date32(), nullable=False),
        pa.field("record_date", pa.date32()),
        pa.field("payment_date", pa.date32()),
        pa.field("announced_at", pa.timestamp("us", tz="UTC")),
        pa.field("effective_at", pa.timestamp("us", tz="UTC")),
        pa.field("cash_amount", _DECIMAL),
        pa.field("ratio_numerator", _DECIMAL),
        pa.field("ratio_denominator", _DECIMAL),
        pa.field("currency", pa.string()),
        pa.field("source", pa.string(), nullable=False),
        pa.field("created_at", pa.timestamp("us", tz="UTC"), nullable=False),
    ],
    metadata={
        b"quantos_schema": b"corporate_actions",
        b"schema_version": str(CORPORATE_ACTION_SCHEMA_VERSION).encode(),
    },
)

ADJUSTMENT_FACTOR_ARROW_SCHEMA = pa.schema(
    [
        pa.field("factor_id", pa.string(), nullable=False),
        pa.field("instrument_id", pa.string(), nullable=False),
        pa.field("symbol", pa.string(), nullable=False),
        pa.field("exchange", pa.string(), nullable=False),
        pa.field("effective_date", pa.date32(), nullable=False),
        pa.field("adjustment_type", pa.string(), nullable=False),
        pa.field("factor", _DECIMAL, nullable=False),
        pa.field("source_action_ids", pa.list_(pa.string()), nullable=False),
        pa.field("source", pa.string(), nullable=False),
        pa.field("created_at", pa.timestamp("us", tz="UTC"), nullable=False),
    ],
    metadata={
        b"quantos_schema": b"adjustment_factors",
        b"schema_version": str(ADJUSTMENT_FACTOR_SCHEMA_VERSION).encode(),
    },
)


def _utc(value: object) -> object:
    return value if value is None else value.astimezone(timezone.utc)  # type: ignore[attr-defined]


def _validate_schema(
    schema: pa.Schema,
    *,
    expected_name: bytes,
    expected_version: int,
    expected_schema: pa.Schema,
) -> None:
    metadata = schema.metadata or {}
    if metadata.get(b"quantos_schema") != expected_name:
        raise ReferenceDataCorruptionError("Reference quantos_schema is invalid.")
    raw_version = metadata.get(b"schema_version")
    try:
        version = int(raw_version) if raw_version is not None else None
    except ValueError as error:
        raise ReferenceDataCorruptionError(
            "Reference schema_version metadata is invalid."
        ) from error
    if version != expected_version:
        raise UnsupportedSchemaVersionError(
            f"Unsupported Reference schema version: {version}."
        )
    if not schema.remove_metadata().equals(expected_schema.remove_metadata()):
        raise ReferenceDataCorruptionError(
            "Reference Parquet fields do not match the declared schema."
        )


class CorporateActionParquetCodec:
    @property
    def schema(self) -> pa.Schema:
        return CORPORATE_ACTION_ARROW_SCHEMA

    def actions_to_table(self, actions: Sequence[CorporateAction]) -> pa.Table:
        values = {
            "action_id": [str(item.action_id) for item in actions],
            "instrument_id": [str(item.instrument_id) for item in actions],
            "symbol": [item.symbol for item in actions],
            "exchange": [item.exchange for item in actions],
            "action_type": [item.action_type.value for item in actions],
            "ex_date": [item.ex_date for item in actions],
            "record_date": [item.record_date for item in actions],
            "payment_date": [item.payment_date for item in actions],
            "announced_at": [_utc(item.announced_at) for item in actions],
            "effective_at": [_utc(item.effective_at) for item in actions],
            "cash_amount": [item.cash_amount for item in actions],
            "ratio_numerator": [item.ratio_numerator for item in actions],
            "ratio_denominator": [item.ratio_denominator for item in actions],
            "currency": [item.currency for item in actions],
            "source": [item.source for item in actions],
            "created_at": [_utc(item.created_at) for item in actions],
        }
        try:
            return pa.Table.from_pydict(values, schema=self.schema)
        except (pa.ArrowException, ValueError) as error:
            raise ReferenceDataCorruptionError(
                "Corporate Action values do not fit schema precision."
            ) from error

    def table_to_actions(self, table: pa.Table) -> tuple[CorporateAction, ...]:
        self.validate_schema(table.schema)
        columns = table.to_pydict()
        try:
            return tuple(
                CorporateAction(
                    action_id=columns["action_id"][index],
                    instrument_id=columns["instrument_id"][index],
                    symbol=columns["symbol"][index],
                    exchange=columns["exchange"][index],
                    action_type=columns["action_type"][index],
                    ex_date=columns["ex_date"][index],
                    record_date=columns["record_date"][index],
                    payment_date=columns["payment_date"][index],
                    announced_at=columns["announced_at"][index],
                    effective_at=columns["effective_at"][index],
                    cash_amount=columns["cash_amount"][index],
                    ratio_numerator=columns["ratio_numerator"][index],
                    ratio_denominator=columns["ratio_denominator"][index],
                    currency=columns["currency"][index],
                    source=columns["source"][index],
                    created_at=columns["created_at"][index],
                )
                for index in range(table.num_rows)
            )
        except (KeyError, TypeError, ValueError) as error:
            raise ReferenceDataCorruptionError(
                "Parquet rows cannot be decoded as Corporate Actions."
            ) from error

    def validate_schema(self, schema: pa.Schema) -> None:
        _validate_schema(
            schema,
            expected_name=b"corporate_actions",
            expected_version=CORPORATE_ACTION_SCHEMA_VERSION,
            expected_schema=self.schema,
        )


class AdjustmentFactorParquetCodec:
    @property
    def schema(self) -> pa.Schema:
        return ADJUSTMENT_FACTOR_ARROW_SCHEMA

    def factors_to_table(self, factors: Sequence[AdjustmentFactor]) -> pa.Table:
        values = {
            "factor_id": [str(item.factor_id) for item in factors],
            "instrument_id": [str(item.instrument_id) for item in factors],
            "symbol": [item.symbol for item in factors],
            "exchange": [item.exchange for item in factors],
            "effective_date": [item.effective_date for item in factors],
            "adjustment_type": [item.adjustment_type.value for item in factors],
            "factor": [item.factor for item in factors],
            "source_action_ids": [
                [str(action_id) for action_id in item.source_action_ids]
                for item in factors
            ],
            "source": [item.source for item in factors],
            "created_at": [_utc(item.created_at) for item in factors],
        }
        try:
            return pa.Table.from_pydict(values, schema=self.schema)
        except (pa.ArrowException, ValueError) as error:
            raise ReferenceDataCorruptionError(
                "Adjustment Factor values do not fit schema precision."
            ) from error

    def table_to_factors(self, table: pa.Table) -> tuple[AdjustmentFactor, ...]:
        self.validate_schema(table.schema)
        columns = table.to_pydict()
        try:
            return tuple(
                AdjustmentFactor(
                    factor_id=columns["factor_id"][index],
                    instrument_id=columns["instrument_id"][index],
                    symbol=columns["symbol"][index],
                    exchange=columns["exchange"][index],
                    effective_date=columns["effective_date"][index],
                    adjustment_type=columns["adjustment_type"][index],
                    factor=columns["factor"][index],
                    source_action_ids=tuple(columns["source_action_ids"][index]),
                    source=columns["source"][index],
                    created_at=columns["created_at"][index],
                )
                for index in range(table.num_rows)
            )
        except (KeyError, TypeError, ValueError) as error:
            raise ReferenceDataCorruptionError(
                "Parquet rows cannot be decoded as Adjustment Factors."
            ) from error

    def validate_schema(self, schema: pa.Schema) -> None:
        _validate_schema(
            schema,
            expected_name=b"adjustment_factors",
            expected_version=ADJUSTMENT_FACTOR_SCHEMA_VERSION,
            expected_schema=self.schema,
        )
