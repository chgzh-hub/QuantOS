"""Deterministic M1-45R governance for the failed Validation attempt."""

from __future__ import annotations

import hashlib
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import GitCommitHex, Sha256Hex
from quantos.data.snapshot.hashing import canonical_json_bytes

FAILED_ATTEMPT_VERSION: Literal[1] = 1
EXPOSURE_AUDIT_VERSION: Literal[1] = 1
RECOVERY_DECISION_VERSION: Literal[1] = 1
FAILED_ATTEMPT_NAMESPACE = UUID("d8e9e27b-a7be-5474-a384-3d16c7eb8185")
EXPOSURE_AUDIT_NAMESPACE = UUID("22a03269-b4ae-542c-92da-d6b4b50f9a75")
RECOVERY_DECISION_NAMESPACE = UUID("25761591-799c-56d5-82c2-2f1568f1794b")

ORIGINAL_PROTOCOL_HASH = (
    "359e8cff56269deb6027215c7bb4312c2c152cca77fd0665868fe1ae087a68c0"
)
ORIGINAL_SEAL_HASH = "07230c0a37a06b2d6dd6b44c6ae30dffdedc8b274484e59fb0e6d0527949dbea"
ORIGINAL_CODE_PROVENANCE_HASH = (
    "225f3951c0f072bc5120bc70ae6e46c8b3343770c18f33db8a4f33753123ad4b"
)
ORIGINAL_AUTHORIZATION_HASH = (
    "0c579833cd583957a682c8cee07e41052fc6eced712898618f780bda40701dac"
)
ORIGINAL_CONSUMPTION_HASH = (
    "d236fc5ea471ff36ace4c75236c4637c3434b6edc8c87ba899b3d372648a9567"
)
ORIGINAL_GIT_HEAD = "b1e90f4daa17ed9ecd6636c0668f3ac610af709c"
ORIGINAL_WORKSPACE_DIFF_IDENTITY = (
    "fefc69478cd46a9e61a9cac0b85068ba92d74e397119a43b0a098dfdc174a8a4"
)

ExposureStatus = Literal["YES", "NO", "UNKNOWN"]
ExposureClassification = Literal[
    "NO_RESULT_BEARING_VALIDATION_EXPOSURE",
    "RESULT_BEARING_VALIDATION_EXPOSURE_OCCURRED",
    "VALIDATION_EXPOSURE_STATUS_UNCERTAIN",
]
ScientificProtocolIntegrity = Literal[
    "SCIENTIFIC_PROTOCOL_UNCHANGED", "SCIENTIFIC_PROTOCOL_CHANGED"
]
RecoveryEligibility = Literal[
    "ELIGIBLE_FOR_ONE_REPLACEMENT_AUTHORIZATION_AFTER_ENGINEERING_REPAIR",
    "NOT_ELIGIBLE_FOR_CLEAN_RETRY_ON_SAME_VALIDATION_DATASET",
]
_RecoveryModel = TypeVar("_RecoveryModel", bound=DomainModel)


class WorkspaceFileIdentity(DomainModel):
    path: str = Field(min_length=1)
    sha256: Sha256Hex


ORIGINAL_WORKSPACE_FILES = (
    WorkspaceFileIdentity(
        path="quantos/research/economic_carry_validation_execution_models.py",
        sha256="80bf89f5a8862fac3d69334d4835ff9bd7a8ec8fdbe14055a626aee014f7bbb0",
    ),
    WorkspaceFileIdentity(
        path="quantos/research/economic_carry_validation_execution_artifacts.py",
        sha256="9440b50f5fbe9efeac02dc3297509c27da44274f1ee12985ed9cae1fcaef1481",
    ),
    WorkspaceFileIdentity(
        path="scripts/execute_economic_carry_validation.py",
        sha256="13cedea4517634340f12e174574f79fbfbd959756a554a1082d6b3c407f4c8d8",
    ),
    WorkspaceFileIdentity(
        path="tests/unit/research/test_economic_carry_validation_execution.py",
        sha256="de214567b717f8d0b2861fc6826782ed9666fd35754ee91470b74b30038525ee",
    ),
)


