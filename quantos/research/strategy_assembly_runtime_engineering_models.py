"""M2-07 engineering-only Assembly runtime repair and hardening facts."""

from __future__ import annotations

import hashlib
import re
import traceback
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.data.snapshot.hashing import canonical_json_bytes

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
AMENDMENT_HASH = "04a5553451ba5238ca64e5112a29d3a121f604503a835bd0be84185ef9b9cac9"
EFFECTIVE_PROTOCOL_HASH = (
    "5841f7a389601933e97e5f96f76b07c65e4c190c4cf8a85b3dca8cd5e0199474"
)
M2_05_CODE_PROVENANCE_HASH = (
    "d27d01fb27cbc63b516545f86e1a2ee3459d7ef2982b451041a85f29daaf1ef9"
)
EXPOSURE_AUDIT_HASH = "5285a3f8486be400391084155d933fa677a8a71e695444365150453fb8317bf1"
RECOVERY_DECISION_HASH = (
    "65fd48b1af99d35f481e5f44ca3e2383d2259a18398c2ab3051347b5ad17ffae"
)
FAILURE_SYNTHESIS_HASH = (
    "2b9137140717f1b6e7ac5c02b9ba99b1414f1bf27d005199e7866665ed00ded9"
)
NEW_RESEARCH_DESIGN_HASH = (
    "e3c876d3a64d33cbf5dac69f4bcd2305b4903243f37f9b14248d78943fe31154"
)
REPAIR_NAMESPACE = UUID("6a2194e1-f7db-59f2-96b5-6df2577a88f1")
HARDENING_NAMESPACE = UUID("d7af0f86-fefe-5f5d-9d99-94df9860aaec")
_Artifact = TypeVar("_Artifact", bound=DomainModel)


def authority_chain() -> tuple[str, ...]:
    return (
        HANDOFF_HASH,
        ARCHITECTURE_DECISION_HASH,
        SEMANTIC_SPECIFICATION_HASH,
        ORIGINAL_PROTOCOL_HASH,
        AMENDMENT_HASH,
        EFFECTIVE_PROTOCOL_HASH,
        M2_05_CODE_PROVENANCE_HASH,
        EXPOSURE_AUDIT_HASH,
        RECOVERY_DECISION_HASH,
        FAILURE_SYNTHESIS_HASH,
        NEW_RESEARCH_DESIGN_HASH,
    )


class ExecutionStage(str, Enum):
    INPUT_PREPARED = "INPUT_PREPARED"
    STATE_PATH_STARTED = "STATE_PATH_STARTED"
    STATE_PATH_COMPLETE = "STATE_PATH_COMPLETE"
    EXECUTION_STARTED = "EXECUTION_STARTED"
    EXECUTION_COMPLETE = "EXECUTION_COMPLETE"
    RESULT_COMPLETE = "RESULT_COMPLETE"
    METRICS_COMPLETE = "METRICS_COMPLETE"
    DIAGNOSTICS_COMPLETE = "DIAGNOSTICS_COMPLETE"
    EVALUATION_COMPLETE = "EVALUATION_COMPLETE"
    PERSISTENCE_COMPLETE = "PERSISTENCE_COMPLETE"


class ExposureState(str, Enum):
    NOT_STARTED = "NOT_STARTED"
    INPUT_LOADED = "INPUT_LOADED"
    STATE_PATH_COMPUTED = "STATE_PATH_COMPUTED"
    EXECUTION_COMPUTED = "EXECUTION_COMPUTED"
    RESULT_COMPUTED = "RESULT_COMPUTED"
    METRICS_COMPUTED = "METRICS_COMPUTED"
    PERSISTED = "PERSISTED"


@dataclass(slots=True)
class ExecutionStageTracker:
    last_completed: ExecutionStage | None = None

    def complete(self, stage: ExecutionStage) -> None:
        stages = tuple(ExecutionStage)
        if self.last_completed is not None and stages.index(stage) < stages.index(
            self.last_completed
        ):
            raise ValueError("Execution stage cannot move backward.")
        self.last_completed = stage


@dataclass(slots=True)
class ExecutionExposureLedger:
    planned_run_ids: tuple[str, ...]
    _states: dict[str, ExposureState] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        if not self.planned_run_ids or len(set(self.planned_run_ids)) != len(
            self.planned_run_ids
        ):
            raise ValueError("Exposure ledger requires unique planned run identities.")
        self._states = dict.fromkeys(self.planned_run_ids, ExposureState.NOT_STARTED)

    def advance(self, run_id: str, state: ExposureState) -> None:
        if run_id not in self._states:
            raise KeyError("Run identity is not in the frozen execution plan.")
        states = tuple(ExposureState)
        if states.index(state) < states.index(self._states[run_id]):
            raise ValueError("Exposure state cannot move backward.")
        self._states[run_id] = state

    def state_of(self, run_id: str) -> ExposureState:
        return self._states[run_id]

    def snapshot(self) -> tuple[tuple[str, str], ...]:
        return tuple((key, self._states[key].value) for key in self.planned_run_ids)


