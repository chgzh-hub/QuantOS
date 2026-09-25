"""Synthetic tests for M2-05R exposure and recovery governance."""

from __future__ import annotations

from pathlib import Path

import pytest

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.strategy_assembly_development_failure_artifacts import (
    StrategyAssemblyDevelopmentFailureStore,
)
from quantos.research.strategy_assembly_development_failure_models import (
    CODE_PROVENANCE_HASH,
    STRATEGY_VERSION_ID,
    ExposureFinding,
    ExposureStatus,
    StrategyAssemblyDevelopmentExposureAudit,
    StrategyAssemblyDevelopmentFailedAttempt,
    StrategyAssemblyDevelopmentRecoveryDecision,
    actual_exposure_findings,
    actual_matrix_exposure,
    classify_exposure,
    recovery_eligibility,
)


def findings(
    *, result_status: ExposureStatus = "NO"
) -> tuple[ExposureFinding, ...]:
    values: list[ExposureFinding] = []
    for ordinal in range(1, 18):
        status: ExposureStatus
        if ordinal <= 9:
            status = "YES"
        elif 10 <= ordinal <= 13:
            status = result_status
        else:
            status = "NO"
        values.append(
            ExposureFinding(
                ordinal=ordinal,
                subject=f"finding-{ordinal}",
                status=status,
                evidence="synthetic evidence",
            )
        )
    return tuple(values)


def artifacts() -> tuple[
    StrategyAssemblyDevelopmentFailedAttempt,
    StrategyAssemblyDevelopmentExposureAudit,
    StrategyAssemblyDevelopmentRecoveryDecision,
]:
    failed = StrategyAssemblyDevelopmentFailedAttempt.create()
    audit = StrategyAssemblyDevelopmentExposureAudit.create(failed)
    decision = StrategyAssemblyDevelopmentRecoveryDecision.create(failed, audit)
    return failed, audit, decision


def test_case_one_is_potentially_recoverable_only_when_protocol_unchanged() -> None:
    exposure = classify_exposure(findings())
    assert exposure == "STATE_PATH_EXPOSURE_ONLY"
    assert (
        recovery_eligibility(exposure, "SCIENTIFIC_PROTOCOL_UNCHANGED")
        == "POTENTIALLY_ELIGIBLE_FOR_CONTROLLED_RECOVERY"
    )
    assert (
        recovery_eligibility(
            exposure, "SCIENTIFIC_PROTOCOL_CHANGE_STATUS_UNDETERMINED"
        )
        == "NOT_ELIGIBLE_FOR_CLEAN_RETRY"
    )


def test_case_two_blocks_clean_retry_on_same_development_dataset() -> None:
    exposure = classify_exposure(findings(result_status="YES"))
    assert exposure == "RESULT_BEARING_ASSEMBLY_DEVELOPMENT_EXPOSURE"
    assert (
        recovery_eligibility(exposure, "SCIENTIFIC_PROTOCOL_UNCHANGED")
        == "NOT_ELIGIBLE_FOR_CLEAN_RETRY_ON_SAME_DEVELOPMENT_DATASET"
    )


def test_case_three_is_fail_closed_and_blocks_clean_retry() -> None:
    exposure = classify_exposure(findings(result_status="UNKNOWN"))
    assert exposure == "ASSEMBLY_DEVELOPMENT_EXPOSURE_UNCERTAIN"
    assert (
        recovery_eligibility(
            exposure, "SCIENTIFIC_PROTOCOL_CHANGE_STATUS_UNDETERMINED"
        )
        == "NOT_ELIGIBLE_FOR_CLEAN_RETRY"
    )


def test_actual_matrix_preserves_all_per_configuration_states() -> None:
    matrix = actual_matrix_exposure()
    assert len(matrix) == 15
    assert tuple((item.instrument, item.configuration) for item in matrix) == tuple(
        (instrument, configuration)
        for instrument in ("SPY", "QQQ", "IWM")
        for configuration in ("C0", "C1", "C2", "C3", "C4")
    )
    assert all(item.state == "UNKNOWN" for item in matrix)
    assert all(item.proven_minimum == "STATE_PATH_COMPUTED" for item in matrix)


def test_actual_exposure_proves_paths_but_not_result_boundary() -> None:
    actual = actual_exposure_findings()
    by_ordinal = {item.ordinal: item.status for item in actual}
    assert all(by_ordinal[index] == "YES" for index in range(1, 10))
    assert all(by_ordinal[index] == "UNKNOWN" for index in range(10, 15))
    assert by_ordinal[15] == "YES"
    assert by_ordinal[16] == "UNKNOWN"
    assert by_ordinal[17] == "UNKNOWN"
    assert classify_exposure(actual) == "ASSEMBLY_DEVELOPMENT_EXPOSURE_UNCERTAIN"