class EconomicCarryValidationFailedAttempt(DomainModel):
    failed_attempt_version: Literal[1] = FAILED_ATTEMPT_VERSION
    failed_attempt_id: UUID
    protocol_hash: Sha256Hex
    seal_hash: Sha256Hex
    original_code_provenance_hash: Sha256Hex
    authorization_hash: Sha256Hex
    consumption_hash: Sha256Hex
    authorization_final_state: Literal["CONSUMED_FAILED_ATTEMPT"]
    failure_stage: Literal["POST_FORMAL_MATRIX_PRE_EVALUATION_CA_BLIND_AUDIT"]
    failure_class: Literal[
        "AUTHORIZED_VALIDATION_ATTEMPT_FAILED_CLOSED_BEFORE_EVALUATION"
    ]
    mismatch_source: Literal[
        "DEVELOPMENT_ACCOUNTING_SEQUENCE_IMPORTED_INTO_VALIDATION_AUDIT"
    ]
    development_sequence: tuple[str, ...]
    validation_sequence: tuple[str, ...]
    evaluation_exists: Literal[False]
    observation_exists: Literal[False]
    replay_exists: Literal[False]
    backtest_db_delta: Literal[0]
    metrics_db_delta: Literal[0]
    artifact_metadata_db_delta: Literal[0]
    provider_calls: Literal[0]
    market_data_mutation: Literal[0]
    snapshot_delta: Literal[0]
    strategy_version_delta: Literal[0]
    approval_delta: Literal[0]
    production_side_effects: Literal[0]
    initial_git_head: GitCommitHex
    workspace_state: Literal["FOUR_UNTRACKED_M1_45_FILES_PRESERVED"]
    workspace_files: tuple[
        WorkspaceFileIdentity,
        WorkspaceFileIdentity,
        WorkspaceFileIdentity,
        WorkspaceFileIdentity,
    ]
    workspace_diff_identity: Sha256Hex
    original_artifacts_immutable: Literal[True]
    failed_attempt_hash: Sha256Hex

    @classmethod
    def create(cls) -> EconomicCarryValidationFailedAttempt:
        values: dict[str, object] = {
            "protocol_hash": ORIGINAL_PROTOCOL_HASH,
            "seal_hash": ORIGINAL_SEAL_HASH,
            "original_code_provenance_hash": ORIGINAL_CODE_PROVENANCE_HASH,
            "authorization_hash": ORIGINAL_AUTHORIZATION_HASH,
            "consumption_hash": ORIGINAL_CONSUMPTION_HASH,
            "authorization_final_state": "CONSUMED_FAILED_ATTEMPT",
            "failure_stage": "POST_FORMAL_MATRIX_PRE_EVALUATION_CA_BLIND_AUDIT",
            "failure_class": (
                "AUTHORIZED_VALIDATION_ATTEMPT_FAILED_CLOSED_BEFORE_EVALUATION"
            ),
            "mismatch_source": (
                "DEVELOPMENT_ACCOUNTING_SEQUENCE_IMPORTED_INTO_VALIDATION_AUDIT"
            ),
            "development_sequence": (
                "market_data",
                "strategy_path",
                "target_and_execution",
                "frozen_position_history",
                "corporate_action_accounting_v1",
                "entitlement_metrics",
            ),
            "validation_sequence": (
                "market_data",
                "strategy_path",
                "execution",
                "frozen_position_history",
                "corporate_action_accounting_v1",
                "entitlement_metrics",
            ),
            "evaluation_exists": False,
            "observation_exists": False,
            "replay_exists": False,
            "backtest_db_delta": 0,
            "metrics_db_delta": 0,
            "artifact_metadata_db_delta": 0,
            "provider_calls": 0,
            "market_data_mutation": 0,
            "snapshot_delta": 0,
            "strategy_version_delta": 0,
            "approval_delta": 0,
            "production_side_effects": 0,
            "initial_git_head": ORIGINAL_GIT_HEAD,
            "workspace_state": "FOUR_UNTRACKED_M1_45_FILES_PRESERVED",
            "workspace_files": ORIGINAL_WORKSPACE_FILES,
            "workspace_diff_identity": ORIGINAL_WORKSPACE_DIFF_IDENTITY,
            "original_artifacts_immutable": True,
        }
        return _finalize(cls, values, "failed_attempt")

    @model_validator(mode="after")
    def validate_failed_attempt(self) -> Self:
        expected = compute_failed_attempt_hash(self)
        if (
            self.protocol_hash != ORIGINAL_PROTOCOL_HASH
            or self.seal_hash != ORIGINAL_SEAL_HASH
            or self.original_code_provenance_hash != ORIGINAL_CODE_PROVENANCE_HASH
            or self.authorization_hash != ORIGINAL_AUTHORIZATION_HASH
            or self.consumption_hash != ORIGINAL_CONSUMPTION_HASH
            or self.initial_git_head != ORIGINAL_GIT_HEAD
            or self.workspace_files != ORIGINAL_WORKSPACE_FILES
            or self.workspace_diff_identity != ORIGINAL_WORKSPACE_DIFF_IDENTITY
            or self.failed_attempt_hash != expected
            or self.failed_attempt_id
            != uuid5(FAILED_ATTEMPT_NAMESPACE, self.failed_attempt_hash)
        ):
            raise ValueError("Failed Validation attempt identity changed.")
        return self