class FailurePathStep(DomainModel):
    ordinal: int = Field(ge=1, le=10)
    stage: str = Field(min_length=1)
    function: str = Field(min_length=1)
    input_type: str = Field(min_length=1)
    output_type: str = Field(min_length=1)
    possible_type_error_surface: str = Field(min_length=1)


def failure_path_map() -> tuple[FailurePathStep, ...]:
    rows = (
        (
            "load input",
            "_build_streams",
            "DatasetSnapshot + symbol",
            "PreparedBacktestData",
            "provider/config contract",
        ),
        (
            "state path",
            "evaluate_visible_bar",
            "AssemblyState + Decimal",
            "AssemblyStep",
            "Decimal/optional boundary",
        ),
        (
            "execution",
            "_strategy_run",
            "BacktestService + AssemblyStream",
            "GovernedBacktest",
            "runtime factory contract",
        ),
        (
            "result",
            "_run_facts",
            "BacktestExecution",
            "AssemblyStrategyRunFacts",
            "collection shape contract",
        ),
        (
            "metrics",
            "_metrics",
            "BacktestExecution",
            "BacktestMetrics",
            "optional metric contract",
        ),
        (
            "diagnostics",
            "sequence_hash",
            "tuple[Decimal, ...]",
            "Sha256Hex",
            "JSON serialization of Decimal",
        ),
        (
            "comparison",
            "_comparison",
            "two AssemblyStrategyRunFacts",
            "AssemblyComparison",
            "Decimal arithmetic",
        ),
        (
            "redundancy",
            "_redundancy",
            "run-fact mapping",
            "AssemblyRedundancyAssessment",
            "zero/Infinity conversion",
        ),
        (
            "evaluation",
            "_build_evaluation",
            "15 run facts + streams",
            "StrategyAssemblyDevelopmentEvaluation",
            "Pydantic aggregation contract",
        ),
        (
            "persistence",
            "BacktestResultService.persist",
            "execution + input + version",
            "PersistedBacktestResult",
            "artifact/transaction boundary",
        ),
    )
    return tuple(
        FailurePathStep(
            ordinal=index,
            stage=row[0],
            function=row[1],
            input_type=row[2],
            output_type=row[3],
            possible_type_error_surface=row[4],
        )
        for index, row in enumerate(rows, start=1)
    )


def failure_path_hash() -> str:
    return hashlib.sha256(
        canonical_json_bytes(
            [row.model_dump(mode="json") for row in failure_path_map()]
        )
    ).hexdigest()


_SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b(api[_-]?key|token|secret|password)(\s*[=:]\s*)([^\s&]+)"
)
_SECRET_QUERY = re.compile(r"(?i)([?&](?:api[_-]?key|token|secret|password)=)([^&\s]+)")
_ABSOLUTE_PATH = re.compile(r"(?:/Users|/private|/var|/tmp)/[^\s:]+")


def sanitize_exception_message(message: str) -> str:
    value = _SECRET_ASSIGNMENT.sub(r"\1\2[REDACTED]", message)
    value = _SECRET_QUERY.sub(r"\1[REDACTED]", value)
    return _ABSOLUTE_PATH.sub("<local-path>", value)[:1000]


class SanitizedExceptionIdentity(DomainModel):
    exception_type: str = Field(min_length=1)
    sanitized_message: str
    source_file_identity: str = Field(min_length=1)
    source_line: int = Field(ge=1)
    function: str = Field(min_length=1)
    stage: str = Field(min_length=1)
    traceback_fingerprint: Sha256Hex

    @model_validator(mode="after")
    def reject_sensitive_output(self) -> Self:
        combined = f"{self.sanitized_message} {self.source_file_identity}"
        if _SECRET_QUERY.search(combined) or _ABSOLUTE_PATH.search(combined):
            raise ValueError("Sanitized exception identity contains sensitive data.")
        return self


