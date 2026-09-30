"""Immutable M3 closure and M4 execution-handoff governance artifacts."""

from __future__ import annotations

import os
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import BaseModel, ValidationError, model_validator

from quantos.core.models import Order, Trade
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.portfolio.models import portfolio_semantic_hash
from quantos.risk.execution_handoff import ExecutionAuthorizationEnvelope

M3_06_ARCHITECTURE_HASH = (
    "dd8e810b81f2b6ff77337b2208cddc6d8e8c999deb38d465b663b3568b231548"
)
M3_06_EVALUATION_HASH = (
    "a91541cbf6dd89aabc6a5110e45fa164c5e30f35c479ee37dc80bb367822799d"
)
M3_06_ELIGIBILITY_HASH = (
    "86745d8a84781738af62ae896f904deee247ae456aa9c12f32d0c34d00bed5f9"
)
M3_07_ARCHITECTURE_HASH = (
    "3309cd9573422fbfff424b71d69d29ec71e1c19837da2e7846583f68190b6866"
)
M3_07_EVALUATION_HASH = (
    "160c459c63f79e6d1939d29c712422e89509c43e9885b5a33211abd4e40ec749"
)
M3_07_DECISION_HASH = (
    "3ddd13898d8fc2792575d84c0c76ca334fc09e5e9bc13e4327ea73bc98c45cf7"
)
M3_07_READINESS_HASH = (
    "c26fc37bf3656b05697677e2b9f4ae2544ef3c76675c20f20ed28ff536b70ded"
)

CLOSURE_NAMESPACE = UUID("3a6f5600-3e12-5300-b45d-0076b41575ca")
HANDOFF_NAMESPACE = UUID("c47ceec3-edfb-531c-8fd2-141451cf589c")
DECISION_NAMESPACE = UUID("6364ecc0-edf7-5d5b-acf2-27addf3b9436")
GAP_NAMESPACE = UUID("79cf4c97-a8db-59a6-976a-39afd9e1001d")

_Artifact = TypeVar("_Artifact", bound=DomainModel)
_Model = TypeVar("_Model", bound=BaseModel)