class ExposureAuditFinding(DomainModel):
    ordinal: int = Field(ge=1, le=25)
    subject: str = Field(min_length=1)
    status: ExposureStatus
    evidence: str = Field(min_length=1)


RESULT_BEARING_ORDINALS = frozenset(range(4, 17))
OBSERVABILITY_ORDINALS = frozenset(range(17, 23))


def classify_exposure(
    findings: tuple[ExposureAuditFinding, ...],
) -> ExposureClassification:
    by_ordinal = {item.ordinal: item.status for item in findings}
    if set(by_ordinal) != set(range(1, 26)):
        raise ValueError("Exposure audit requires all 25 unique findings.")
    if any(by_ordinal[index] == "YES" for index in RESULT_BEARING_ORDINALS):
        return "RESULT_BEARING_VALIDATION_EXPOSURE_OCCURRED"
    proof_scope = RESULT_BEARING_ORDINALS | OBSERVABILITY_ORDINALS
    if all(by_ordinal[index] == "NO" for index in proof_scope):
        return "NO_RESULT_BEARING_VALIDATION_EXPOSURE"
    return "VALIDATION_EXPOSURE_STATUS_UNCERTAIN"


class EconomicCarryValidationExposureAudit(DomainModel):
    exposure_audit_version: Literal[1] = EXPOSURE_AUDIT_VERSION
    exposure_audit_id: UUID
    failed_attempt_hash: Sha256Hex
    findings: tuple[ExposureAuditFinding, ...] = Field(min_length=25, max_length=25)
    exposure_classification: ExposureClassification
    result_bearing_reasons: tuple[str, ...] = Field(min_length=1)
    agent_read_actual_result_values: Literal[False]
    stdout_result_values: Literal[False]
    stderr_result_values: Literal[False]
    logs_result_values: Literal[False]
    temporary_result_artifacts: Literal[False]
    db_write_or_rollback: Literal[False]
    persistence_not_observation_rule: Literal[
        "NO_IMMUTABLE_EVALUATION_DOES_NOT_IMPLY_NO_DATA_OBSERVATION"
    ]
    database_not_observation_rule: Literal[
        "ZERO_DATABASE_DELTA_DOES_NOT_IMPLY_NO_RESULT_BEARING_COMPUTATION"
    ]
    deterministic_program_flow_verified: Literal[True]
    exposure_audit_hash: Sha256Hex

    @classmethod
    def create(
        cls, failed_attempt: EconomicCarryValidationFailedAttempt
    ) -> EconomicCarryValidationExposureAudit:
        findings = actual_exposure_findings()
        values: dict[str, object] = {
            "failed_attempt_hash": failed_attempt.failed_attempt_hash,
            "findings": findings,
            "exposure_classification": classify_exposure(findings),
            "result_bearing_reasons": (
                "VALIDATION_BARS_LOADED_AND_SMA_COMPUTED",
                "GRACE0_AND_GRACE1_STRATEGY_PATHS_GENERATED",
                "EXECUTION_AND_POSITION_HISTORY_GENERATED",
                "CORPORATE_ACTION_ACCOUNTING_AND_ENTITLEMENT_COMPUTED",
                "PERFORMANCE_RESULT_AND_METRICS_OBJECTS_COMPUTED_IN_MEMORY",
            ),
            "agent_read_actual_result_values": False,
            "stdout_result_values": False,
            "stderr_result_values": False,
            "logs_result_values": False,
            "temporary_result_artifacts": False,
            "db_write_or_rollback": False,
            "persistence_not_observation_rule": (
                "NO_IMMUTABLE_EVALUATION_DOES_NOT_IMPLY_NO_DATA_OBSERVATION"
            ),
            "database_not_observation_rule": (
                "ZERO_DATABASE_DELTA_DOES_NOT_IMPLY_NO_RESULT_BEARING_COMPUTATION"
            ),
            "deterministic_program_flow_verified": True,
        }
        return _finalize(cls, values, "exposure_audit")

    @model_validator(mode="after")
    def validate_exposure_audit(self) -> Self:
        expected = compute_exposure_audit_hash(self)
        if (
            self.exposure_classification != classify_exposure(self.findings)
            or self.exposure_classification
            != "RESULT_BEARING_VALIDATION_EXPOSURE_OCCURRED"
            or self.exposure_audit_hash != expected
            or self.exposure_audit_id
            != uuid5(EXPOSURE_AUDIT_NAMESPACE, self.exposure_audit_hash)
        ):
            raise ValueError("Failed Validation exposure audit changed.")
        return self


