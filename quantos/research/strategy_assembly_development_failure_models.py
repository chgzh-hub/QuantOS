"""Deterministic governance for the failed M2-05 Development attempt."""

from __future__ import annotations

import hashlib
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import GitCommitHex, Sha256Hex
from quantos.data.snapshot.hashing import canonical_json_bytes

FAILED_ATTEMPT_NAMESPACE = UUID("46d35188-7823-51c4-85ad-68c86e6861e6")
EXPOSURE_AUDIT_NAMESPACE = UUID("b3ca741b-d148-5c97-b100-72d6a01db719")
RECOVERY_DECISION_NAMESPACE = UUID("f132087a-3ebf-5f5a-99c8-a1e38420f17f")

BASE_GIT_HEAD = "69b8827161235004b58aae0ee5a5f6d1e183a480"
HANDOFF_HASH = "cc6cb1631309d016546d15c848bbb7e012625361b08ff6e7ab55ac9ed05fc118"
ARCHITECTURE_DECISION_HASH = (
    "3c7bda7df841a0738644166f2be33e66d3964dadebdf1f05647c83a83ff1b6b7"
)
SEMANTIC_SPECIFICATION_HASH = (
    "6495a87f912be8e8259e57b2cba81ec6ea9a41c7ff6bfa51874b656a452653bc"
)
ORIGINAL_PROTOCOL_HASH = (
    "a873246a549ffccb0703a1837acb2633ee2e3548c915044fba75a4c85a172ac0"
)
BLOCKED_ATTEMPT_HASH = (
    "d6600ac1b8b65d09da760bc7632fd74e7840f6b4d495541e87c849f620d55713"
)
AMENDMENT_HASH = "04a5553451ba5238ca64e5112a29d3a121f604503a835bd0be84185ef9b9cac9"
EFFECTIVE_PROTOCOL_HASH = (
    "5841f7a389601933e97e5f96f76b07c65e4c190c4cf8a85b3dca8cd5e0199474"
)
CODE_PROVENANCE_HASH = (
    "d27d01fb27cbc63b516545f86e1a2ee3459d7ef2982b451041a85f29daaf1ef9"
)
TRACKED_DIFF_SHA256 = (
    "cbc50c1f6be32782faf4ff6b5f402e1fdda707071d804ffa2e3147911501e533"
)
WORKSPACE_DIFF_IDENTITY = (
    "d691f1592a92ba88b8143a5f72cc6a34b4c1b03ab0d46645dbcda5a1029a4ac3"
)
STRATEGY_ID = UUID("e7223a01-e5ed-4eb0-a4e7-4bc0127a76ae")
STRATEGY_VERSION_ID = UUID("d8e00824-54c8-4a9e-8661-d32396d2504d")
STRATEGY_CODE_HASH = (
    "b886caba09862ad435d7ea7c85d963187d44f88e3e031e5b0d36ad3d2c86f8c0"
)
STRATEGY_SPEC_HASH = (
    "9ac627f5c5cb42b82002349d86e9ac584177c40654a704d777d351e9d3169259"
)

ExposureStatus = Literal["YES", "NO", "UNKNOWN"]
ExposureClassification = Literal[
    "STATE_PATH_EXPOSURE_ONLY",
    "RESULT_BEARING_ASSEMBLY_DEVELOPMENT_EXPOSURE",
    "ASSEMBLY_DEVELOPMENT_EXPOSURE_UNCERTAIN",
]
ScientificProtocolIntegrity = Literal[
    "SCIENTIFIC_PROTOCOL_UNCHANGED",
    "SCIENTIFIC_PROTOCOL_CHANGED",
    "SCIENTIFIC_PROTOCOL_CHANGE_STATUS_UNDETERMINED",
]
RecoveryEligibility = Literal[
    "POTENTIALLY_ELIGIBLE_FOR_CONTROLLED_RECOVERY",
    "NOT_ELIGIBLE_FOR_CLEAN_RETRY_ON_SAME_DEVELOPMENT_DATASET",
    "NOT_ELIGIBLE_FOR_CLEAN_RETRY",
]
MatrixExposureState = Literal[
    "NOT_STARTED",
    "STARTED_NO_PATH",
    "STATE_PATH_COMPUTED",
    "EXECUTION_COMPUTED",
    "RESULT_COMPUTED",
    "METRICS_COMPUTED",
    "UNKNOWN",
]
Instrument = Literal["SPY", "QQQ", "IWM"]
Exchange = Literal["ARCX", "XNAS"]
Configuration = Literal["C0", "C1", "C2", "C3", "C4"]
_GovernanceModel = TypeVar("_GovernanceModel", bound=DomainModel)


