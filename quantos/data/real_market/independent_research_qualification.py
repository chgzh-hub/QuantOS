"""Fail-closed qualification helpers for the frozen M1-17 dataset."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal

from quantos.core.enums import AdjustmentType, CorporateActionType, Timeframe
from quantos.core.models import Bar, CorporateAction
from quantos.data.calendar import TradingSession
from quantos.data.quality import BarQualityValidator
from quantos.data.real_market.independent_research_models import (
    CorporateActionComponent,
    InstrumentYearCoverage,
    WarmupEvidence,
)
from quantos.data.real_market.independent_research_scope import (
    ACQUISITION_END,
    TECHNICAL_CONTEXT_START,
)
from quantos.data.snapshot import InstrumentKey

SUPPORTED_ACTION_TYPES = frozenset(
    {
        CorporateActionType.CASH_DIVIDEND,
        CorporateActionType.SPLIT,
        CorporateActionType.REVERSE_SPLIT,
    }
)


def qualify_instrument_coverage(
    *,
    instrument: InstrumentKey,
    sessions: Sequence[TradingSession],
    bars: Sequence[Bar],
) -> tuple[InstrumentYearCoverage, ...]:
    """Validate exact expected dates without deriving authority from provider rows."""
    expected = tuple(
        item
        for item in sessions
        if item.exchange == instrument.exchange
        and TECHNICAL_CONTEXT_START <= item.close_time < ACQUISITION_END
    )
    expected_by_close = {item.close_time: item.trading_date for item in expected}
    if len(expected_by_close) != len(expected):
        raise ValueError("Reviewed Calendar contains ambiguous close timestamps.")

    selected = tuple(
        item
        for item in bars
        if item.symbol == instrument.symbol and item.exchange == instrument.exchange
    )
    wrong_identity = len(bars) - len(selected)
    invalid = wrong_identity
    valid_dates: list[date] = []
    for bar in selected:
        trading_date = expected_by_close.get(bar.timestamp)
        if (
            trading_date is None
            or bar.timeframe is not Timeframe.ONE_DAY
            or not TECHNICAL_CONTEXT_START <= bar.timestamp < ACQUISITION_END
        ):
            invalid += 1
            continue
        valid_dates.append(trading_date)
    quality = BarQualityValidator().validate_bars(selected)
    if not quality.is_valid:
        invalid += 1

    observed = Counter(valid_dates)
    expected_by_year: dict[int, set[date]] = {}
    for session in expected:
        expected_by_year.setdefault(session.trading_date.year, set()).add(
            session.trading_date
        )
    result: list[InstrumentYearCoverage] = []
    for year in range(2009, 2022):
        expected_dates = expected_by_year.get(year, set())
        observed_dates = {value for value in observed if value.year == year}
        duplicate = sum(
            count - 1
            for value, count in observed.items()
            if value.year == year and count > 1
        )
        received = len(observed_dates & expected_dates)
        missing = len(expected_dates - observed_dates)
        year_invalid = invalid if year == 2009 else 0
        coverage = InstrumentYearCoverage(
            instrument=instrument,
            year=year,
            expected=len(expected_dates),
            received=received,
            missing=missing,
            duplicate=duplicate,
            invalid=year_invalid,
            coverage_ratio=Decimal(received) / Decimal(len(expected_dates)),
        )
        result.append(coverage)
    frozen = tuple(result)
    if not all(item.complete for item in frozen):
        raise ValueError("Provider Bars fail per-Instrument/year coverage.")
    return frozen


def corporate_action_component(
    *,
    instrument: InstrumentKey,
    actions: Sequence[CorporateAction],
    content_hash: str,
    unsupported_action_types: Sequence[str] = (),
) -> CorporateActionComponent:
    """Create an explicit component, including an authoritative zero-action fact."""
    selected = tuple(
        item
        for item in actions
        if item.symbol == instrument.symbol and item.exchange == instrument.exchange
    )
    if len(selected) != len(actions):
        raise ValueError(
            "Corporate Action identity is outside the declared Instrument."
        )
    unsupported = tuple(sorted({item.strip() for item in unsupported_action_types}))
    if any(not value for value in unsupported):
        raise ValueError("Unsupported Corporate Action identity is empty.")
    observed_types = {item.action_type for item in selected}
    model_unsupported = observed_types - SUPPORTED_ACTION_TYPES
    unsupported = tuple(
        sorted({*unsupported, *(item.value for item in model_unsupported)})
    )
    if unsupported:
        raise ValueError("Unsupported Corporate Actions block Dataset eligibility.")
    action_types = tuple(sorted(observed_types & SUPPORTED_ACTION_TYPES, key=str))
    component = CorporateActionComponent(
        instrument=instrument,
        content_hash=content_hash,
        total_count=len(selected),
        cash_dividend_count=sum(
            item.action_type is CorporateActionType.CASH_DIVIDEND for item in selected
        ),
        split_count=sum(
            item.action_type is CorporateActionType.SPLIT for item in selected
        ),
        reverse_split_count=sum(
            item.action_type is CorporateActionType.REVERSE_SPLIT for item in selected
        ),
        action_types=action_types,
        unsupported_action_types=unsupported,
        accounting_expressible=not unsupported,
    )
    if not component.accounting_expressible:
        raise ValueError("Unsupported Corporate Actions block Dataset eligibility.")
    return component


def warmup_evidence(
    *,
    instrument: InstrumentKey,
    evaluation_start: datetime,
    bars: Sequence[Bar],
) -> WarmupEvidence:
    selected = tuple(
        sorted(
            (
                item.timestamp
                for item in bars
                if item.symbol == instrument.symbol
                and item.exchange == instrument.exchange
                and item.timestamp < evaluation_start
            )
        )
    )
    if len(selected) < 5:
        raise ValueError("Instrument has insufficient pre-evaluation warmup Bars.")
    last_five = selected[-5:]
    exact_five = (
        last_five[0],
        last_five[1],
        last_five[2],
        last_five[3],
        last_five[4],
    )
    return WarmupEvidence(
        instrument=instrument,
        evaluation_start=evaluation_start,
        last_five_session_timestamps=exact_five,
    )


def validate_raw_none_request(*, adjustment: AdjustmentType) -> None:
    if adjustment is not AdjustmentType.NONE:
        raise ValueError("M1-17 permits only raw/NONE Bars.")