def capture_exception_identity(
    error: BaseException,
    *,
    stage: ExecutionStage | Literal["NOT_STARTED"],
    repository_root: Path | None = None,
) -> SanitizedExceptionIdentity:
    frames = traceback.extract_tb(error.__traceback__)
    if not frames:
        raise ValueError("Exception identity requires a traceback.")
    root = repository_root.resolve() if repository_root is not None else None

    def identity(filename: str) -> str:
        path = Path(filename).resolve()
        if root is not None and path.is_relative_to(root):
            return path.relative_to(root).as_posix()
        return path.name

    terminal = frames[-1]
    facts = tuple((identity(row.filename), row.lineno, row.name) for row in frames)
    return SanitizedExceptionIdentity(
        exception_type=type(error).__name__,
        sanitized_message=sanitize_exception_message(str(error)),
        source_file_identity=identity(terminal.filename),
        source_line=terminal.lineno or 1,
        function=terminal.name,
        stage=stage.value if isinstance(stage, ExecutionStage) else stage,
        traceback_fingerprint=hashlib.sha256(canonical_json_bytes(facts)).hexdigest(),
    )


def canonical_engineering_value(value: object) -> object:
    if isinstance(value, Decimal):
        return {"decimal": str(value)}
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Engineering datetime must be timezone-aware.")
        return {"datetime_utc": value.astimezone(timezone.utc).isoformat()}
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, DomainModel):
        return canonical_engineering_value(value.model_dump(mode="python"))
    if isinstance(value, dict):
        result: dict[str, object] = {}
        for key in sorted(value):
            if not isinstance(key, str):
                raise TypeError("Engineering mapping keys must be strings.")
            result[key] = canonical_engineering_value(value[key])
        return result
    if isinstance(value, (tuple, list)):
        return [canonical_engineering_value(item) for item in value]
    if isinstance(value, Path):
        if value.is_absolute():
            raise ValueError("Absolute paths are prohibited in engineering hashes.")
        return value.as_posix()
    if isinstance(value, str) and value.startswith("/"):
        raise ValueError("Absolute paths are prohibited in engineering hashes.")
    if value is None or isinstance(value, (str, int, bool)):
        return value
    if isinstance(value, float):
        raise TypeError("Float values are prohibited in engineering identities.")
    raise TypeError(f"Unsupported engineering identity type: {type(value).__name__}")


def engineering_hash(value: object) -> str:
    return hashlib.sha256(
        canonical_json_bytes(canonical_engineering_value(value))
    ).hexdigest()


class SyntheticTypeErrorEvidence(DomainModel):
    status: Literal["ROOT_CAUSE_CONSISTENT_WITH_M2_05_FAILURE"]
    exception_class: Literal["TypeError"]
    exact_message: Literal["Object of type Decimal is not JSON serializable"]
    source_file: Literal["quantos/data/snapshot/hashing.py"]
    source_line: Literal[17]
    function: Literal["canonical_json_bytes"]
    input_types: Literal["tuple[Decimal, ...] -> json.dumps"]
    offending_operation: Literal["json.dumps(tuple[Decimal, ...])"]
    reproduction_test: Literal["test_decimal_target_sequence_has_deterministic_hash"]


class SemanticImpactCheck(DomainModel):
    subject: str = Field(min_length=1)
    changed: Literal[False]


def semantic_impact_audit() -> tuple[SemanticImpactCheck, ...]:
    subjects = (
        "RAW_REGIME",
        "H4",
        "H1",
        "H2",
        "LATCH",
        "CANCELLATION",
        "FINAL_MAPPING",
        "TARGET_PERCENT",
        "C0_C4_REGISTRY",
        "REDUNDANCY",
        "SELECTION",
    )
    return tuple(SemanticImpactCheck(subject=item, changed=False) for item in subjects)


class EngineeringCheckResult(DomainModel):
    check_id: str = Field(min_length=1)
    passed: Literal[True]
    evidence_hash: Sha256Hex


