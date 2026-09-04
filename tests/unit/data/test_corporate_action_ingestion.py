"""Strict Corporate Action and cumulative Factor ingestion tests."""

import asyncio
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from quantos.core.enums import AdjustmentType
from quantos.data.exceptions import DataValidationError
from quantos.data.reference import (
    InstrumentReferenceService,
    LocalAdjustmentFactorStore,
    LocalCorporateActionStore,
    LocalTradingCalendarStore,
    MemoryReferenceDataAdapter,
    RawAdjustmentFactorRecord,
    RawCorporateActionRecord,
    ReferenceIngestionService,
)
from tests.unit.data.reference_helpers import (
    MemoryInstrumentRepository,
    make_reference_instrument,
)

ACTION_ID = UUID("00000000-0000-0000-0000-000000000115")
SOURCE = "synthetic-reference-ingestion"


def raw_action(instrument_id: UUID) -> RawCorporateActionRecord:
    return RawCorporateActionRecord(
        raw_action_id=ACTION_ID,
        raw_instrument_id=instrument_id,
        raw_symbol=" TEST_A ",
        raw_exchange=" testex ",
        raw_action_type="cash_dividend",
        raw_ex_date="2026-01-05",
        raw_announced_at="2026-01-01T00:00:00+08:00",
        raw_cash_amount="0.123456789012345678",
        raw_currency="CNY",
        raw_source=SOURCE,
    )


def raw_factor(instrument_id: UUID) -> RawAdjustmentFactorRecord:
    return RawAdjustmentFactorRecord(
        raw_instrument_id=instrument_id,
        raw_symbol="TEST_A",
        raw_exchange="TESTEX",
        raw_effective_date="2026-01-01",
        raw_adjustment_type="forward",
        raw_factor="0.987654321098765432",
        raw_source_action_ids=(ACTION_ID,),
        raw_source=SOURCE,
    )


def service(
    tmp_path: Path,
    *,
    authoritative_id: UUID,
    fact_id: UUID,
) -> tuple[
    ReferenceIngestionService,
    LocalCorporateActionStore,
    LocalAdjustmentFactorStore,
]:
    instrument = make_reference_instrument(instrument_id=authoritative_id)
    repository = MemoryInstrumentRepository((instrument,))
    action_store = LocalCorporateActionStore(tmp_path)
    factor_store = LocalAdjustmentFactorStore(tmp_path)
    adapter = MemoryReferenceDataAdapter(
        source_name=SOURCE,
        corporate_actions=(raw_action(fact_id),),
        adjustment_factors=(raw_factor(fact_id),),
    )
    ingestion = ReferenceIngestionService(
        adapter=adapter,
        instrument_repository=repository,
        calendar_store=LocalTradingCalendarStore(tmp_path),
        instrument_reference=InstrumentReferenceService(repository),
        corporate_action_store=action_store,
        adjustment_factor_store=factor_store,
    )
    return ingestion, action_store, factor_store


def test_strict_ingestion_normalizes_and_writes_matching_instrument(
    tmp_path: Path,
) -> None:
    instrument_id = uuid4()
    ingestion, action_store, factor_store = service(
        tmp_path,
        authoritative_id=instrument_id,
        fact_id=instrument_id,
    )

    action_result = asyncio.run(ingestion.ingest_corporate_actions())
    factor_result = asyncio.run(ingestion.ingest_adjustment_factors())
    stored_action = asyncio.run(action_store.get_corporate_actions(instrument_id))[0]
    stored_factor = asyncio.run(
        factor_store.get_factor_for_date(
            instrument_id,
            stored_action.ex_date,
            AdjustmentType.FORWARD,
        )
    )

    assert action_result.records_written == 1
    assert factor_result.records_written == 1
    assert str(stored_action.cash_amount) == "0.123456789012345678"
    assert stored_factor is not None
    assert str(stored_factor.factor) == "0.987654321098765432"


def test_unknown_or_mismatched_instrument_rejects_whole_batch(
    tmp_path: Path,
) -> None:
    authoritative_id = uuid4()
    ingestion, action_store, factor_store = service(
        tmp_path,
        authoritative_id=authoritative_id,
        fact_id=uuid4(),
    )

    with pytest.raises(DataValidationError):
        asyncio.run(ingestion.ingest_corporate_actions())
    with pytest.raises(DataValidationError):
        asyncio.run(ingestion.ingest_adjustment_factors())

    assert asyncio.run(action_store.list_files()) == ()
    assert asyncio.run(factor_store.list_files()) == ()


def test_raw_records_reject_float_and_naive_datetime() -> None:
    instrument_id = uuid4()
    invalid_cash = raw_action(instrument_id).model_dump()
    invalid_cash["raw_cash_amount"] = 0.1
    with pytest.raises(ValidationError):
        RawCorporateActionRecord.model_validate(invalid_cash)
    with pytest.raises(ValidationError):
        RawAdjustmentFactorRecord.model_validate(
            {
                "raw_instrument_id": instrument_id,
                "raw_symbol": "TEST_A",
                "raw_exchange": "TESTEX",
                "raw_effective_date": "2026-01-01",
                "raw_adjustment_type": "forward",
                "raw_factor": 0.5,
                "raw_source": SOURCE,
            }
        )
    invalid = raw_action(instrument_id).model_copy(
        update={"raw_announced_at": "2026-01-01T00:00:00"}
    )
    ingestion, _, _ = service(
        Path("/private/tmp/unused-quantos-m015"),
        authoritative_id=instrument_id,
        fact_id=instrument_id,
    )
    with pytest.raises(DataValidationError):
        ingestion._normalizer.normalize_corporate_actions((invalid,))
