"""Strict Corporate Action and cumulative Adjustment Factor quality gates."""

from collections.abc import Sequence
from datetime import date
from uuid import UUID

from quantos.core.enums import (
    AdjustmentType,
    CorporateActionType,
    DataQualityIssueType,
    DataQualitySeverity,
)
from quantos.core.models import AdjustmentFactor, CorporateAction
from quantos.core.time import is_timezone_aware
from quantos.data.quality import DataQualityIssue, DataQualityReport

InstrumentIdentity = tuple[str, str]
FactorNaturalKey = tuple[UUID, date, AdjustmentType]


def _issue(
    issue_type: DataQualityIssueType,
    message: str,
    *,
    symbol: str | None = None,
    field_name: str | None = None,
) -> DataQualityIssue:
    return DataQualityIssue(
        issue_type=issue_type,
        severity=DataQualitySeverity.ERROR,
        symbol=symbol,
        message=message,
        field_name=field_name,
    )


def _report(
    total: int, invalid_indices: set[int], issues: list[DataQualityIssue]
) -> DataQualityReport:
    return DataQualityReport(
        total_records=total,
        valid_records=total - len(invalid_indices),
        issues=tuple(issues),
        is_valid=not issues,
    )


def _check_instrument_identity(
    *,
    index: int,
    instrument_id: UUID,
    identity: InstrumentIdentity,
    first_identity_by_id: dict[UUID, tuple[int, InstrumentIdentity]],
    first_id_by_identity: dict[InstrumentIdentity, tuple[int, UUID]],
    invalid_indices: set[int],
    issues: list[DataQualityIssue],
) -> None:
    previous_identity = first_identity_by_id.get(instrument_id)
    if previous_identity is not None and previous_identity[1] != identity:
        invalid_indices.update({previous_identity[0], index})
        issues.append(
            _issue(
                DataQualityIssueType.UNKNOWN_INSTRUMENT,
                "Instrument UUID is associated with different symbol/exchange facts.",
                symbol=identity[0],
                field_name="instrument_id",
            )
        )
    else:
        first_identity_by_id[instrument_id] = (index, identity)
    previous_id = first_id_by_identity.get(identity)
    if previous_id is not None and previous_id[1] != instrument_id:
        invalid_indices.update({previous_id[0], index})
        issues.append(
            _issue(
                DataQualityIssueType.UNKNOWN_INSTRUMENT,
                "Symbol/exchange is associated with different Instrument UUIDs.",
                symbol=identity[0],
                field_name="symbol/exchange",
            )
        )
    else:
        first_id_by_identity[identity] = (index, instrument_id)


class CorporateActionQualityValidator:
    """Detect duplicate, rebound, malformed, and inconsistent action facts."""

    def validate_actions(self, actions: Sequence[CorporateAction]) -> DataQualityReport:
        issues: list[DataQualityIssue] = []
        invalid_indices: set[int] = set()
        first_by_id: dict[UUID, tuple[int, CorporateAction]] = {}
        identity_by_id: dict[UUID, tuple[int, InstrumentIdentity]] = {}
        id_by_identity: dict[InstrumentIdentity, tuple[int, UUID]] = {}
        for index, action in enumerate(actions):
            previous = first_by_id.get(action.action_id)
            if previous is not None:
                invalid_indices.update({previous[0], index})
                message = (
                    "Corporate Action ID is rebound to different facts."
                    if previous[1] != action
                    else "Duplicate Corporate Action ID."
                )
                issues.append(
                    _issue(
                        DataQualityIssueType.DUPLICATE_DATA,
                        message,
                        symbol=action.symbol,
                        field_name="action_id",
                    )
                )
            else:
                first_by_id[action.action_id] = (index, action)
            _check_instrument_identity(
                index=index,
                instrument_id=action.instrument_id,
                identity=(action.symbol, action.exchange),
                first_identity_by_id=identity_by_id,
                first_id_by_identity=id_by_identity,
                invalid_indices=invalid_indices,
                issues=issues,
            )
            invalid = self._invalid_fields(action)
            if invalid is not None:
                invalid_indices.add(index)
                issues.append(
                    _issue(
                        invalid[0],
                        invalid[1],
                        symbol=action.symbol or None,
                        field_name=invalid[2],
                    )
                )
        return _report(len(actions), invalid_indices, issues)

    @staticmethod
    def _invalid_fields(
        action: CorporateAction,
    ) -> tuple[DataQualityIssueType, str, str] | None:
        if (
            not action.symbol.strip()
            or not action.exchange.strip()
            or not action.source.strip()
        ):
            return (
                DataQualityIssueType.UNKNOWN_INSTRUMENT,
                "Corporate Action identity and source must not be empty.",
                "identity/source",
            )
        for name, value in (
            ("announced_at", action.announced_at),
            ("effective_at", action.effective_at),
            ("created_at", action.created_at),
        ):
            if value is not None and not is_timezone_aware(value):
                return (
                    DataQualityIssueType.INVALID_TIMESTAMP,
                    "Corporate Action datetimes must be timezone-aware.",
                    name,
                )
        if action.action_type is CorporateActionType.CASH_DIVIDEND:
            if (
                action.cash_amount is None
                or action.cash_amount <= 0
                or action.currency is None
                or action.ratio_numerator is not None
                or action.ratio_denominator is not None
            ):
                return (
                    DataQualityIssueType.OUT_OF_RANGE,
                    "Cash dividend fields are invalid.",
                    "cash_amount/currency",
                )
            return None
        if action.cash_amount is not None or action.currency is not None:
            return (
                DataQualityIssueType.OUT_OF_RANGE,
                "Non-cash action must not contain cash fields.",
                "cash_amount/currency",
            )
        if action.action_type in {
            CorporateActionType.STOCK_DIVIDEND,
            CorporateActionType.SPLIT,
            CorporateActionType.REVERSE_SPLIT,
            CorporateActionType.RIGHTS_ISSUE,
        } and (
            action.ratio_numerator is None
            or action.ratio_numerator <= 0
            or action.ratio_denominator is None
            or action.ratio_denominator <= 0
        ):
            return (
                DataQualityIssueType.OUT_OF_RANGE,
                "Share-based action requires a positive explicit ratio.",
                "ratio",
            )
        return None