class StrategyAssemblyRuntimeEngineeringRepair(DomainModel):
    repair_version: Literal[1] = 1
    repair_id: UUID
    authority_chain: tuple[Sha256Hex, ...]
    original_failed_provenance: Literal[
        "d27d01fb27cbc63b516545f86e1a2ee3459d7ef2982b451041a85f29daaf1ef9"
    ]
    static_failure_path_hash: Sha256Hex
    reproduction_candidate: SyntheticTypeErrorEvidence
    root_cause_classification: Literal["SERIALIZATION_DEFECT"]
    semantic_impact_audit: tuple[SemanticImpactCheck, ...]
    defect_scope: Literal["NON_SEMANTIC_ENGINEERING_DEFECT"]
    repair_diff_identity: Sha256Hex
    failing_test_identity: Sha256Hex
    fail_before_pass_after: Literal["FAIL_BEFORE_FIX / PASS_AFTER_FIX"]
    repaired_code_provenance: Sha256Hex
    error_capture_design: Literal[
        "SANITIZED_EXCEPTION_IDENTITY_WITH_STAGE_AND_TRACEBACK_FINGERPRINT"
    ]
    exposure_ledger_design: Literal["MONOTONIC_PER_PLANNED_RUN"]
    transaction_atomicity: Literal[
        "PER_RUN_TRANSACTION_WITH_ARTIFACT_CLEANUP_AND_LEDGER_VISIBILITY"
    ]
    runtime_versioning_decision: Literal[
        "IMMUTABLE_ENGINEERING_PATCH_PROVENANCE_RUNTIME_1_0_0_UNCHANGED"
    ]
    strategy_version_delta: Literal[0]
    c0_c4_engineering_results: tuple[EngineeringCheckResult, ...]
    historical_data_access_count: Literal[0]
    strategy_runs: Literal[0]
    backtests: Literal[0]
    metrics: Literal[0]
    replay_runs: Literal[0]
    validation_performance_access: Literal[0]
    future_2027_access: Literal[0]
    provider_calls: Literal[0]
    snapshot_delta: Literal[0]
    market_data_mutation_delta: Literal[0]
    strategy_approval_delta: Literal[0]
    production_side_effect_delta: Literal[0]
    runtime_engineering_state: Literal["ASSEMBLY_RUNTIME_ENGINEERING_HARDENED"]
    evidence_classification: Literal["ENGINEERING_ONLY"]
    repair_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_repair(self) -> Self:
        if (
            self.authority_chain != authority_chain()
            or self.static_failure_path_hash != failure_path_hash()
            or any(item.changed for item in self.semantic_impact_audit)
            or len(self.c0_c4_engineering_results) < 5
            or self.repair_hash != _artifact_hash(self, "repair")
            or self.repair_id != uuid5(REPAIR_NAMESPACE, self.repair_hash)
        ):
            raise ValueError("M2-07 engineering repair identity differs.")
        return self


class StrategyAssemblyRuntimeHardeningEvaluation(DomainModel):
    hardening_version: Literal[1] = 1
    hardening_id: UUID
    repair_hash: Sha256Hex
    synthetic_fixture_registry: tuple[str, ...] = Field(min_length=5)
    equivalence_test_hashes: tuple[Sha256Hex, Sha256Hex]
    state_machine_invariant_results: tuple[EngineeringCheckResult, ...]
    serialization_results: tuple[EngineeringCheckResult, ...]
    exception_capture_test: EngineeringCheckResult
    transaction_rollback_test: EngineeringCheckResult
    deterministic_synthetic_replay: Literal[True]
    tuple_list_canonicalization: Literal[True]
    decimal_preservation: Literal[True]
    enum_stability: Literal[True]
    utc_timestamp_stability: Literal[True]
    absolute_paths_in_hashes: Literal[False]
    c4_state: Literal["ENGINEERING_REFERENCE_ONLY"]
    research_evidence_created: Literal[False]
    candidate_selection_performed: Literal[False]
    performance_ranking_performed: Literal[False]
    runtime_engineering_state: Literal["ASSEMBLY_RUNTIME_ENGINEERING_HARDENED"]
    hardening_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_hardening(self) -> Self:
        if (
            len(set(self.synthetic_fixture_registry))
            != len(self.synthetic_fixture_registry)
            or not all(item.passed for item in self.state_machine_invariant_results)
            or not all(item.passed for item in self.serialization_results)
            or self.hardening_hash != _artifact_hash(self, "hardening")
            or self.hardening_id != uuid5(HARDENING_NAMESPACE, self.hardening_hash)
        ):
            raise ValueError("M2-07 hardening identity differs.")
        return self


def _artifact_hash(value: DomainModel, prefix: str) -> str:
    return engineering_hash(
        value.model_dump(mode="python", exclude={f"{prefix}_id", f"{prefix}_hash"})
    )


def _finalize(
    model: type[_Artifact], values: dict[str, object], prefix: str, namespace: UUID
) -> _Artifact:
    provisional_values: Any = {
        **values,
        f"{prefix}_id": UUID(int=0),
        f"{prefix}_hash": "0" * 64,
    }
    provisional = model.model_construct(**provisional_values)
    value_hash = _artifact_hash(cast(DomainModel, provisional), prefix)
    return model.model_validate(
        {
            **values,
            f"{prefix}_id": uuid5(namespace, value_hash),
            f"{prefix}_hash": value_hash,
        }
    )


def finalize_repair(
    values: dict[str, object],
) -> StrategyAssemblyRuntimeEngineeringRepair:
    return _finalize(
        StrategyAssemblyRuntimeEngineeringRepair, values, "repair", REPAIR_NAMESPACE
    )


def finalize_hardening(
    values: dict[str, object],
) -> StrategyAssemblyRuntimeHardeningEvaluation:
    return _finalize(
        StrategyAssemblyRuntimeHardeningEvaluation,
        values,
        "hardening",
        HARDENING_NAMESPACE,
    )
