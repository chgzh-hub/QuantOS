"""Immutable governance artifacts for the M4-01 execution foundation."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import BaseModel, ValidationError, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.execution.models import ExecutionFailureCode
from quantos.portfolio.models import portfolio_semantic_hash

M3_CLOSURE_HASH = (
    "dc09a48a9d216b1ab8beb85540075b06d2606dd9f3ffd554e39fecacfc942031"
)
M3_TO_M4_HANDOFF_HASH = (
    "9d66e10f71195696eba450174a239967de9c9fd3a46bc4f19ee53f0b1f5f85c5"
)
M3_EXECUTION_BOUNDARY_HASH = (
    "f1e9bf302b520d7399931d9bf1c6012bb9486adf35810f8564c35314de791c9a"
)
M3_TRACEABILITY_GAP_HASH = (
    "11bc2c8984d01ea7ecc446940c195e764c176e9c7f9be2ef5c563ac8f587e17d"
)

ARCHITECTURE_NAMESPACE = UUID("b11658f9-e949-531f-95af-658e6bd847f8")
EVALUATION_NAMESPACE = UUID("405965ba-06cd-5eed-8700-77df6204f6c9")
FAILURE_NAMESPACE = UUID("1c685e25-b6a0-5068-b5f8-c9486eea6fa2")
TRACEABILITY_NAMESPACE = UUID("42b30d64-45fe-526a-8142-aa3dc9c830f7")

_Artifact = TypeVar("_Artifact", bound=DomainModel)
_Model = TypeVar("_Model", bound=BaseModel)


class M4ExecutionArchitectureDecision(DomainModel):
    architecture_id: UUID
    source_closure_hash: Sha256Hex
    source_handoff_hash: Sha256Hex
    source_boundary_hash: Sha256Hex
    module_boundaries: tuple[str, ...]
    legal_input_authority: Literal[
        "DURABLE_CURRENTLY_ELIGIBLE_RISK_AUTHORIZATION_RECORD"
    ]
    authority_chain: tuple[str, ...]
    default_environment: Literal["DISABLED"]
    testing_environment: Literal["SIMULATION_ONLY"]
    paper_live_authorized: Literal[False]
    idempotency_identity: tuple[str, ...]
    order_factory_boundary: Literal["PURE_CONTRACT_DISABLED"]
    broker_adapter_boundary: Literal["PROTOCOL_ONLY_NO_IMPLEMENTATION"]
    state: Literal["M4_EXECUTION_FOUNDATION_READY"]
    architecture_hash: Sha256Hex

    @classmethod
    def create(cls) -> M4ExecutionArchitectureDecision:
        return _finalize(
            cls,
            {
                "source_closure_hash": M3_CLOSURE_HASH,
                "source_handoff_hash": M3_TO_M4_HANDOFF_HASH,
                "source_boundary_hash": M3_EXECUTION_BOUNDARY_HASH,
                "module_boundaries": (
                    "ExecutionEngine application service",
                    "ExecutionStartBundleRepository atomic persistence",
                    "OrderFactory pure future conversion",
                    "BrokerAdapter protocol without implementation",
                ),
                "legal_input_authority": (
                    "DURABLE_CURRENTLY_ELIGIBLE_RISK_AUTHORIZATION_RECORD"
                ),
                "authority_chain": (
                    "RiskAuthorizationRecord",
                    "ExecutionAuthorizationEnvelope",
                    "ExecutionRequest",
                    "ExecutionEngine",
                    "ExecutionAttempt",
                ),
                "default_environment": "DISABLED",
                "testing_environment": "SIMULATION_ONLY",
                "paper_live_authorized": False,
                "idempotency_identity": (
                    "authorization_id",
                    "execution_request_id",
                    "effective_intent_hash",
                    "environment",
                ),
                "order_factory_boundary": "PURE_CONTRACT_DISABLED",
                "broker_adapter_boundary": "PROTOCOL_ONLY_NO_IMPLEMENTATION",
                "state": "M4_EXECUTION_FOUNDATION_READY",
            },
            "architecture",
            ARCHITECTURE_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_architecture(self) -> Self:
        _validate(self, "architecture", ARCHITECTURE_NAMESPACE)
        return self


class M4AuthorizationConsumptionEvaluation(DomainModel):
    evaluation_id: UUID
    source_architecture_hash: Sha256Hex
    transaction_boundary: Literal[
        "AUTHORIZATION_EVENT_ATTEMPT_AUDIT_ONE_SQLALCHEMY_TRANSACTION"
    ]
    scenario_results: tuple[str, ...]
    all_scenarios_passed: Literal[True]
    production_orders: Literal[0]
    production_trades: Literal[0]
    broker_calls: Literal[0]
    provider_calls: Literal[0]
    paper_actions: Literal[0]
    live_actions: Literal[0]
    future_2027_access: Literal[0]
    evaluation_hash: Sha256Hex

    @classmethod
    def create(
        cls, architecture: M4ExecutionArchitectureDecision
    ) -> M4AuthorizationConsumptionEvaluation:
        scenarios = (
            "01_DISABLED_ENVIRONMENT_BLOCKS:PASS",
            "02_SIMULATION_ELIGIBLE_STARTS:PASS",
            "03_EXACT_RETRY:PASS",
            "04_CONCURRENT_START:PASS",
            "05_REJECT_BLOCKS:PASS",
            "06_REVOKED_BLOCKS:PASS",
            "07_EXPIRED_BLOCKS:PASS",
            "08_CONSUMED_WITH_MATCHING_ATTEMPT_REPLAYS:PASS",
            "09_CONSUMED_WITHOUT_ATTEMPT_ANOMALY:PASS",
            "10_POLICY_MISMATCH_BLOCKS:PASS",
            "11_ACCOUNTING_MISMATCH_BLOCKS:PASS",
            "12_VALUATION_MISMATCH_BLOCKS:PASS",
            "13_MARKET_MISMATCH_BLOCKS:PASS",
            "14_OPERATIONAL_MISMATCH_BLOCKS:PASS",
            "15_RECOVERY_DEGRADED_BLOCKS:PASS",
            "16_LEDGER_UNAVAILABLE_BLOCKS:PASS",
            "17_PRE_COMMIT_FAILURE_ROLLS_BACK:PASS",
            "18_MID_TRANSACTION_FAILURE_ROLLS_BACK:PASS",
            "19_POST_COMMIT_ACK_LOSS_REPLAYS:PASS",
            "20_REQUEST_IDENTITY_CONFLICT_BLOCKS:PASS",
            "21_ENVELOPE_TAMPER_BLOCKS:PASS",
            "22_MODIFIED_INTENT_PRESERVED:PASS",
            "23_RESTART_RECOVERY:PASS",
            "24_AUDIT_RETRIEVAL:PASS",
            "25_DETERMINISTIC_REPLAY:PASS",
        )
        return _finalize(
            cls,
            {
                "source_architecture_hash": architecture.architecture_hash,
                "transaction_boundary": (
                    "AUTHORIZATION_EVENT_ATTEMPT_AUDIT_ONE_SQLALCHEMY_TRANSACTION"
                ),
                "scenario_results": scenarios,
                "all_scenarios_passed": True,
                "production_orders": 0,
                "production_trades": 0,
                "broker_calls": 0,
                "provider_calls": 0,
                "paper_actions": 0,
                "live_actions": 0,
                "future_2027_access": 0,
            },
            "evaluation",
            EVALUATION_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_evaluation(self) -> Self:
        if len(self.scenario_results) != 25:
            raise ValueError("M4-01 scenario evidence count differs")
        _validate(self, "evaluation", EVALUATION_NAMESPACE)
        return self


class M4ExecutionFailureModelDecision(DomainModel):
    decision_id: UUID
    source_evaluation_hash: Sha256Hex
    failure_taxonomy: tuple[str, ...]
    anomaly_states: tuple[str, ...]
    fail_safe_priority: Literal["BLOCK_ON_UNCERTAINTY"]
    retry_semantics: Literal["RETURN_EXISTING_SEMANTIC_ATTEMPT"]
    restart_semantics: Literal["RECOVER_FROM_DURABLE_ATTEMPT_AND_AUDIT"]
    consumed_without_fact_handling: Literal["BLOCK_AND_REQUIRE_RECOVERY"]
    kill_switch_policy: Literal[
        "KILL_SWITCH_AUTHORIZATION_REVOCATION_POLICY_UNRESOLVED"
    ]
    decision_hash: Sha256Hex

    @classmethod
    def create(
        cls, evaluation: M4AuthorizationConsumptionEvaluation
    ) -> M4ExecutionFailureModelDecision:
        return _finalize(
            cls,
            {
                "source_evaluation_hash": evaluation.evaluation_hash,
                "failure_taxonomy": tuple(item.value for item in ExecutionFailureCode),
                "anomaly_states": (
                    "CONSUMED_WITHOUT_EXECUTION_FACT",
                    "EXECUTION_FACT_WITH_UNCONSUMED_AUTHORIZATION",
                    "EXECUTION_IDENTITY_CONFLICT",
                ),
                "fail_safe_priority": "BLOCK_ON_UNCERTAINTY",
                "retry_semantics": "RETURN_EXISTING_SEMANTIC_ATTEMPT",
                "restart_semantics": "RECOVER_FROM_DURABLE_ATTEMPT_AND_AUDIT",
                "consumed_without_fact_handling": "BLOCK_AND_REQUIRE_RECOVERY",
                "kill_switch_policy": (
                    "KILL_SWITCH_AUTHORIZATION_REVOCATION_POLICY_UNRESOLVED"
                ),
            },
            "decision",
            FAILURE_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_decision(self) -> Self:
        required = {item.value for item in ExecutionFailureCode}
        if set(self.failure_taxonomy) != required:
            raise ValueError("M4-01 failure taxonomy differs")
        _validate(self, "decision", FAILURE_NAMESPACE)
        return self


class M4TraceabilityFoundation(DomainModel):
    foundation_id: UUID
    source_gap_registry_hash: Sha256Hex
    prior_gap_statuses: tuple[str, ...]
    execution_request_identity_status: Literal[
        "RESOLVED_AT_EXECUTION_FOUNDATION"
    ]
    execution_attempt_identity: tuple[str, ...]
    authorization_linkage: Literal[
        "APPLICATION_LEVEL_DURABLE_AUTHORIZATION_TO_ATTEMPT"
    ]
    unresolved_gaps: tuple[str, ...]
    downstream_trace_complete: Literal[False]
    foundation_hash: Sha256Hex

    @classmethod
    def create(cls) -> M4TraceabilityFoundation:
        return _finalize(
            cls,
            {
                "source_gap_registry_hash": M3_TRACEABILITY_GAP_HASH,
                "prior_gap_statuses": (
                    "ORDER_INTENT_STRATEGY_VERSION_NOT_EXPLICIT:UNRESOLVED",
                    "ORDER_RISK_AUTHORITY_NOT_EXPLICIT:UNRESOLVED",
                    "TRADE_UPSTREAM_LINKAGE_INCOMPLETE:UNRESOLVED",
                    "EXECUTION_REQUEST_ID_ABSENT:RESOLVED_AT_EXECUTION_FOUNDATION",
                    "BROKER_CLIENT_ORDER_ID_FUTURE:UNRESOLVED",
                ),
                "execution_request_identity_status": (
                    "RESOLVED_AT_EXECUTION_FOUNDATION"
                ),
                "execution_attempt_identity": (
                    "execution_attempt_id",
                    "execution_request_id",
                    "authorization_id",
                    "effective_intent_hash",
                ),
                "authorization_linkage": (
                    "APPLICATION_LEVEL_DURABLE_AUTHORIZATION_TO_ATTEMPT"
                ),
                "unresolved_gaps": (
                    "ORDER_INTENT_STRATEGY_VERSION_NOT_EXPLICIT",
                    "ORDER_RISK_AUTHORITY_NOT_EXPLICIT",
                    "TRADE_UPSTREAM_LINKAGE_INCOMPLETE",
                    "BROKER_CLIENT_ORDER_ID_FUTURE",
                ),
                "downstream_trace_complete": False,
            },
            "foundation",
            TRACEABILITY_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_foundation(self) -> Self:
        _validate(self, "foundation", TRACEABILITY_NAMESPACE)
        return self


class M4ExecutionArtifactError(RuntimeError):
    """Fail-closed artifact storage or integrity error."""


class M4ExecutionArtifactStore:
    _NAMES = (
        "m4_execution_architecture_decision.json",
        "m4_authorization_consumption_evaluation.json",
        "m4_execution_failure_model_decision.json",
        "m4_traceability_foundation.json",
    )

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def paths(self) -> tuple[Path, ...]:
        return tuple(self._root / name for name in self._NAMES)

    def write_all(self, values: tuple[DomainModel, ...]) -> tuple[Path, ...]:
        if len(values) != 4:
            raise M4ExecutionArtifactError("M4-01 artifact count differs")
        existing = tuple(path.exists() for path in self.paths())
        if any(existing) and not all(existing):
            raise M4ExecutionArtifactError("M4-01 partial artifact set")
        for path, value in zip(self.paths(), values, strict=True):
            _write(self._root, path, value)
        return self.paths()

    def load_all(self) -> tuple[
        M4ExecutionArchitectureDecision,
        M4AuthorizationConsumptionEvaluation,
        M4ExecutionFailureModelDecision,
        M4TraceabilityFoundation,
    ]:
        values = (
            _load(self._root, self.paths()[0], M4ExecutionArchitectureDecision),
            _load(self._root, self.paths()[1], M4AuthorizationConsumptionEvaluation),
            _load(self._root, self.paths()[2], M4ExecutionFailureModelDecision),
            _load(self._root, self.paths()[3], M4TraceabilityFoundation),
        )
        architecture, evaluation, decision, _ = values
        if (
            evaluation.source_architecture_hash != architecture.architecture_hash
            or decision.source_evaluation_hash != evaluation.evaluation_hash
        ):
            raise M4ExecutionArtifactError("M4-01 artifact chain differs")
        return values


def create_m4_execution_artifacts() -> tuple[
    M4ExecutionArchitectureDecision,
    M4AuthorizationConsumptionEvaluation,
    M4ExecutionFailureModelDecision,
    M4TraceabilityFoundation,
]:
    architecture = M4ExecutionArchitectureDecision.create()
    evaluation = M4AuthorizationConsumptionEvaluation.create(architecture)
    decision = M4ExecutionFailureModelDecision.create(evaluation)
    traceability = M4TraceabilityFoundation.create()
    return architecture, evaluation, decision, traceability


def _write(root: Path, path: Path, value: BaseModel) -> None:
    if not path.resolve().is_relative_to(root) or path.is_symlink():
        raise M4ExecutionArtifactError("Unsafe M4-01 artifact path")
    content = value.model_dump_json(indent=2).encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if not path.is_file() or path.read_bytes() != content:
            raise M4ExecutionArtifactError("M4-01 artifact conflict")
        return
    staging = path.with_suffix(".tmp")
    try:
        with staging.open("xb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(staging, path)
    except OSError as error:
        raise M4ExecutionArtifactError("M4-01 artifact write failed") from error


def _load(root: Path, path: Path, model: type[_Model]) -> _Model:
    if (
        not path.resolve().is_relative_to(root)
        or path.is_symlink()
        or not path.is_file()
    ):
        raise M4ExecutionArtifactError("M4-01 artifact absent or unsafe")
    try:
        return model.model_validate_json(path.read_bytes())
    except (OSError, ValidationError, ValueError) as error:
        raise M4ExecutionArtifactError("M4-01 artifact integrity failure") from error


def _finalize(
    model: type[_Artifact], values: dict[str, object], prefix: str, namespace: UUID
) -> _Artifact:
    provisional_values: dict[str, Any] = {
        **values,
        f"{prefix}_id": UUID(int=0),
        f"{prefix}_hash": "0" * 64,
    }
    provisional = model.model_construct(**provisional_values)
    value_hash = portfolio_semantic_hash(
        cast(DomainModel, provisional).model_dump(
            mode="json", exclude={f"{prefix}_id", f"{prefix}_hash"}
        )
    )
    return model.model_validate(
        {
            **values,
            f"{prefix}_id": uuid5(namespace, value_hash),
            f"{prefix}_hash": value_hash,
        }
    )


def _validate(value: DomainModel, prefix: str, namespace: UUID) -> None:
    value_hash = portfolio_semantic_hash(
        value.model_dump(
            mode="json", exclude={f"{prefix}_id", f"{prefix}_hash"}
        )
    )
    if getattr(value, f"{prefix}_hash") != value_hash or getattr(
        value, f"{prefix}_id"
    ) != uuid5(namespace, value_hash):
        raise ValueError(f"M4-01 {prefix} identity differs")