class AdjustmentFactorQualityValidator:
    """Validate cumulative factor identity, order, direction, and positivity."""

    def validate_factors(
        self, factors: Sequence[AdjustmentFactor]
    ) -> DataQualityReport:
        issues: list[DataQualityIssue] = []
        invalid_indices: set[int] = set()
        first_by_id: dict[UUID, tuple[int, AdjustmentFactor]] = {}
        first_by_key: dict[FactorNaturalKey, tuple[int, AdjustmentFactor]] = {}
        identity_by_id: dict[UUID, tuple[int, InstrumentIdentity]] = {}
        id_by_identity: dict[InstrumentIdentity, tuple[int, UUID]] = {}
        previous_date: dict[tuple[UUID, AdjustmentType], date] = {}
        for index, factor in enumerate(factors):
            previous = first_by_id.get(factor.factor_id)
            if previous is not None:
                invalid_indices.update({previous[0], index})
                message = (
                    "Adjustment Factor ID is rebound to different facts."
                    if previous[1] != factor
                    else "Duplicate Adjustment Factor ID."
                )
                issues.append(
                    _issue(
                        DataQualityIssueType.DUPLICATE_DATA,
                        message,
                        symbol=factor.symbol,
                        field_name="factor_id",
                    )
                )
            else:
                first_by_id[factor.factor_id] = (index, factor)
            natural_key = (
                factor.instrument_id,
                factor.effective_date,
                factor.adjustment_type,
            )
            previous_key = first_by_key.get(natural_key)
            if previous_key is not None:
                invalid_indices.update({previous_key[0], index})
                message = (
                    "Factor key has conflicting cumulative values."
                    if previous_key[1] != factor
                    else "Duplicate cumulative Factor key."
                )
                issues.append(
                    _issue(
                        DataQualityIssueType.DUPLICATE_DATA,
                        message,
                        symbol=factor.symbol,
                        field_name="instrument/effective_date/adjustment_type",
                    )
                )
            else:
                first_by_key[natural_key] = (index, factor)
            _check_instrument_identity(
                index=index,
                instrument_id=factor.instrument_id,
                identity=(factor.symbol, factor.exchange),
                first_identity_by_id=identity_by_id,
                first_id_by_identity=id_by_identity,
                invalid_indices=invalid_indices,
                issues=issues,
            )
            series = (factor.instrument_id, factor.adjustment_type)
            prior_date = previous_date.get(series)
            if prior_date is not None and factor.effective_date <= prior_date:
                invalid_indices.add(index)
                issues.append(
                    _issue(
                        DataQualityIssueType.NON_MONOTONIC_TIME,
                        "Factor effective dates are not strictly increasing "
                        "in input order.",
                        symbol=factor.symbol,
                        field_name="effective_date",
                    )
                )
            previous_date[series] = factor.effective_date
            if self._is_invalid(factor):
                invalid_indices.add(index)
                issues.append(
                    _issue(
                        DataQualityIssueType.INVALID_PRICE,
                        "Adjustment Factor fields are invalid.",
                        symbol=factor.symbol or None,
                        field_name="factor/source/adjustment_type",
                    )
                )
        return _report(len(factors), invalid_indices, issues)

    @staticmethod
    def _is_invalid(factor: AdjustmentFactor) -> bool:
        return (
            not factor.symbol.strip()
            or not factor.exchange.strip()
            or not factor.source.strip()
            or factor.factor <= 0
            or factor.adjustment_type is AdjustmentType.NONE
            or not is_timezone_aware(factor.created_at)
            or any(
                not isinstance(action_id, UUID)
                for action_id in factor.source_action_ids
            )
            or len(set(factor.source_action_ids)) != len(factor.source_action_ids)
        )
