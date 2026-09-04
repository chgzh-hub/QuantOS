"""Reference-data services and local calendar storage boundaries."""

from quantos.data.reference.action_codec import (
    ADJUSTMENT_FACTOR_SCHEMA_VERSION,
    CORPORATE_ACTION_SCHEMA_VERSION,
    AdjustmentFactorParquetCodec,
    CorporateActionParquetCodec,
)
from quantos.data.reference.action_quality import (
    AdjustmentFactorQualityValidator,
    CorporateActionQualityValidator,
)
from quantos.data.reference.action_store import (
    LocalAdjustmentFactorStore,
    LocalCorporateActionStore,
)
from quantos.data.reference.adapter import (
    MemoryReferenceDataAdapter,
    ReferenceDataAdapter,
)
from quantos.data.reference.codec import TRADING_SESSION_SCHEMA_VERSION
from quantos.data.reference.exceptions import (
    ReferenceDataConflictError,
    ReferenceDataCorruptionError,
    ReferenceDataRecoveryRequiredError,
    ReferenceDataStorageError,
)
from quantos.data.reference.ingestion import ReferenceIngestionService
from quantos.data.reference.instruments import (
    InstrumentReferenceService,
    is_instrument_active_on,
)
from quantos.data.reference.integrity import validate_bars_against_reference
from quantos.data.reference.models import (
    REFERENCE_MANIFEST_SCHEMA_VERSION,
    CalendarWriteResult,
    InstrumentIngestionResult,
    ReferenceFileMetadata,
    ReferenceManifest,
    ReferenceSchema,
    ReferenceWriteResult,
)
from quantos.data.reference.normalization import ReferenceNormalizer
from quantos.data.reference.quality import TradingCalendarQualityValidator
from quantos.data.reference.raw import (
    RawAdjustmentFactorRecord,
    RawCorporateActionRecord,
    RawInstrumentRecord,
    RawTradingSessionRecord,
)
from quantos.data.reference.store import LocalTradingCalendarStore

__all__ = [
    "ADJUSTMENT_FACTOR_SCHEMA_VERSION",
    "CORPORATE_ACTION_SCHEMA_VERSION",
    "TRADING_SESSION_SCHEMA_VERSION",
    "REFERENCE_MANIFEST_SCHEMA_VERSION",
    "AdjustmentFactorParquetCodec",
    "AdjustmentFactorQualityValidator",
    "CalendarWriteResult",
    "CorporateActionParquetCodec",
    "CorporateActionQualityValidator",
    "InstrumentIngestionResult",
    "InstrumentReferenceService",
    "LocalAdjustmentFactorStore",
    "LocalCorporateActionStore",
    "LocalTradingCalendarStore",
    "MemoryReferenceDataAdapter",
    "RawAdjustmentFactorRecord",
    "RawCorporateActionRecord",
    "RawInstrumentRecord",
    "RawTradingSessionRecord",
    "ReferenceDataConflictError",
    "ReferenceDataCorruptionError",
    "ReferenceDataRecoveryRequiredError",
    "ReferenceDataStorageError",
    "ReferenceFileMetadata",
    "ReferenceDataAdapter",
    "ReferenceIngestionService",
    "ReferenceManifest",
    "ReferenceNormalizer",
    "ReferenceSchema",
    "ReferenceWriteResult",
    "TradingCalendarQualityValidator",
    "validate_bars_against_reference",
    "is_instrument_active_on",
]