class FrozenWorkspaceFile(DomainModel):
    path: str = Field(min_length=1)
    sha256: Sha256Hex
    size: int = Field(ge=0)


FROZEN_WORKSPACE_FILES = (
    FrozenWorkspaceFile(
        path="quantos/research/strategy_assembly_development_evaluation_artifacts.py",
        sha256="10e31dd5136b7fafaf0208406fe2a9d1149b474aa2e275d2c9cb94e6a2095d47",
        size=3883,
    ),
    FrozenWorkspaceFile(
        path="quantos/research/strategy_assembly_development_evaluation_models.py",
        sha256="f9052dd47bf5cdb672b0e894d20d8fdbca7c516ccefbc6ca570c40d66d150c62",
        size=19325,
    ),
    FrozenWorkspaceFile(
        path="quantos/strategy/research/__init__.py",
        sha256="c920b12c7a9f78cf9485769ddc4efe4fb10f6dbf8bbc3545d8e9556e90c08dde",
        size=5503,
    ),
    FrozenWorkspaceFile(
        path="quantos/strategy/research/assembly.py",
        sha256=STRATEGY_CODE_HASH,
        size=4120,
    ),
    FrozenWorkspaceFile(
        path="quantos/strategy/research/assembly_specification.py",
        sha256="016fc366adb8bcc0ad4235a0c3dab41b8544cf84b29175383f97ce0ba42f03d4",
        size=2991,
    ),
    FrozenWorkspaceFile(
        path="quantos/strategy/research/registry.py",
        sha256="c16a3c45d7161d1d37be147b08afb27590105b07da2a69f3fc7ab253031da553",
        size=9496,
    ),
    FrozenWorkspaceFile(
        path="scripts/execute_strategy_assembly_development.py",
        sha256="3b8f75f1af8ae7125caed95662d9dfb1016cd3d22d2cb8f2ff21f1fc77fb0e97",
        size=55405,
    ),
    FrozenWorkspaceFile(
        path="tests/unit/research/test_strategy_assembly_development_execution.py",
        sha256="cbcc4e6926832cfe295ebc1152818dec864dff2e4d6f518f83e042bc5a1fe541",
        size=22538,
    ),
    FrozenWorkspaceFile(
        path="tests/unit/strategy/test_research.py",
        sha256="09e8c2e7a8ab2c0cc77e1aa5ccef5aee492a7ec8fa3f07262247c6e78d80b221",
        size=5876,
    ),
)


def _failure_envelope_hash() -> str:
    return hashlib.sha256(
        canonical_json_bytes(
            {
                "captured_output": {
                    "status": "failed",
                    "error_type": "TypeError",
                },
                "handler": (
                    "scripts/execute_strategy_assembly_development.py:1457-1462"
                ),
                "script_sha256": FROZEN_WORKSPACE_FILES[6].sha256,
            }
        )
    ).hexdigest()


