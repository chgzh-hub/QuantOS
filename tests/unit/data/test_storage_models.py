"""Serialization and immutability tests for local DataHub results."""

from uuid import uuid4

import pytest
from pydantic import ValidationError

from quantos.core.enums import Timeframe
from quantos.core.time import utc_now
from quantos.data.quality import BarQualityValidator
from quantos.data.storage import (
    BAR_SCHEMA_VERSION,
    BarFileMetadata,
    BarWriteResult,
    DataLineage,
    StoreValidationResult,
)
from tests.unit.data.factories import make_bar


def test_storage_models_are_frozen_and_json_serializable() -> None:
    now = utc_now()
    ingestion_id = uuid4()
    lineage = DataLineage(
        source="synthetic-test-data",
        ingestion_id=ingestion_id,
        created_at=now,
        schema_version=BAR_SCHEMA_VERSION,
    )
    metadata = BarFileMetadata(
        relative_path="bars/exchange=XTEST/file.parquet",
        schema_version=BAR_SCHEMA_VERSION,
        exchange="XTEST",
        timeframe=Timeframe.ONE_DAY,
        partition_year=2026,
        partition_month=1,
        start_timestamp=now,
        end_timestamp=now,
        record_count=1,
        created_at=now,
        content_hash="a" * 64,
        source="synthetic-test-data",
        lineage_id=lineage.lineage_id,
        ingestion_id=ingestion_id,
    )
    result = BarWriteResult(
        files_written=1,
        records_written=1,
        records_skipped=0,
        quality_report=BarQualityValidator().validate_bars((make_bar(),)),
        lineage=lineage,
        file_metadata=(metadata,),
    )
    validation = StoreValidationResult(
        is_valid=True, files_checked=1, records_checked=1
    )

    assert DataLineage.model_validate_json(lineage.model_dump_json()) == lineage
    assert BarFileMetadata.model_validate_json(metadata.model_dump_json()) == metadata
    assert BarWriteResult.model_validate_json(result.model_dump_json()) == result
    assert (
        StoreValidationResult.model_validate_json(validation.model_dump_json())
        == validation
    )
    with pytest.raises(ValidationError):
        lineage.source = "changed"


def test_lineage_preserves_uuid_timezone_enum_and_schema_version() -> None:
    lineage = DataLineage(source="local", schema_version=BAR_SCHEMA_VERSION)
    restored = DataLineage.model_validate_json(lineage.model_dump_json())

    assert restored.ingestion_id == lineage.ingestion_id
    assert restored.created_at.tzinfo is not None
    assert restored.schema_version == 1
