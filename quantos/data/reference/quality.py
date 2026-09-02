"""Reference calendar quality validation without date or timezone guessing."""

from collections.abc import Sequence
from datetime import date, datetime
from uuid import UUID

from quantos.core.enums import DataQualityIssueType, DataQualitySeverity
from quantos.core.time import is_timezone_aware
from quantos.data.calendar import TradingSession
from quantos.data.contracts import normalize_exchange
from quantos.data.quality import (
    BarQualityValidator,
    DataQualityIssue,
    DataQualityReport,
)

SessionFacts = tuple[str, date, str, datetime, datetime]


class TradingCalendarQualityValidator:
    """Detect duplicate, conflicting, malformed, and overlapping sessions."""

    def validate_sessions(
        self,
        sessions: Sequence[TradingSession],
        *,
        expected_exchange: str | None = None,
    ) -> DataQualityReport:
        issues: list[DataQualityIssue] = []
        invalid_indices: set[int] = set()
        first_by_facts: dict[SessionFacts, int] = {}
        first_by_id: dict[UUID, tuple[int, SessionFacts]] = {}
        first_by_name: dict[
            tuple[str, date, str], tuple[int, tuple[datetime, datetime]]
        ] = {}
        groups: dict[tuple[str, date], list[tuple[int, TradingSession]]] = {}
        normalized_expected = (
            None if expected_exchange is None else normalize_exchange(expected_exchange)
        )

        for index, session in enumerate(sessions):
            aware = is_timezone_aware(session.open_time) and is_timezone_aware(
                session.close_time
            )
            valid_order = aware and session.open_time < session.close_time
            if not aware or not valid_order:
                invalid_indices.add(index)
                issues.append(
                    self._issue(
                        DataQualityIssueType.INVALID_TIMESTAMP,
                        "Trading session times must be aware and ordered.",
                        field_name="open_time/close_time",
                    )
                )
            if not session.exchange.strip() or (
                normalized_expected is not None
                and session.exchange != normalized_expected
            ):
                invalid_indices.add(index)
                issues.append(
                    self._issue(
                        DataQualityIssueType.UNKNOWN_INSTRUMENT,
                        "Trading session exchange is invalid or inconsistent.",
                        field_name="exchange",
                    )
                )

            facts: SessionFacts = (
                session.exchange,
                session.trading_date,
                session.session_name,
                session.open_time,
                session.close_time,
            )
            prior_facts_index = first_by_facts.get(facts)
            if prior_facts_index is not None:
                invalid_indices.update({prior_facts_index, index})
                issues.append(
                    self._issue(
                        DataQualityIssueType.DUPLICATE_DATA,
                        "Duplicate trading session facts.",
                    )
                )
            else:
                first_by_facts[facts] = index

            prior_id = first_by_id.get(session.session_id)
            if prior_id is not None:
                prior_index, prior_id_facts = prior_id
                invalid_indices.update({prior_index, index})
                message = (
                    "Trading session ID is rebound to different facts."
                    if prior_id_facts != facts
                    else "Duplicate trading session ID."
                )
                issues.append(
                    self._issue(
                        DataQualityIssueType.DUPLICATE_DATA,
                        message,
                        field_name="session_id",
                    )
                )
            else:
                first_by_id[session.session_id] = (index, facts)

            name_key = (
                session.exchange,
                session.trading_date,
                session.session_name,
            )
            times = (session.open_time, session.close_time)
            prior_name = first_by_name.get(name_key)
            if prior_name is not None and prior_name[1] != times:
                invalid_indices.update({prior_name[0], index})
                issues.append(
                    self._issue(
                        DataQualityIssueType.DUPLICATE_DATA,
                        "Named trading session has conflicting times.",
                        field_name="session_name",
                    )
                )
            else:
                first_by_name[name_key] = (index, times)

            if aware and valid_order:
                groups.setdefault((session.exchange, session.trading_date), []).append(
                    (index, session)
                )

        for group in groups.values():
            ordered = sorted(group, key=lambda item: item[1].open_time)
            prior_index, prior = ordered[0]
            for index, session in ordered[1:]:
                if session.open_time < prior.close_time:
                    invalid_indices.update({prior_index, index})
                    issues.append(
                        self._issue(
                            DataQualityIssueType.OVERLAPPING_SESSION,
                            "Trading sessions overlap for one trading date.",
                        )
                    )
                if session.close_time > prior.close_time:
                    prior_index, prior = index, session

        return BarQualityValidator._report(len(sessions), invalid_indices, issues)

    @staticmethod
    def _issue(
        issue_type: DataQualityIssueType,
        message: str,
        *,
        field_name: str | None = None,
    ) -> DataQualityIssue:
        return DataQualityIssue(
            issue_type=issue_type,
            severity=DataQualitySeverity.ERROR,
            message=message,
            field_name=field_name,
        )
