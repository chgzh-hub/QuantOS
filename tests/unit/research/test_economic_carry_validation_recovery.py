"""Synthetic governance tests for M1-45R failed Validation recovery."""

from __future__ import annotations

from pathlib import Path

import pytest

from quantos.research.economic_carry_validation_recovery_artifacts import (
    EconomicCarryValidationRecoveryStore,
)
from quantos.research.economic_carry_validation_recovery_models import (
    ORIGINAL_AUTHORIZATION_HASH,
    ORIGINAL_CONSUMPTION_HASH,
    EconomicCarryValidationExposureAudit,
    EconomicCarryValidationFailedAttempt,
    EconomicCarryValidationRecoveryDecision,
    ExposureAuditFinding,
    ExposureStatus,
    actual_exposure_findings,
    classify_exposure,
    logical_observation_classification,
    replacement_eligibility,
)
from quantos.research.exceptions import ResearchProtocolError


def findings(default: ExposureStatus = "NO") -> tuple[ExposureAuditFinding, ...]:
    return tuple(
        ExposureAuditFinding(
            ordinal=index,
            subject=f"finding-{index}",
            status=default,
            evidence="synthetic evidence",
        )
        for index in range(1, 26)
    )


def replace_status(
    values: tuple[ExposureAuditFinding, ...], ordinal: int, status: ExposureStatus
) -> tuple[ExposureAuditFinding, ...]:
    return tuple(
        item.model_copy(update={"status": status}) if item.ordinal == ordinal else item
        for item in values
    )


def artifacts() -> tuple[
    EconomicCarryValidationFailedAttempt,
    EconomicCarryValidationExposureAudit,
    EconomicCarryValidationRecoveryDecision,
]:
    failed = EconomicCarryValidationFailedAttempt.create()
    audit = EconomicCarryValidationExposureAudit.create(failed)
    decision = EconomicCarryValidationRecoveryDecision.create(failed, audit)
    return failed, audit, decision


def test_original_authorization_remains_consumed_failed_attempt() -> None:
    failed, _, decision = artifacts()
    assert failed.authorization_hash == ORIGINAL_AUTHORIZATION_HASH
    assert failed.consumption_hash == ORIGINAL_CONSUMPTION_HASH
    assert failed.authorization_final_state == "CONSUMED_FAILED_ATTEMPT"
    assert decision.original_authorization_reusable is False


def test_failed_attempt_records_absent_downstream_evidence() -> None:
    failed, _, _ = artifacts()
    assert failed.evaluation_exists is False
    assert failed.observation_exists is False
    assert failed.replay_exists is False
    assert failed.backtest_db_delta == 0
    assert failed.metrics_db_delta == 0


def test_actual_exposure_audit_has_all_25_findings() -> None:
    actual = actual_exposure_findings()
    assert tuple(item.ordinal for item in actual) == tuple(range(1, 26))
    assert classify_exposure(actual) == "RESULT_BEARING_VALIDATION_EXPOSURE_OCCURRED"


def test_case_one_permits_one_replacement_after_repair() -> None:
    exposure = classify_exposure(findings())
    assert exposure == "NO_RESULT_BEARING_VALIDATION_EXPOSURE"
    assert (
        replacement_eligibility(exposure, "SCIENTIFIC_PROTOCOL_UNCHANGED")
        == "ELIGIBLE_FOR_ONE_REPLACEMENT_AUTHORIZATION_AFTER_ENGINEERING_REPAIR"
    )


def test_case_two_blocks_clean_retry() -> None:
    exposure = classify_exposure(replace_status(findings(), 4, "YES"))
    assert exposure == "RESULT_BEARING_VALIDATION_EXPOSURE_OCCURRED"
    assert (
        replacement_eligibility(exposure, "SCIENTIFIC_PROTOCOL_UNCHANGED")
        == "NOT_ELIGIBLE_FOR_CLEAN_RETRY_ON_SAME_VALIDATION_DATASET"
    )