def actual_exposure_findings() -> tuple[ExposureAuditFinding, ...]:
    raw = (
        (
            1,
            "validation_parquet_bars_opened",
            "YES",
            "snapshot require_valid then data-feed prepare",
        ),
        (
            2,
            "validation_bars_loaded_into_runtime",
            "YES",
            "three regime streams prepared before matrix",
        ),
        (
            3,
            "sma_computed_on_validation_data",
            "YES",
            "visible SMA5 loop precedes strategy matrix",
        ),
        (
            4,
            "grace0_strategy_path_generated",
            "YES",
            "candidate 0 exists for all three instruments",
        ),
        (
            5,
            "grace1_strategy_path_generated",
            "YES",
            "candidate 1 exists for all three instruments",
        ),
        (
            6,
            "execution_and_position_history_generated",
            "YES",
            "governed execution completes before run facts",
        ),
        (
            7,
            "corporate_action_accounting_executed",
            "YES",
            "execution result verifies accounting version 1",
        ),
        (
            8,
            "entitlement_event_count_computed",
            "YES",
            "_entitlement runs before StrategyRunFacts return",
        ),
        (9, "entitled_quantity_computed", "YES", "_entitlement sums quantity_before"),
        (
            10,
            "dividend_income_computed",
            "YES",
            "_entitlement reconciles result dividend income",
        ),
        (
            11,
            "performance_metrics_computed",
            "YES",
            "_metrics and _economic run before return",
        ),
        (
            12,
            "spy_results_computed",
            "YES",
            "ordered matrix completed before _build_evaluation",
        ),
        (
            13,
            "qqq_results_computed",
            "YES",
            "ordered matrix completed before _build_evaluation",
        ),
        (
            14,
            "iwm_results_computed",
            "YES",
            "ordered matrix completed before _build_evaluation",
        ),
        (
            15,
            "result_objects_existed_in_memory",
            "YES",
            "formal_runs holds governed execution results",
        ),
        (
            16,
            "metrics_objects_existed_in_memory",
            "YES",
            "metrics feed StrategyRunFacts and economic facts",
        ),
        (
            17,
            "stdout_printed_result_values",
            "NO",
            "only generic failed status was printed",
        ),
        (
            18,
            "stderr_or_traceback_result_values",
            "NO",
            "no result-bearing traceback was emitted",
        ),
        (19, "logs_contained_result_values", "NO", "no M1-45 log artifact exists"),
        (
            20,
            "temporary_file_contained_result_values",
            "NO",
            "no result-bearing temp file exists",
        ),
        (
            21,
            "db_write_then_rollback",
            "NO",
            "persist occurs after failing audit; latest DB run predates auth",
        ),
        (
            22,
            "agent_inspected_result_bearing_object",
            "NO",
            "agent received no result values or objects",
        ),
        (
            23,
            "failure_before_first_performance_bar",
            "NO",
            "regime streams were computed first",
        ),
        (
            24,
            "failure_before_formal_matrix",
            "NO",
            "audit is called after matrix completion",
        ),
        (
            25,
            "failure_before_ca_accounting",
            "NO",
            "CA accounting precedes run-fact construction",
        ),
    )
    return tuple(
        ExposureAuditFinding(
            ordinal=ordinal,
            subject=subject,
            status=cast(ExposureStatus, status),
            evidence=evidence,
        )
        for ordinal, subject, status, evidence in raw
    )