class FailureRootCauseAudit(DomainModel):
    exception_type: Literal["TypeError"]
    exact_message: None
    exact_message_state: Literal["NOT_CAPTURED"]
    exact_source_file: None
    exact_line: None
    exact_function: None
    exact_operand_types: None
    failure_location_state: Literal["NOT_CAPTURED_HISTORICALLY_UNAVAILABLE"]
    failure_stack_identity: None
    failure_stack_state: Literal["STACK_NOT_CAPTURED"]
    failure_event_envelope_hash: Sha256Hex
    catcher_source_file: Literal[
        "scripts/execute_strategy_assembly_development.py"
    ]
    catcher_function: Literal["main"]
    catcher_lines: Literal["1457-1462"]
    failure_stage: Literal["UNKNOWN"]
    diagnosis_method: Literal["STATIC_AND_HISTORICAL_EVIDENCE_ONLY"]
    evidence_limit: Literal[
        "ORIGINAL_HANDLER_RETAINED_EXCEPTION_TYPE_ONLY"
    ]


class DatabaseDeltaAudit(DomainModel):
    strategy_delta: Literal[1]
    strategy_version_delta: Literal[1]
    strategy_specification_delta: Literal[1]
    approval_delta: Literal[0]
    backtest_run_delta: Literal[0]
    backtest_metrics_delta: Literal[0]
    backtest_artifact_delta: Literal[0]
    rollback_or_aborted_transaction: Literal["UNKNOWN"]
    proof_limit: Literal[
        "NO_BASELINE_TRANSACTION_COUNTERS_WERE_FROZEN"
    ]