class TraceabilityGapSeverity(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"


class TraceabilityGap(DomainModel):
    gap_code: str
    description: str
    downstream_impact: str
    severity: TraceabilityGapSeverity
    recommended_m4_milestone: str
    resolved: Literal[False] = False


class ZeroExecutionAudit(DomainModel):
    production_order_intents: Literal[0] = 0
    production_risk_decisions: Literal[0] = 0
    production_orders: Literal[0] = 0
    production_trades: Literal[0] = 0
    broker_calls: Literal[0] = 0
    provider_calls: Literal[0] = 0
    paper_actions: Literal[0] = 0
    live_actions: Literal[0] = 0
    strategy_approvals: Literal[0] = 0
    research_access: Literal[0] = 0
    future_2027_access: Literal[0] = 0


class M3ToM4TraceabilityGapRegistry(DomainModel):
    gap_registry_id: UUID
    gaps: tuple[TraceabilityGap, ...]
    all_gaps_unresolved: Literal[True]
    historical_models_modified: Literal[False]
    gap_registry_hash: Sha256Hex

    @classmethod
    def create(cls) -> M3ToM4TraceabilityGapRegistry:
        gaps = (
            TraceabilityGap(
                gap_code="ORDER_INTENT_STRATEGY_VERSION_NOT_EXPLICIT",
                description="OrderIntent lacks explicit strategy_version.",
                downstream_impact="Execution audit cannot use one direct field.",
                severity=TraceabilityGapSeverity.HIGH,
                recommended_m4_milestone="M4-01",
            ),
            TraceabilityGap(
                gap_code="ORDER_RISK_AUTHORITY_NOT_EXPLICIT",
                description="Order lacks explicit risk_decision_id/authorization_id.",
                downstream_impact="Order authorization lineage needs explicit fields.",
                severity=TraceabilityGapSeverity.HIGH,
                recommended_m4_milestone="M4-01",
            ),
            TraceabilityGap(
                gap_code="TRADE_UPSTREAM_LINKAGE_INCOMPLETE",
                description="Trade lacks complete upstream authorization lineage.",
                downstream_impact="Fill-to-authorization audit needs explicit linkage.",
                severity=TraceabilityGapSeverity.HIGH,
                recommended_m4_milestone="M4-02",
            ),
            TraceabilityGap(
                gap_code="EXECUTION_REQUEST_ID_ABSENT",
                description="Execution request identity is not yet defined.",
                downstream_impact="Future idempotency needs a stable request identity.",
                severity=TraceabilityGapSeverity.HIGH,
                recommended_m4_milestone="M4-01",
            ),
            TraceabilityGap(
                gap_code="BROKER_CLIENT_ORDER_ID_FUTURE",
                description="Broker/client-order identity has not been selected.",
                downstream_impact="Ack-loss recovery awaits broker-neutral identity.",
                severity=TraceabilityGapSeverity.MEDIUM,
                recommended_m4_milestone="M4-03",
            ),
        )
        return _finalize(
            cls,
            {
                "gaps": gaps,
                "all_gaps_unresolved": True,
                "historical_models_modified": False,
            },
            "gap_registry",
            GAP_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_registry(self) -> Self:
        required = {
            "ORDER_INTENT_STRATEGY_VERSION_NOT_EXPLICIT",
            "ORDER_RISK_AUTHORITY_NOT_EXPLICIT",
            "TRADE_UPSTREAM_LINKAGE_INCOMPLETE",
        }
        if not required.issubset({item.gap_code for item in self.gaps}):
            raise ValueError("required M3-to-M4 traceability gaps are absent")
        _validate(self, "gap_registry", GAP_NAMESPACE)
        return self


class M3PortfolioRiskEngineeringClosure(DomainModel):
    closure_id: UUID
    upstream_hashes: tuple[Sha256Hex, ...]
    component_states: tuple[str, ...]
    authority_chain: tuple[str, ...]
    portfolio_state: Literal["DURABLE_ACCOUNTING_AND_VALUATION_READY"]
    risk_state: Literal["VERSIONED_RISK_AND_LIMIT_FRAMEWORK_READY"]
    authorization_state: Literal["DURABLE_SINGLE_USE_LEDGER_READY"]
    recovery_state: Literal["M3_PORTFOLIO_RISK_RECOVERY_READY"]
    unresolved_items: tuple[str, ...]
    zero_execution_audit: ZeroExecutionAudit
    migration: Literal["NONE"]
    m3_final_state: Literal["M3_PORTFOLIO_RISK_ENGINEERING_COMPLETE"]
    overall_state: Literal["M3_ENGINEERING_COMPLETE_READY_FOR_EXECUTION_LAYER"]
    closure_hash: Sha256Hex

    @classmethod
    def create(cls) -> M3PortfolioRiskEngineeringClosure:
        return _finalize(
            cls,
            {
                "upstream_hashes": (
                    M3_06_ARCHITECTURE_HASH,
                    M3_06_EVALUATION_HASH,
                    M3_06_ELIGIBILITY_HASH,
                    M3_07_ARCHITECTURE_HASH,
                    M3_07_EVALUATION_HASH,
                    M3_07_DECISION_HASH,
                    M3_07_READINESS_HASH,
                ),
                "component_states": (
                    "M3_PORTFOLIO_RISK_FOUNDATION_READY",
                    "M3_PORTFOLIO_VALUATION_ENGINE_READY",
                    "M3_PORTFOLIO_TRADE_ACCOUNTING_READY",
                    "M3_CORE_RISK_ENGINE_READY",
                    "M3_VERSIONED_RISK_LIMIT_FRAMEWORK_READY",
                    "M3_RISK_AUTHORIZATION_LEDGER_READY",
                    "M3_PORTFOLIO_RISK_RECOVERY_READY",
                ),
                "authority_chain": (
                    "Strategy",
                    "OrderIntent",
                    "RiskEngine",
                    "RiskEvaluation",
                    "RiskDecision",
                    "RiskAuthorizationRecord",
                    "ExecutionEligibilityCheck",
                    "FutureExecutionEngine",
                ),
                "portfolio_state": "DURABLE_ACCOUNTING_AND_VALUATION_READY",
                "risk_state": "VERSIONED_RISK_AND_LIMIT_FRAMEWORK_READY",
                "authorization_state": "DURABLE_SINGLE_USE_LEDGER_READY",
                "recovery_state": "M3_PORTFOLIO_RISK_RECOVERY_READY",
                "unresolved_items": (
                    "KILL_SWITCH_AUTHORIZATION_REVOCATION_POLICY_UNRESOLVED",
                    "M3_TO_M4_TRACEABILITY_GAPS_UNRESOLVED",
                    "EXECUTION_ENVIRONMENT_AUTHORIZATION_NOT_GRANTED",
                ),
                "zero_execution_audit": ZeroExecutionAudit(),
                "migration": "NONE",
                "m3_final_state": "M3_PORTFOLIO_RISK_ENGINEERING_COMPLETE",
                "overall_state": (
                    "M3_ENGINEERING_COMPLETE_READY_FOR_EXECUTION_LAYER"
                ),
            },
            "closure",
            CLOSURE_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_closure(self) -> Self:
        if self.upstream_hashes != _upstream_hashes():
            raise ValueError("M3 closure upstream authority differs")
        _validate(self, "closure", CLOSURE_NAMESPACE)
        return self


class M3ToM4ExecutionHandoff(DomainModel):
    handoff_id: UUID
    source_closure_hash: Sha256Hex
    traceability_gap_registry_hash: Sha256Hex
    only_legal_execution_authority: Literal[
        "DURABLE_CURRENTLY_ELIGIBLE_RISK_AUTHORIZATION_RECORD"
    ]
    envelope_schema_hash: Sha256Hex
    eligibility_rules: tuple[str, ...]
    consumption_contract: Literal["ATOMIC_SINGLE_USE_AVAILABLE_TO_CONSUMED"]
    future_atomicity_requirement: Literal[
        "CONSUME_AUTHORIZATION_PLUS_CREATE_EXECUTION_FACT_ONE_SAFE_BOUNDARY"
    ]
    m4_initial_modules: tuple[str, ...]
    order_domain_model: Literal["REUSE_QUANTOS_CORE_ORDER"]
    trade_domain_model: Literal["REUSE_QUANTOS_CORE_TRADE"]
    order_schema_hash: Sha256Hex
    trade_schema_hash: Sha256Hex
    current_execution_environment: Literal["DISABLED"]
    human_authorization: Literal["NOT_GRANTED"]
    paper_authorization: Literal["NOT_GRANTED"]
    live_authorization: Literal["NOT_GRANTED"]
    kill_switch_handoff: tuple[str, ...]
    broker_design: Literal["BROKER_INDEPENDENT_NO_PROVIDER_SELECTED"]
    m4_readiness: Literal["READY_FOR_M4_EXECUTION_ENGINEERING"]
    handoff_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        closure: M3PortfolioRiskEngineeringClosure,
        gaps: M3ToM4TraceabilityGapRegistry,
    ) -> M3ToM4ExecutionHandoff:
        return _finalize(
            cls,
            {
                "source_closure_hash": closure.closure_hash,
                "traceability_gap_registry_hash": gaps.gap_registry_hash,
                "only_legal_execution_authority": (
                    "DURABLE_CURRENTLY_ELIGIBLE_RISK_AUTHORIZATION_RECORD"
                ),
                "envelope_schema_hash": _schema_hash(
                    ExecutionAuthorizationEnvelope
                ),
                "eligibility_rules": (
                    "persisted_and_audit_linked",
                    "intent_policy_accounting_valuation_market_operational_bound",
                    "not_revoked_not_expired_not_consumed",
                    "current_authority_matches",
                    "recovery_ready_and_ledger_available",
                    "cache_never_authorizes",
                ),
                "consumption_contract": (
                    "ATOMIC_SINGLE_USE_AVAILABLE_TO_CONSUMED"
                ),
                "future_atomicity_requirement": (
                    "CONSUME_AUTHORIZATION_PLUS_CREATE_EXECUTION_FACT_ONE_SAFE_BOUNDARY"
                ),
                "m4_initial_modules": (
                    "ExecutionEngine",
                    "ExecutionRequest",
                    "ExecutionAuthorizationEnvelope",
                    "OrderFactory",
                    "OrderLifecycleService",
                    "BrokerAdapter",
                    "ExecutionRepository",
                    "ExecutionAuditRecord",
                ),
                "order_domain_model": "REUSE_QUANTOS_CORE_ORDER",
                "trade_domain_model": "REUSE_QUANTOS_CORE_TRADE",
                "order_schema_hash": _schema_hash(Order),
                "trade_schema_hash": _schema_hash(Trade),
                "current_execution_environment": "DISABLED",
                "human_authorization": "NOT_GRANTED",
                "paper_authorization": "NOT_GRANTED",
                "live_authorization": "NOT_GRANTED",
                "kill_switch_handoff": (
                    "STOP_NEW_ORDERS_RECHECK_BEFORE_CONSUMPTION",
                    "CANCEL_OPEN_ORDERS_FUTURE_EXECUTION_CONTROL",
                    "CLOSE_POSITIONS_FUTURE_EXECUTION_CONTROL",
                    "KILL_SWITCH_AUTHORIZATION_REVOCATION_POLICY_UNRESOLVED",
                ),
                "broker_design": "BROKER_INDEPENDENT_NO_PROVIDER_SELECTED",
                "m4_readiness": "READY_FOR_M4_EXECUTION_ENGINEERING",
            },
            "handoff",
            HANDOFF_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_handoff(self) -> Self:
        if (
            self.current_execution_environment != "DISABLED"
            or self.human_authorization != "NOT_GRANTED"
            or self.paper_authorization != "NOT_GRANTED"
            or self.live_authorization != "NOT_GRANTED"
        ):
            raise ValueError("M4 execution authorization was not granted")
        _validate(self, "handoff", HANDOFF_NAMESPACE)
        return self


class M3ExecutionBoundaryDecision(DomainModel):
    decision_id: UUID
    source_closure_hash: Sha256Hex
    handoff_hash: Sha256Hex
    in_memory_pass_is_authority: Literal[False]
    durable_authorization_required: Literal[True]
    authorization_single_use: Literal[True]
    current_authority_recheck_required: Literal[True]
    cache_authority_allowed: Literal[False]
    degraded_or_recovery_failure_blocks: Literal[True]
    human_paper_live_separate: Literal[True]
    execution_side_effects_enabled: Literal[False]
    decision_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        closure: M3PortfolioRiskEngineeringClosure,
        handoff: M3ToM4ExecutionHandoff,
    ) -> M3ExecutionBoundaryDecision:
        return _finalize(
            cls,
            {
                "source_closure_hash": closure.closure_hash,
                "handoff_hash": handoff.handoff_hash,
                "in_memory_pass_is_authority": False,
                "durable_authorization_required": True,
                "authorization_single_use": True,
                "current_authority_recheck_required": True,
                "cache_authority_allowed": False,
                "degraded_or_recovery_failure_blocks": True,
                "human_paper_live_separate": True,
                "execution_side_effects_enabled": False,
            },
            "decision",
            DECISION_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_decision(self) -> Self:
        _validate(self, "decision", DECISION_NAMESPACE)
        return self


class M3ExecutionHandoffArtifactError(RuntimeError):
    """Fail-closed M3-08 artifact integrity error."""


class M3ExecutionHandoffArtifactStore:
    """Append-only storage for the ordered four-artifact M3-08 set."""

    _NAMES = (
        "m3_portfolio_risk_engineering_closure.json",
        "m3_to_m4_execution_handoff.json",
        "m3_execution_boundary_decision.json",
        "m3_to_m4_traceability_gap_registry.json",
    )

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def paths(self) -> tuple[Path, ...]:
        return tuple(self._root / name for name in self._NAMES)

    def is_empty(self) -> bool:
        return not any(path.exists() for path in self.paths())

    def is_complete(self) -> bool:
        return all(path.is_file() for path in self.paths())

    def write_all(self, values: tuple[DomainModel, ...]) -> tuple[Path, ...]:
        if len(values) != 4:
            raise M3ExecutionHandoffArtifactError("M3-08 artifact count differs")
        if not self.is_empty() and not self.is_complete():
            raise M3ExecutionHandoffArtifactError("M3-08 partial artifact set")
        for path, value in zip(self.paths(), values, strict=True):
            _write(self._root, path, value)
        return self.paths()

    def load_all(self) -> tuple[
        M3PortfolioRiskEngineeringClosure,
        M3ToM4ExecutionHandoff,
        M3ExecutionBoundaryDecision,
        M3ToM4TraceabilityGapRegistry,
    ]:
        values = (
            _load(self._root, self.paths()[0], M3PortfolioRiskEngineeringClosure),
            _load(self._root, self.paths()[1], M3ToM4ExecutionHandoff),
            _load(self._root, self.paths()[2], M3ExecutionBoundaryDecision),
            _load(self._root, self.paths()[3], M3ToM4TraceabilityGapRegistry),
        )
        closure, handoff, decision, gaps = values
        if (
            handoff.source_closure_hash != closure.closure_hash
            or handoff.traceability_gap_registry_hash != gaps.gap_registry_hash
            or decision.source_closure_hash != closure.closure_hash
            or decision.handoff_hash != handoff.handoff_hash
        ):
            raise M3ExecutionHandoffArtifactError("M3-08 artifact chain differs")
        return values


def create_m3_execution_handoff_artifacts() -> tuple[
    M3PortfolioRiskEngineeringClosure,
    M3ToM4ExecutionHandoff,
    M3ExecutionBoundaryDecision,
    M3ToM4TraceabilityGapRegistry,
]:
    closure = M3PortfolioRiskEngineeringClosure.create()
    gaps = M3ToM4TraceabilityGapRegistry.create()
    handoff = M3ToM4ExecutionHandoff.create(closure, gaps)
    decision = M3ExecutionBoundaryDecision.create(closure, handoff)
    return closure, handoff, decision, gaps


def _upstream_hashes() -> tuple[str, ...]:
    return (
        M3_06_ARCHITECTURE_HASH,
        M3_06_EVALUATION_HASH,
        M3_06_ELIGIBILITY_HASH,
        M3_07_ARCHITECTURE_HASH,
        M3_07_EVALUATION_HASH,
        M3_07_DECISION_HASH,
        M3_07_READINESS_HASH,
    )


def _schema_hash(model: type[BaseModel]) -> str:
    return portfolio_semantic_hash(model.model_json_schema())


def _write(root: Path, path: Path, value: BaseModel) -> None:
    if not path.resolve().is_relative_to(root) or path.is_symlink():
        raise M3ExecutionHandoffArtifactError("Unsafe M3-08 artifact path")
    content = value.model_dump_json(indent=2).encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if not path.is_file() or path.read_bytes() != content:
            raise M3ExecutionHandoffArtifactError("M3-08 artifact conflict")
        return
    staging = path.with_suffix(".tmp")
    try:
        with staging.open("xb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(staging, path)
    except OSError as error:
        raise M3ExecutionHandoffArtifactError("M3-08 artifact write failed") from error


def _load(root: Path, path: Path, model: type[_Model]) -> _Model:
    if (
        not path.resolve().is_relative_to(root)
        or path.is_symlink()
        or not path.is_file()
    ):
        raise M3ExecutionHandoffArtifactError("M3-08 artifact absent or unsafe")
    try:
        return model.model_validate_json(path.read_bytes())
    except (OSError, ValidationError, ValueError) as error:
        raise M3ExecutionHandoffArtifactError(
            "M3-08 artifact integrity failure"
        ) from error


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
        raise ValueError(f"M3-08 {prefix} identity differs")
