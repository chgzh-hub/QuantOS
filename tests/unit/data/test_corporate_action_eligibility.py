"""M1-09 economic real-market eligibility tests."""

from datetime import date

from quantos.core.enums import (
    AdjustmentType,
    CorporateActionAccountingMode,
    CorporateActionType,
)
from quantos.core.models import CorporateAction
from quantos.data.real_market import (
    RealMarketResearchEligibilityGate,
    RealMarketResearchEligibilityReport,
    RealMarketResearchEligibilityStatus,
)
from tests.unit.data.test_real_market_qualification import (
    action,
    complete_coverage,
    safety,
)


def evaluate(
    *,
    action_component_hash: str | None,
    accounting_version: int | None = 1,
    actions: tuple[CorporateAction, ...] | None = None,
    adjustment: AdjustmentType = AdjustmentType.NONE,
) -> RealMarketResearchEligibilityReport:
    selected = actions or (
        action(CorporateActionType.CASH_DIVIDEND, date(2022, 3, 18)),
    )
    report = safety(selected)
    return RealMarketResearchEligibilityGate.evaluate(
        coverage=complete_coverage(),
        safety=report,
        snapshot_hash="b" * 64,
        calendar_valid=True,
        snapshot_valid=True,
        adjustment=adjustment,
        corporate_action_accounting=(
            CorporateActionAccountingMode.EXPLICIT_RAW_ACTIONS
        ),
        corporate_action_accounting_version=accounting_version,
        action_component_hash=action_component_hash,
    )


ECONOMIC_ELIGIBLE = (
    RealMarketResearchEligibilityStatus.ELIGIBLE_FOR_ECONOMIC_BACKTEST_RESEARCH
)


def test_supported_actions_with_matching_provenance_are_economically_eligible() -> None:
    report = evaluate(action_component_hash="a" * 64)

    assert report.status is ECONOMIC_ELIGIBLE
    assert report.corporate_action_accounting_version == 1
    assert report.action_component_hash == "a" * 64


def test_missing_or_wrong_action_provenance_fails_closed() -> None:
    missing = evaluate(action_component_hash=None)
    wrong = evaluate(action_component_hash="c" * 64)
    wrong_version = evaluate(action_component_hash="a" * 64, accounting_version=2)

    assert {
        missing.status,
        wrong.status,
        wrong_version.status,
    } == {RealMarketResearchEligibilityStatus.BLOCKED_REFERENCE_DATA}
    assert (
        len(
            {
                missing.eligibility_hash,
                wrong.eligibility_hash,
                wrong_version.eligibility_hash,
            }
        )
        == 3
    )


def test_supported_split_and_reverse_split_are_economically_eligible() -> None:
    for action_type in (
        CorporateActionType.SPLIT,
        CorporateActionType.REVERSE_SPLIT,
    ):
        report = evaluate(
            action_component_hash="a" * 64,
            actions=(action(action_type, date(2023, 6, 15)),),
        )
        assert report.status is ECONOMIC_ELIGIBLE


def test_unsupported_action_is_blocked_for_economic_research() -> None:
    report = evaluate(
        action_component_hash="a" * 64,
        actions=(action(CorporateActionType.STOCK_DIVIDEND, date(2023, 6, 15)),),
    )

    assert (
        report.status is RealMarketResearchEligibilityStatus.BLOCKED_CORPORATE_ACTIONS
    )


def test_adjusted_snapshot_is_blocked_for_explicit_raw_accounting() -> None:
    report = evaluate(
        action_component_hash="a" * 64,
        adjustment=AdjustmentType.FORWARD,
    )

    assert report.status is RealMarketResearchEligibilityStatus.BLOCKED_UNKNOWN
    assert "raw/NONE" in report.reason