class StrategyAssemblyDevelopmentFailedAttempt(DomainModel):
    failed_attempt_version: Literal[1] = 1
    failed_attempt_id: UUID
    base_git_head: GitCommitHex
    m1_to_m2_handoff_hash: Sha256Hex
    architecture_decision_hash: Sha256Hex
    semantic_specification_hash: Sha256Hex
    original_protocol_hash: Sha256Hex
    blocked_attempt_hash: Sha256Hex
    amendment_hash: Sha256Hex
    effective_protocol_hash: Sha256Hex
    code_provenance_hash: Sha256Hex
    runtime_identity: Literal[
        "simple_trend_filter_assembled_target_percent@1.0.0"
    ]
    strategy_id: UUID
    strategy_version_id: UUID
    strategy_version: Literal["1.0.0"]
    strategy_version_status: Literal["TESTING"]
    strategy_code_hash: Sha256Hex
    strategy_spec_hash: Sha256Hex
    strategy_version_provenance: Literal[
        "FAILED_DEVELOPMENT_ATTEMPT_PROVENANCE"
    ]
    tracked_diff_sha256: Sha256Hex
    workspace_diff_identity: Sha256Hex
    workspace_files: tuple[FrozenWorkspaceFile, ...] = Field(
        min_length=9, max_length=9
    )
    root_cause: FailureRootCauseAudit
    database_delta: DatabaseDeltaAudit
    evaluation_absent: Literal[True]
    replay_absent: Literal[True]
    result_recovery_state: Literal["UNRECOVERED"]
    original_failure_scene_preserved: Literal[True]
    failed_attempt_hash: Sha256Hex

    @classmethod
    def create(cls) -> StrategyAssemblyDevelopmentFailedAttempt:
        values: dict[str, object] = {
            "base_git_head": BASE_GIT_HEAD,
            "m1_to_m2_handoff_hash": HANDOFF_HASH,
            "architecture_decision_hash": ARCHITECTURE_DECISION_HASH,
            "semantic_specification_hash": SEMANTIC_SPECIFICATION_HASH,
            "original_protocol_hash": ORIGINAL_PROTOCOL_HASH,
            "blocked_attempt_hash": BLOCKED_ATTEMPT_HASH,
            "amendment_hash": AMENDMENT_HASH,
            "effective_protocol_hash": EFFECTIVE_PROTOCOL_HASH,
            "code_provenance_hash": CODE_PROVENANCE_HASH,
            "runtime_identity": (
                "simple_trend_filter_assembled_target_percent@1.0.0"
            ),
            "strategy_id": STRATEGY_ID,
            "strategy_version_id": STRATEGY_VERSION_ID,
            "strategy_version": "1.0.0",
            "strategy_version_status": "TESTING",
            "strategy_code_hash": STRATEGY_CODE_HASH,
            "strategy_spec_hash": STRATEGY_SPEC_HASH,
            "strategy_version_provenance": (
                "FAILED_DEVELOPMENT_ATTEMPT_PROVENANCE"
            ),
            "tracked_diff_sha256": TRACKED_DIFF_SHA256,
            "workspace_diff_identity": WORKSPACE_DIFF_IDENTITY,
            "workspace_files": FROZEN_WORKSPACE_FILES,
            "root_cause": FailureRootCauseAudit(
                exception_type="TypeError",
                exact_message=None,
                exact_message_state="NOT_CAPTURED",
                exact_source_file=None,
                exact_line=None,
                exact_function=None,
                exact_operand_types=None,
                failure_location_state="NOT_CAPTURED_HISTORICALLY_UNAVAILABLE",
                failure_stack_identity=None,
                failure_stack_state="STACK_NOT_CAPTURED",
                failure_event_envelope_hash=_failure_envelope_hash(),
                catcher_source_file=(
                    "scripts/execute_strategy_assembly_development.py"
                ),
                catcher_function="main",
                catcher_lines="1457-1462",
                failure_stage="UNKNOWN",
                diagnosis_method="STATIC_AND_HISTORICAL_EVIDENCE_ONLY",
                evidence_limit="ORIGINAL_HANDLER_RETAINED_EXCEPTION_TYPE_ONLY",
            ),
            "database_delta": DatabaseDeltaAudit(
                strategy_delta=1,
                strategy_version_delta=1,
                strategy_specification_delta=1,
                approval_delta=0,
                backtest_run_delta=0,
                backtest_metrics_delta=0,
                backtest_artifact_delta=0,
                rollback_or_aborted_transaction="UNKNOWN",
                proof_limit="NO_BASELINE_TRANSACTION_COUNTERS_WERE_FROZEN",
            ),
            "evaluation_absent": True,
            "replay_absent": True,
            "result_recovery_state": "UNRECOVERED",
            "original_failure_scene_preserved": True,
        }
        return _finalize(cls, values, "failed_attempt")

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        if (
            self.base_git_head != BASE_GIT_HEAD
            or self.original_protocol_hash != ORIGINAL_PROTOCOL_HASH
            or self.blocked_attempt_hash != BLOCKED_ATTEMPT_HASH
            or self.amendment_hash != AMENDMENT_HASH
            or self.effective_protocol_hash != EFFECTIVE_PROTOCOL_HASH
            or self.code_provenance_hash != CODE_PROVENANCE_HASH
            or self.strategy_id != STRATEGY_ID
            or self.strategy_version_id != STRATEGY_VERSION_ID
            or self.strategy_code_hash != STRATEGY_CODE_HASH
            or self.strategy_spec_hash != STRATEGY_SPEC_HASH
            or self.workspace_files != FROZEN_WORKSPACE_FILES
            or self.workspace_diff_identity != WORKSPACE_DIFF_IDENTITY
            or self.failed_attempt_hash != compute_failed_attempt_hash(self)
            or self.failed_attempt_id
            != uuid5(FAILED_ATTEMPT_NAMESPACE, self.failed_attempt_hash)
        ):
            raise ValueError("M2-05 failed-attempt identity changed.")
        return self


class MatrixExposure(DomainModel):
    instrument: Instrument
    exchange: Exchange
    configuration: Configuration
    state: MatrixExposureState
    proven_minimum: Literal["STATE_PATH_COMPUTED"]
    exact_terminal_stage_known: Literal[False]
    evidence: Literal[
        "STREAMS_COMPLETED_BEFORE_STRATEGY_IDENTITY_CREATION"
    ]


class ExposureFinding(DomainModel):
    ordinal: int = Field(ge=1, le=17)
    subject: str = Field(min_length=1)
    status: ExposureStatus
    evidence: str = Field(min_length=1)