def test_case_three_is_fail_closed_and_blocks_retry() -> None:
    exposure = classify_exposure(replace_status(findings(), 15, "UNKNOWN"))
    assert exposure == "VALIDATION_EXPOSURE_STATUS_UNCERTAIN"
    assert (
        replacement_eligibility(exposure, "SCIENTIFIC_PROTOCOL_UNCHANGED")
        == "NOT_ELIGIBLE_FOR_CLEAN_RETRY_ON_SAME_VALIDATION_DATASET"
    )


def test_changed_scientific_protocol_blocks_even_case_one() -> None:
    assert (
        replacement_eligibility(
            "NO_RESULT_BEARING_VALIDATION_EXPOSURE", "SCIENTIFIC_PROTOCOL_CHANGED"
        )
        == "NOT_ELIGIBLE_FOR_CLEAN_RETRY_ON_SAME_VALIDATION_DATASET"
    )


def test_persistence_and_database_are_not_observation_proxies() -> None:
    _, audit, _ = artifacts()
    assert audit.persistence_not_observation_rule.startswith("NO_IMMUTABLE")
    assert audit.database_not_observation_rule.startswith("ZERO_DATABASE")
    assert (
        audit.exposure_classification == "RESULT_BEARING_VALIDATION_EXPOSURE_OCCURRED"
    )


def test_case_two_logical_observation_has_no_valid_conclusion() -> None:
    assert (
        logical_observation_classification(
            "RESULT_BEARING_VALIDATION_EXPOSURE_OCCURRED"
        )
        == "FORMAL_VALIDATION_DATA_EXPOSED_WITHOUT_VALID_CONCLUSION"
    )


def test_recovery_decision_preserves_scientific_protocol() -> None:
    _, _, decision = artifacts()
    assert decision.scientific_protocol_integrity == "SCIENTIFIC_PROTOCOL_UNCHANGED"
    assert "candidate_set={0,1}" in decision.unchanged_dimensions
    assert "grace2_no_rescue=true" in decision.unchanged_dimensions
    assert decision.research_conclusion == "NONE"


def test_actual_case_creates_no_recovery_amendment_or_replacement() -> None:
    _, _, decision = artifacts()
    assert decision.recovery_amendment == "NONE_NOT_ELIGIBLE"
    assert decision.replacement_authorization_allowed is False
    assert decision.max_replacement_authorizations == 0


def test_grace_two_2027_and_all_execution_deltas_remain_zero() -> None:
    _, _, decision = artifacts()
    assert decision.grace_2_accesses == 0
    assert decision.backtests == 0
    assert decision.metrics == 0
    assert decision.replay_runs == 0
    assert decision.provider_calls == 0
    assert decision.year_2027_state == "NOT_FETCHED / NOT_OBSERVED"
    assert decision.year_2027_accesses == 0


def test_artifacts_are_deterministic() -> None:
    first = artifacts()
    second = artifacts()
    assert first == second
    assert first[0].failed_attempt_hash == second[0].failed_attempt_hash
    assert first[1].exposure_audit_hash == second[1].exposure_audit_hash
    assert first[2].recovery_decision_hash == second[2].recovery_decision_hash


def test_append_only_store_reload_and_no_amendment(tmp_path: Path) -> None:
    failed, audit, decision = artifacts()
    store = EconomicCarryValidationRecoveryStore(tmp_path)
    store.write_failed_attempt(failed)
    store.write_exposure_audit(audit)
    store.write_recovery_decision(decision)
    assert store.is_complete()
    assert store.load_failed_attempt() == failed
    assert store.load_exposure_audit() == audit
    assert store.load_recovery_decision() == decision
    assert not store.recovery_amendment_path.exists()


def test_tamper_and_identity_conflict_are_rejected(tmp_path: Path) -> None:
    failed, audit, _ = artifacts()
    store = EconomicCarryValidationRecoveryStore(tmp_path)
    store.write_failed_attempt(failed)
    store.write_exposure_audit(audit)
    payload = store.exposure_audit_path.read_text().replace(
        "RESULT_BEARING_VALIDATION_EXPOSURE_OCCURRED",
        "VALIDATION_EXPOSURE_STATUS_UNCERTAIN",
    )
    store.exposure_audit_path.write_text(payload)
    with pytest.raises(ResearchProtocolError):
        store.load_exposure_audit()
    with pytest.raises(ResearchProtocolError):
        store.write_exposure_audit(audit)
