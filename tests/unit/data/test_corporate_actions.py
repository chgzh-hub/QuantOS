"""Corporate Action, cumulative Factor, codec, and quality tests."""

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import pyarrow as pa  # type: ignore[import-untyped]
import pytest
from pydantic import ValidationError

from quantos.core.enums import AdjustmentType, CorporateActionType
from quantos.core.models import AdjustmentFactor, CorporateAction
from quantos.data.exceptions import UnsupportedSchemaVersionError
from quantos.data.reference import (
    AdjustmentFactorParquetCodec,
    AdjustmentFactorQualityValidator,
    CorporateActionParquetCodec,
    CorporateActionQualityValidator,
)

INSTRUMENT_ID = UUID("00000000-0000-0000-0000-000000000015")
ACTION_ID = UUID("00000000-0000-0000-0000-000000000115")
FACTOR_ID = UUID("00000000-0000-0000-0000-000000000215")
NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def make_action(**changes: object) -> CorporateAction:
    values: dict[str, object] = {
        "action_id": ACTION_ID,
        "instrument_id": INSTRUMENT_ID,
        "symbol": "TEST_A",
        "exchange": "TESTEX",
        "action_type": CorporateActionType.CASH_DIVIDEND,
        "ex_date": date(2026, 1, 5),
        "announced_at": NOW,
        "effective_at": NOW,
        "cash_amount": Decimal("0.123456789012345678"),
        "currency": "CNY",
        "source": "synthetic-actions",
        "created_at": NOW,
    }
    values.update(changes)
    return CorporateAction.model_validate(values)


def make_factor(**changes: object) -> AdjustmentFactor:
    values: dict[str, object] = {
        "factor_id": FACTOR_ID,
        "instrument_id": INSTRUMENT_ID,
        "symbol": "TEST_A",
        "exchange": "TESTEX",
        "effective_date": date(2026, 1, 5),
        "adjustment_type": AdjustmentType.FORWARD,
        "factor": Decimal("0.123456789012345678"),
        "source_action_ids": (ACTION_ID,),
        "source": "synthetic-factors",
        "created_at": NOW,
    }
    values.update(changes)
    return AdjustmentFactor.model_validate(values)


def test_cash_action_rules_are_explicit() -> None:
    cash = make_action()

    assert cash.currency == "CNY"
    with pytest.raises(ValidationError):
        make_action(cash_amount=0.1)
    with pytest.raises(ValidationError):
        make_action(announced_at=datetime(2026, 1, 1))


@pytest.mark.parametrize(
    "action_type",
    (
        CorporateActionType.STOCK_DIVIDEND,
        CorporateActionType.SPLIT,
        CorporateActionType.REVERSE_SPLIT,
        CorporateActionType.RIGHTS_ISSUE,
    ),
)
def test_all_share_action_types_require_explicit_positive_ratio(
    action_type: CorporateActionType,
) -> None:
    action = make_action(
        action_id=uuid4(),
        action_type=action_type,
        cash_amount=None,
        currency=None,
        ratio_numerator=Decimal("2"),
        ratio_denominator=Decimal("1"),
    )

    assert action.ratio_numerator == Decimal("2")
    with pytest.raises(ValidationError):
        make_action(
            action_type=action_type,
            cash_amount=None,
            currency=None,
        )


def test_factor_rejects_none_float_nonpositive_and_duplicate_sources() -> None:
    with pytest.raises(ValidationError):
        make_factor(adjustment_type=AdjustmentType.NONE)
    with pytest.raises(ValidationError):
        make_factor(factor=0.5)
    with pytest.raises(ValidationError):
        make_factor(factor=Decimal("0"))
    with pytest.raises(ValidationError):
        make_factor(source_action_ids=(ACTION_ID, ACTION_ID))


def test_action_and_factor_arrow_codecs_round_trip_exact_decimals() -> None:
    action = make_action()
    factor = make_factor()
    action_codec = CorporateActionParquetCodec()
    factor_codec = AdjustmentFactorParquetCodec()

    assert action_codec.table_to_actions(action_codec.actions_to_table((action,))) == (
        action,
    )
    assert factor_codec.table_to_factors(factor_codec.factors_to_table((factor,))) == (
        factor,
    )


def test_unknown_codec_version_fails_closed() -> None:
    codec = AdjustmentFactorParquetCodec()
    table = codec.factors_to_table((make_factor(),))
    metadata = dict(table.schema.metadata or {})
    metadata[b"schema_version"] = b"999"
    invalid = table.replace_schema_metadata(metadata)

    with pytest.raises(UnsupportedSchemaVersionError):
        codec.table_to_factors(invalid)


def test_quality_rejects_rebound_ids_and_non_monotonic_factor_dates() -> None:
    action_report = CorporateActionQualityValidator().validate_actions(
        (make_action(), make_action(symbol="TEST_B"))
    )
    factor_report = AdjustmentFactorQualityValidator().validate_factors(
        (
            make_factor(effective_date=date(2026, 1, 6)),
            make_factor(
                factor_id=uuid4(),
                effective_date=date(2026, 1, 5),
                factor=Decimal("0.9"),
            ),
        )
    )

    assert not action_report.is_valid
    assert not factor_report.is_valid


def test_factor_schema_uses_decimal_not_float() -> None:
    field = AdjustmentFactorParquetCodec().schema.field("factor")
    assert pa.types.is_decimal(field.type)
    assert not pa.types.is_floating(field.type)