class VisibilityFinding(DomainModel):
    ordinal: int = Field(ge=1, le=9)
    subject: str = Field(min_length=1)
    status: ExposureStatus
    evidence: str = Field(min_length=1)


def classify_exposure(
    findings: tuple[ExposureFinding, ...],
) -> ExposureClassification:
    by_ordinal = {item.ordinal: item.status for item in findings}
    if set(by_ordinal) != set(range(1, 18)):
        raise ValueError("Exposure audit requires all 17 unique findings.")
    if any(by_ordinal[index] == "YES" for index in range(10, 14)):
        return "RESULT_BEARING_ASSEMBLY_DEVELOPMENT_EXPOSURE"
    if all(by_ordinal[index] == "YES" for index in range(1, 10)) and all(
        by_ordinal[index] == "NO" for index in range(10, 14)
    ):
        return "STATE_PATH_EXPOSURE_ONLY"
    return "ASSEMBLY_DEVELOPMENT_EXPOSURE_UNCERTAIN"


def recovery_eligibility(
    exposure: ExposureClassification,
    protocol_integrity: ScientificProtocolIntegrity,
) -> RecoveryEligibility:
    if (
        exposure == "STATE_PATH_EXPOSURE_ONLY"
        and protocol_integrity == "SCIENTIFIC_PROTOCOL_UNCHANGED"
    ):
        return "POTENTIALLY_ELIGIBLE_FOR_CONTROLLED_RECOVERY"
    if exposure == "RESULT_BEARING_ASSEMBLY_DEVELOPMENT_EXPOSURE":
        return "NOT_ELIGIBLE_FOR_CLEAN_RETRY_ON_SAME_DEVELOPMENT_DATASET"
    return "NOT_ELIGIBLE_FOR_CLEAN_RETRY"


def actual_matrix_exposure() -> tuple[MatrixExposure, ...]:
    instruments: tuple[tuple[Instrument, Exchange], ...] = (
        ("SPY", "ARCX"),
        ("QQQ", "XNAS"),
        ("IWM", "ARCX"),
    )
    configurations: tuple[Configuration, ...] = ("C0", "C1", "C2", "C3", "C4")
    return tuple(
        MatrixExposure(
            instrument=instrument,
            exchange=exchange,
            configuration=configuration,
            state="UNKNOWN",
            proven_minimum="STATE_PATH_COMPUTED",
            exact_terminal_stage_known=False,
            evidence="STREAMS_COMPLETED_BEFORE_STRATEGY_IDENTITY_CREATION",
        )
        for instrument, exchange in instruments
        for configuration in configurations
    )


def actual_exposure_findings() -> tuple[ExposureFinding, ...]:
    rows: tuple[tuple[int, str, ExposureStatus, str], ...] = (
        (1, "development_bars_opened", "YES", "BacktestDataFeed.prepare completed"),
        (2, "bars_loaded_into_runtime", "YES", "all instrument streams exist"),
        (3, "sma_calculated", "YES", "visible SMA5 computed in stream loop"),
        (4, "raw_regime_calculated", "YES", "raw states retained per C0-C4"),
        (5, "h4_path_calculated", "YES", "hysteresis states retained per C0-C4"),
        (6, "h1_path_calculated", "YES", "H1 transitions counted where enabled"),
        (7, "h2_state_calculated", "YES", "latch and holding state evaluated"),
        (8, "final_strategy_state_calculated", "YES", "final states retained"),
        (9, "target_sequence_calculated", "YES", "target sequences retained"),
        (10, "execution_or_position_path_calculated", "UNKNOWN", "stack absent"),
        (11, "result_object_calculated", "UNKNOWN", "stack absent"),
        (12, "metrics_calculated", "UNKNOWN", "stack absent"),
        (13, "economic_metrics_calculated", "UNKNOWN", "stack absent"),
        (14, "redundancy_diagnostics_calculated", "UNKNOWN", "stack absent"),
        (15, "integrity_diagnostics_calculated", "YES", "stream counters retained"),
        (16, "selection_logic_reached", "UNKNOWN", "stack absent"),
        (17, "evaluation_object_constructed", "UNKNOWN", "artifact absent only"),
    )
    return tuple(
        ExposureFinding(
            ordinal=ordinal,
            subject=subject,
            status=status,
            evidence=evidence,
        )
        for ordinal, subject, status, evidence in rows
    )