def replacement_eligibility(
    exposure: ExposureClassification,
    protocol_integrity: ScientificProtocolIntegrity,
) -> RecoveryEligibility:
    if (
        exposure == "NO_RESULT_BEARING_VALIDATION_EXPOSURE"
        and protocol_integrity == "SCIENTIFIC_PROTOCOL_UNCHANGED"
    ):
        return "ELIGIBLE_FOR_ONE_REPLACEMENT_AUTHORIZATION_AFTER_ENGINEERING_REPAIR"
    return "NOT_ELIGIBLE_FOR_CLEAN_RETRY_ON_SAME_VALIDATION_DATASET"


def logical_observation_classification(exposure: ExposureClassification) -> str:
    if exposure == "NO_RESULT_BEARING_VALIDATION_EXPOSURE":
        return "FORMAL_VALIDATION_ATTEMPT_CONSUMED_BEFORE_RESULT_OBSERVATION"
    return "FORMAL_VALIDATION_DATA_EXPOSED_WITHOUT_VALID_CONCLUSION"


class EconomicCarryValidationRecoveryDecision(DomainModel):
    recovery_decision_version: Literal[1] = RECOVERY_DECISION_VERSION
    recovery_decision_id: UUID
    failed_attempt_hash: Sha256Hex
    exposure_audit_hash: Sha256Hex
    exposure_classification: ExposureClassification
    logical_observation_classification: Literal[
        "FORMAL_VALIDATION_DATA_EXPOSED_WITHOUT_VALID_CONCLUSION"
    ]
    scientific_protocol_integrity: Literal["SCIENTIFIC_PROTOCOL_UNCHANGED"]
    unchanged_dimensions: tuple[str, ...] = Field(min_length=7)
    recovery_eligibility: Literal[
        "NOT_ELIGIBLE_FOR_CLEAN_RETRY_ON_SAME_VALIDATION_DATASET"
    ]
    original_authorization_state: Literal["CONSUMED_FAILED_ATTEMPT"]
    original_authorization_reusable: Literal[False]
    replacement_authorization_allowed: Literal[False]
    max_replacement_authorizations: Literal[0]
    recovery_amendment: Literal["NONE_NOT_ELIGIBLE"]
    validation_dataset_prior_state: Literal[
        "MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET"
    ]
    validation_dataset_added_state: Literal["H5_FAILED_ATTEMPT_EXPOSED"]
    validation_dataset_governance_state: Literal[
        "OBSERVED_OR_POTENTIALLY_OBSERVED_BY_H5_FAILED_ATTEMPT"
    ]
    research_conclusion: Literal["NONE"]
    engineering_root_cause: Literal[
        "DEVELOPMENT_SEQUENCE_USED_BY_VALIDATION_CA_BLIND_AUDIT"
    ]
    future_repair_scope: Literal[
        "VALIDATION_AUDIT_MUST_BIND_FROZEN_VALIDATION_ACCOUNTING_SEQUENCE"
    ]
    grace_2_accesses: Literal[0]
    provider_calls: Literal[0]
    backtests: Literal[0]
    metrics: Literal[0]
    replay_runs: Literal[0]
    snapshot_delta: Literal[0]
    corporate_action_mutation: Literal[0]
    strategy_version_delta: Literal[0]
    approval_delta: Literal[0]
    production_side_effects: Literal[0]
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_accesses: Literal[0]
    next_step: Literal[
        "M1-46_ECONOMIC_CARRY_FAILED_VALIDATION_EVIDENCE_SYNTHESIS_AND_CLOSURE"
    ]
    recovery_decision_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        failed_attempt: EconomicCarryValidationFailedAttempt,
        exposure_audit: EconomicCarryValidationExposureAudit,
    ) -> EconomicCarryValidationRecoveryDecision:
        integrity: ScientificProtocolIntegrity = "SCIENTIFIC_PROTOCOL_UNCHANGED"
        eligibility = replacement_eligibility(
            exposure_audit.exposure_classification, integrity
        )
        if eligibility != "NOT_ELIGIBLE_FOR_CLEAN_RETRY_ON_SAME_VALIDATION_DATASET":
            raise ValueError(
                "Actual failed attempt cannot receive replacement authority."
            )
        values: dict[str, object] = {
            "failed_attempt_hash": failed_attempt.failed_attempt_hash,
            "exposure_audit_hash": exposure_audit.exposure_audit_hash,
            "exposure_classification": exposure_audit.exposure_classification,
            "logical_observation_classification": (
                "FORMAL_VALIDATION_DATA_EXPOSED_WITHOUT_VALID_CONCLUSION"
            ),
            "scientific_protocol_integrity": integrity,
            "unchanged_dimensions": (
                "candidate_set={0,1}",
                "validation_dataset=2018_2021",
                "primary_criterion=strict_entitlement_event_increase",
                "accounting_semantics=corporate_action_accounting_v1",
                "formal_matrix=3_instruments_x_2_candidates",
                "across_instrument_criterion=2_of_3",
                "grace2_no_rescue=true",
            ),
            "recovery_eligibility": eligibility,
            "original_authorization_state": "CONSUMED_FAILED_ATTEMPT",
            "original_authorization_reusable": False,
            "replacement_authorization_allowed": False,
            "max_replacement_authorizations": 0,
            "recovery_amendment": "NONE_NOT_ELIGIBLE",
            "validation_dataset_prior_state": (
                "MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET"
            ),
            "validation_dataset_added_state": "H5_FAILED_ATTEMPT_EXPOSED",
            "validation_dataset_governance_state": (
                "OBSERVED_OR_POTENTIALLY_OBSERVED_BY_H5_FAILED_ATTEMPT"
            ),
            "research_conclusion": "NONE",
            "engineering_root_cause": (
                "DEVELOPMENT_SEQUENCE_USED_BY_VALIDATION_CA_BLIND_AUDIT"
            ),
            "future_repair_scope": (
                "VALIDATION_AUDIT_MUST_BIND_FROZEN_VALIDATION_ACCOUNTING_SEQUENCE"
            ),
            "grace_2_accesses": 0,
            "provider_calls": 0,
            "backtests": 0,
            "metrics": 0,
            "replay_runs": 0,
            "snapshot_delta": 0,
            "corporate_action_mutation": 0,
            "strategy_version_delta": 0,
            "approval_delta": 0,
            "production_side_effects": 0,
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_accesses": 0,
            "next_step": (
                "M1-46_ECONOMIC_CARRY_FAILED_VALIDATION_EVIDENCE_SYNTHESIS_AND_CLOSURE"
            ),
        }
        return _finalize(cls, values, "recovery_decision")

    @model_validator(mode="after")
    def validate_recovery_decision(self) -> Self:
        expected = compute_recovery_decision_hash(self)
        eligibility = replacement_eligibility(
            self.exposure_classification, self.scientific_protocol_integrity
        )
        if (
            eligibility != self.recovery_eligibility
            or self.logical_observation_classification
            != logical_observation_classification(self.exposure_classification)
            or self.recovery_decision_hash != expected
            or self.recovery_decision_id
            != uuid5(RECOVERY_DECISION_NAMESPACE, self.recovery_decision_hash)
        ):
            raise ValueError("Failed Validation recovery decision changed.")
        return self