def test_no_database_and_no_evaluation_are_not_observation_proxies() -> None:
    _, audit, _ = artifacts()
    assert audit.no_db_persistence_rule.startswith("NO_DB_PERSISTENCE")
    assert audit.no_evaluation_rule.startswith("NO_EVALUATION_ARTIFACT")
    assert audit.logical_observation_state == "ASSEMBLY_DEVELOPMENT_ATTEMPT_EXPOSED"


def test_root_cause_records_historical_precision_limit_without_guessing() -> None:
    failed, _, _ = artifacts()
    root = failed.root_cause
    assert root.exception_type == "TypeError"
    assert root.exact_message is None
    assert root.exact_source_file is None
    assert root.exact_line is None
    assert root.exact_function is None
    assert root.exact_operand_types is None
    assert root.failure_stack_identity is None
    assert root.failure_stage == "UNKNOWN"


def test_failed_attempt_and_strategy_version_provenance_are_preserved() -> None:
    failed, _, decision = artifacts()
    assert failed.code_provenance_hash == CODE_PROVENANCE_HASH
    assert failed.strategy_version_id == STRATEGY_VERSION_ID
    assert failed.strategy_version_status == "TESTING"
    assert failed.strategy_version_provenance == "FAILED_DEVELOPMENT_ATTEMPT_PROVENANCE"
    assert decision.strategy_version_status_unchanged is True
    assert decision.strategy_version_provenance == failed.strategy_version_provenance


def test_actual_case_creates_no_recovery_eligibility_or_authorization() -> None:
    _, _, decision = artifacts()
    assert decision.recovery_eligibility == "NOT_ELIGIBLE_FOR_CLEAN_RETRY"
    assert decision.recovery_eligibility_artifact == "NONE"
    assert decision.controlled_recovery_authorized is False
    assert decision.execution_authorization_created is False


def test_validation_2027_h3_h5_and_parameters_remain_protected() -> None:
    _, audit, decision = artifacts()
    assert audit.zero_execution.validation_strategy_runs == 0
    assert decision.validation_strategy_runs == 0
    assert decision.validation_performance_accesses == 0
    assert decision.year_2027_state == "NOT_FETCHED / NOT_OBSERVED"
    assert decision.year_2027_accesses == 0
    assert decision.h3_accesses == 0
    assert decision.h5_accesses == 0
    assert decision.parameter_changes == 0
    assert decision.architecture_reorders == 0
    assert decision.redundancy_threshold_changes == 0


def test_zero_execution_audit_is_complete() -> None:
    _, audit, _ = artifacts()
    assert audit.zero_execution.model_dump() == {
        "strategy_runs": 0,
        "backtests": 0,
        "metrics": 0,
        "replay_runs": 0,
        "provider_calls": 0,
        "snapshot_delta": 0,
        "production_side_effects": 0,
        "approval_delta": 0,
        "validation_strategy_runs": 0,
        "future_2027_accesses": 0,
    }


def test_artifacts_are_deterministic() -> None:
    first = artifacts()
    second = artifacts()
    assert first == second
    assert first[0].failed_attempt_hash == second[0].failed_attempt_hash
    assert first[1].exposure_audit_hash == second[1].exposure_audit_hash
    assert first[2].recovery_decision_hash == second[2].recovery_decision_hash


def test_append_only_store_reloads_without_eligibility_artifact(
    tmp_path: Path,
) -> None:
    failed, audit, decision = artifacts()
    store = StrategyAssemblyDevelopmentFailureStore(tmp_path)
    store.write_failed_attempt(failed)
    store.write_exposure_audit(audit)
    store.write_recovery_decision(decision)
    assert store.is_complete()
    assert store.load_failed_attempt() == failed
    assert store.load_exposure_audit() == audit
    assert store.load_recovery_decision() == decision
    assert not store.recovery_eligibility_path.exists()


def test_tamper_and_identity_conflict_are_rejected(tmp_path: Path) -> None:
    failed, audit, _ = artifacts()
    store = StrategyAssemblyDevelopmentFailureStore(tmp_path)
    store.write_failed_attempt(failed)
    store.write_exposure_audit(audit)
    payload = store.exposure_audit_path.read_text().replace(
        "ASSEMBLY_DEVELOPMENT_EXPOSURE_UNCERTAIN",
        "STATE_PATH_EXPOSURE_ONLY",
    )
    store.exposure_audit_path.write_text(payload)
    with pytest.raises(ResearchProtocolError):
        store.load_exposure_audit()
    with pytest.raises(ResearchProtocolError):
        store.write_exposure_audit(audit)