def actual_visibility_findings() -> tuple[VisibilityFinding, ...]:
    rows: tuple[tuple[int, str, ExposureStatus, str], ...] = (
        (1, "stdout_contained_real_values", "NO", "only status and type emitted"),
        (2, "stderr_contained_real_values", "NO", "no value output captured"),
        (3, "traceback_contained_real_values", "NO", "traceback not emitted"),
        (4, "logs_contained_real_values", "UNKNOWN", "no complete log proof"),
        (5, "temporary_files_contained_real_values", "NO", "none identified"),
        (6, "database_transaction_temporarily_wrote_results", "UNKNOWN", "no counter"),
        (7, "result_bearing_python_objects_existed", "UNKNOWN", "stack absent"),
        (8, "codex_inspected_concrete_values", "NO", "no values received"),
        (9, "shell_output_exposed_concrete_values", "NO", "generic failure only"),
    )
    return tuple(
        VisibilityFinding(
            ordinal=ordinal,
            subject=subject,
            status=status,
            evidence=evidence,
        )
        for ordinal, subject, status, evidence in rows
    )


class ZeroExecutionAudit(DomainModel):
    strategy_runs: Literal[0]
    backtests: Literal[0]
    metrics: Literal[0]
    replay_runs: Literal[0]
    provider_calls: Literal[0]
    snapshot_delta: Literal[0]
    production_side_effects: Literal[0]
    approval_delta: Literal[0]
    validation_strategy_runs: Literal[0]
    future_2027_accesses: Literal[0]


class StrategyAssemblyDevelopmentExposureAudit(DomainModel):
    exposure_audit_version: Literal[1] = 1
    exposure_audit_id: UUID
    failed_attempt_hash: Sha256Hex
    matrix: tuple[MatrixExposure, ...] = Field(min_length=15, max_length=15)
    findings: tuple[ExposureFinding, ...] = Field(min_length=17, max_length=17)
    visibility: tuple[VisibilityFinding, ...] = Field(min_length=9, max_length=9)
    exposure_classification: Literal[
        "ASSEMBLY_DEVELOPMENT_EXPOSURE_UNCERTAIN"
    ]
    logical_observation_state: Literal["ASSEMBLY_DEVELOPMENT_ATTEMPT_EXPOSED"]
    no_db_persistence_rule: Literal[
        "NO_DB_PERSISTENCE_DOES_NOT_IMPLY_NO_RESULT_BEARING_COMPUTATION"
    ]
    no_evaluation_rule: Literal[
        "NO_EVALUATION_ARTIFACT_DOES_NOT_IMPLY_NO_DEVELOPMENT_OBSERVATION"
    ]
    exact_result_values_recovered: Literal[False]
    result_recovery_state: Literal["UNRECOVERED"]
    zero_execution: ZeroExecutionAudit
    exposure_audit_hash: Sha256Hex

    @classmethod
    def create(
        cls, failed: StrategyAssemblyDevelopmentFailedAttempt
    ) -> StrategyAssemblyDevelopmentExposureAudit:
        findings = actual_exposure_findings()
        values: dict[str, object] = {
            "failed_attempt_hash": failed.failed_attempt_hash,
            "matrix": actual_matrix_exposure(),
            "findings": findings,
            "visibility": actual_visibility_findings(),
            "exposure_classification": classify_exposure(findings),
            "logical_observation_state": "ASSEMBLY_DEVELOPMENT_ATTEMPT_EXPOSED",
            "no_db_persistence_rule": (
                "NO_DB_PERSISTENCE_DOES_NOT_IMPLY_NO_RESULT_BEARING_COMPUTATION"
            ),
            "no_evaluation_rule": (
                "NO_EVALUATION_ARTIFACT_DOES_NOT_IMPLY_NO_DEVELOPMENT_OBSERVATION"
            ),
            "exact_result_values_recovered": False,
            "result_recovery_state": "UNRECOVERED",
            "zero_execution": ZeroExecutionAudit(
                strategy_runs=0,
                backtests=0,
                metrics=0,
                replay_runs=0,
                provider_calls=0,
                snapshot_delta=0,
                production_side_effects=0,
                approval_delta=0,
                validation_strategy_runs=0,
                future_2027_accesses=0,
            ),
        }
        return _finalize(cls, values, "exposure_audit")

    @model_validator(mode="after")
    def validate_audit(self) -> Self:
        expected_matrix = tuple(
            (instrument, configuration)
            for instrument in ("SPY", "QQQ", "IWM")
            for configuration in ("C0", "C1", "C2", "C3", "C4")
        )
        actual_matrix = tuple(
            (item.instrument, item.configuration) for item in self.matrix
        )
        if (
            actual_matrix != expected_matrix
            or classify_exposure(self.findings)
            != "ASSEMBLY_DEVELOPMENT_EXPOSURE_UNCERTAIN"
            or self.exposure_audit_hash != compute_exposure_audit_hash(self)
            or self.exposure_audit_id
            != uuid5(EXPOSURE_AUDIT_NAMESPACE, self.exposure_audit_hash)
        ):
            raise ValueError("M2-05 exposure audit changed.")
        return self


