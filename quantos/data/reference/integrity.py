"""Optional cross-dataset checks that never mutate Bars or infer dates."""

from collections.abc import Mapping, Sequence
from datetime import date

from quantos.core.enums import DataQualityIssueType, DataQualitySeverity
from quantos.core.models import Bar
from quantos.data.quality import DataQualityIssue, DataQualityReport
from quantos.data.reference.instruments import (
    InstrumentReferenceService,
    is_instrument_active_on,
)


async def validate_bars_against_reference(
    bars: Sequence[Bar],
    instrument_reference: InstrumentReferenceService,
    *,
    trading_dates: Mapping[int, date] | None = None,
) -> DataQualityReport:
    """Check identity and optionally explicit trading dates without UTC guessing."""
    issues: list[DataQualityIssue] = []
    invalid_indices: set[int] = set()
    for index, bar in enumerate(bars):
        instrument = await instrument_reference.get_instrument(bar.symbol, bar.exchange)
        if instrument is None:
            invalid_indices.add(index)
            issues.append(
                DataQualityIssue(
                    issue_type=DataQualityIssueType.UNKNOWN_INSTRUMENT,
                    severity=DataQualitySeverity.ERROR,
                    symbol=bar.symbol,
                    timestamp=bar.timestamp,
                    message="Bar identity is absent from the Instrument Master.",
                    field_name="symbol/exchange",
                )
            )
            continue
        trading_date = None if trading_dates is None else trading_dates.get(index)
        if trading_date is not None and not is_instrument_active_on(
            instrument, trading_date
        ):
            invalid_indices.add(index)
            issues.append(
                DataQualityIssue(
                    issue_type=DataQualityIssueType.OUT_OF_RANGE,
                    severity=DataQualitySeverity.ERROR,
                    symbol=bar.symbol,
                    timestamp=bar.timestamp,
                    message="Bar trading date is outside the Instrument lifecycle.",
                    field_name="trading_date",
                )
            )
    return DataQualityReport(
        total_records=len(bars),
        valid_records=len(bars) - len(invalid_indices),
        issues=tuple(issues),
        is_valid=not issues,
    )