def compute_failed_attempt_hash(value: EconomicCarryValidationFailedAttempt) -> str:
    return _hash(value, "failed_attempt")


def compute_exposure_audit_hash(value: EconomicCarryValidationExposureAudit) -> str:
    return _hash(value, "exposure_audit")


def compute_recovery_decision_hash(
    value: EconomicCarryValidationRecoveryDecision,
) -> str:
    return _hash(value, "recovery_decision")


def _hash(value: DomainModel, prefix: str) -> str:
    return hashlib.sha256(
        canonical_json_bytes(
            value.model_dump(mode="json", exclude={f"{prefix}_id", f"{prefix}_hash"})
        )
    ).hexdigest()


def _finalize(
    model: type[_RecoveryModel], values: dict[str, object], prefix: str
) -> _RecoveryModel:
    namespace = {
        "failed_attempt": FAILED_ATTEMPT_NAMESPACE,
        "exposure_audit": EXPOSURE_AUDIT_NAMESPACE,
        "recovery_decision": RECOVERY_DECISION_NAMESPACE,
    }[prefix]
    provisional_values: dict[str, Any] = {
        **values,
        f"{prefix}_id": UUID(int=0),
        f"{prefix}_hash": "0" * 64,
    }
    provisional = model.model_construct(**provisional_values)
    value_hash = _hash(provisional, prefix)
    return model.model_validate(
        {
            **values,
            f"{prefix}_id": uuid5(namespace, value_hash),
            f"{prefix}_hash": value_hash,
        }
    )