class StrategyAssemblyDevelopmentRecoveryDecision(DomainModel):
    recovery_decision_version: Literal[1] = 1
    recovery_decision_id: UUID
    failed_attempt_hash: Sha256Hex
    exposure_audit_hash: Sha256Hex
    exposure_classification: Literal[
        "ASSEMBLY_DEVELOPMENT_EXPOSURE_UNCERTAIN"
    ]
    logical_observation_state: Literal["ASSEMBLY_DEVELOPMENT_ATTEMPT_EXPOSED"]
    scientific_protocol_integrity: Literal[
        "SCIENTIFIC_PROTOCOL_CHANGE_STATUS_UNDETERMINED"
    ]
    engineering_root_cause: Literal["UNRESOLVED_ENGINEERING_DEFECT"]
    runtime_semantics_change: Literal["UNDETERMINED"]
    diagnostics_change: Literal["UNDETERMINED"]
    result_computation_change: Literal["UNDETERMINED"]
    configuration_set_change: Literal["UNDETERMINED"]
    selection_logic_change: Literal["UNDETERMINED"]
    redundancy_criteria_change: Literal["UNDETERMINED"]
    recovery_eligibility: Literal["NOT_ELIGIBLE_FOR_CLEAN_RETRY"]
    recovery_eligibility_artifact: Literal["NONE"]
    controlled_recovery_authorized: Literal[False]
    execution_authorization_created: Literal[False]
    strategy_version_provenance: Literal[
        "FAILED_DEVELOPMENT_ATTEMPT_PROVENANCE"
    ]
    strategy_version_status_unchanged: Literal[True]
    hidden_result_recovery: Literal["PROHIBITED_AND_NOT_PERFORMED"]
    h3_accesses: Literal[0]
    h5_accesses: Literal[0]
    parameter_changes: Literal[0]
    architecture_reorders: Literal[0]
    redundancy_threshold_changes: Literal[0]
    validation_strategy_runs: Literal[0]
    validation_performance_accesses: Literal[0]
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_accesses: Literal[0]
    next_step: Literal[
        "M2-06_ASSEMBLY_DEVELOPMENT_FAILURE_SYNTHESIS_OR_NEW_RESEARCH_DESIGN"
    ]
    recovery_decision_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        failed: StrategyAssemblyDevelopmentFailedAttempt,
        audit: StrategyAssemblyDevelopmentExposureAudit,
    ) -> StrategyAssemblyDevelopmentRecoveryDecision:
        integrity: ScientificProtocolIntegrity = (
            "SCIENTIFIC_PROTOCOL_CHANGE_STATUS_UNDETERMINED"
        )
        eligibility = recovery_eligibility(audit.exposure_classification, integrity)
        if eligibility != "NOT_ELIGIBLE_FOR_CLEAN_RETRY":
            raise ValueError("Actual M2-05 attempt cannot receive clean recovery.")
        values: dict[str, object] = {
            "failed_attempt_hash": failed.failed_attempt_hash,
            "exposure_audit_hash": audit.exposure_audit_hash,
            "exposure_classification": audit.exposure_classification,
            "logical_observation_state": audit.logical_observation_state,
            "scientific_protocol_integrity": integrity,
            "engineering_root_cause": "UNRESOLVED_ENGINEERING_DEFECT",
            "runtime_semantics_change": "UNDETERMINED",
            "diagnostics_change": "UNDETERMINED",
            "result_computation_change": "UNDETERMINED",
            "configuration_set_change": "UNDETERMINED",
            "selection_logic_change": "UNDETERMINED",
            "redundancy_criteria_change": "UNDETERMINED",
            "recovery_eligibility": eligibility,
            "recovery_eligibility_artifact": "NONE",
            "controlled_recovery_authorized": False,
            "execution_authorization_created": False,
            "strategy_version_provenance": (
                "FAILED_DEVELOPMENT_ATTEMPT_PROVENANCE"
            ),
            "strategy_version_status_unchanged": True,
            "hidden_result_recovery": "PROHIBITED_AND_NOT_PERFORMED",
            "h3_accesses": 0,
            "h5_accesses": 0,
            "parameter_changes": 0,
            "architecture_reorders": 0,
            "redundancy_threshold_changes": 0,
            "validation_strategy_runs": 0,
            "validation_performance_accesses": 0,
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_accesses": 0,
            "next_step": (
                "M2-06_ASSEMBLY_DEVELOPMENT_FAILURE_SYNTHESIS_OR_NEW_RESEARCH_DESIGN"
            ),
        }
        return _finalize(cls, values, "recovery_decision")

    @model_validator(mode="after")
    def validate_decision(self) -> Self:
        if (
            recovery_eligibility(
                self.exposure_classification, self.scientific_protocol_integrity
            )
            != self.recovery_eligibility
            or self.recovery_decision_hash
            != compute_recovery_decision_hash(self)
            or self.recovery_decision_id
            != uuid5(RECOVERY_DECISION_NAMESPACE, self.recovery_decision_hash)
        ):
            raise ValueError("M2-05 recovery decision changed.")
        return self


def compute_failed_attempt_hash(
    value: StrategyAssemblyDevelopmentFailedAttempt,
) -> str:
    return _hash(value, "failed_attempt")


def compute_exposure_audit_hash(
    value: StrategyAssemblyDevelopmentExposureAudit,
) -> str:
    return _hash(value, "exposure_audit")


def compute_recovery_decision_hash(
    value: StrategyAssemblyDevelopmentRecoveryDecision,
) -> str:
    return _hash(value, "recovery_decision")


def _hash(value: DomainModel, prefix: str) -> str:
    excluded = {f"{prefix}_id", f"{prefix}_hash"}
    if prefix == "failed_attempt":
        excluded.update({"strategy_id", "strategy_version_id"})
    return hashlib.sha256(
        canonical_json_bytes(value.model_dump(mode="json", exclude=excluded))
    ).hexdigest()


def _finalize(
    model: type[_GovernanceModel], values: dict[str, object], prefix: str
) -> _GovernanceModel:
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
    value_hash = _hash(cast(DomainModel, provisional), prefix)
    return model.model_validate(
        {
            **values,
            f"{prefix}_id": uuid5(namespace, value_hash),
            f"{prefix}_hash": value_hash,
        }
    )
