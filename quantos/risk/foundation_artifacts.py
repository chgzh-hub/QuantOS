"""Immutable M3-01 architecture, policy, and audit foundation artifacts."""

from __future__ import annotations

import hashlib
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import BaseModel, ValidationError, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.exceptions import ResearchProtocolError
from quantos.risk.enums import RiskRuleCategory
from quantos.risk.models import (
    M3TraceabilityGap,
    RiskAuditRecord,
    RiskContext,
    RiskEvaluation,
    RiskPolicy,
    RiskPolicyConstraints,
    domain_model_hash,
    traceability_gap_registry,
)
from quantos.risk.rules import initial_rules

M2_ENGINEERING_CLOSURE_HASH = (
    "a4034c8f70ecfa28776a1b9b3cfb45930bad1d9637f41cc9d39990b1a6b7d12a"
)
M2_TO_M3_HANDOFF_HASH = (
    "c20754330b5700ce8b7551421ef3be35c055be60bb6e1fedda5b6cd14ec178e9"
)
ARCHITECTURE_NAMESPACE = UUID("603c4b76-9000-53b3-9fc2-9757c07754fc")
POLICY_FOUNDATION_NAMESPACE = UUID("d4762daf-7b17-5943-be4f-c6955430cfec")
AUDIT_FOUNDATION_NAMESPACE = UUID("3ca0546c-485e-5998-87cc-48af9c66c8ea")
M3_01_CREATED_AT = datetime(2026, 9, 27, tzinfo=timezone.utc)

_Artifact = TypeVar("_Artifact", bound=DomainModel)
_Model = TypeVar("_Model", bound=BaseModel)


def _schema_hash(model: type[BaseModel]) -> str:
    return hashlib.sha256(canonical_json_bytes(model.model_json_schema())).hexdigest()


class ZeroProductionAudit(DomainModel):
    production_order_intents: Literal[0]
    production_risk_decisions: Literal[0]
    production_orders: Literal[0]
    production_trades: Literal[0]
    approvals: Literal[0]
    paper_actions: Literal[0]
    live_actions: Literal[0]
    provider_calls: Literal[0]
    future_2027_access: Literal[0]


def zero_production_audit() -> ZeroProductionAudit:
    return ZeroProductionAudit(
        production_order_intents=0,
        production_risk_decisions=0,
        production_orders=0,
        production_trades=0,
        approvals=0,
        paper_actions=0,
        live_actions=0,
        provider_calls=0,
        future_2027_access=0,
    )


class M3PortfolioRiskArchitectureDecision(DomainModel):
    architecture_version: Literal[1] = 1
    architecture_id: UUID
    m2_engineering_closure_hash: Sha256Hex
    m2_to_m3_handoff_hash: Sha256Hex
    module_boundaries: tuple[str, str, str, str, str, str]
    canonical_flow: tuple[str, str, str, str, str, str, str]
    prohibited_shortcuts: tuple[str, str, str]
    reused_domain_models: tuple[str, str, str, str, str]
    reused_infrastructure: tuple[str, str, str]
    portfolio_responsibilities: tuple[str, ...]
    risk_responsibilities: tuple[str, ...]
    execution_boundary: Literal[
        "ONLY_RISK_DECISION_BOUND_INTENT_MAY_REACH_EXECUTION_ENGINE"
    ]
    risk_engine_non_bypassable: Literal[True]
    machine_pass_is_human_or_live_approval: Literal[False]
    research_performance_dependency: Literal[False]
    database_migration: Literal["NONE"]
    zero_production_audit: ZeroProductionAudit
    readiness_state: Literal["M3_PORTFOLIO_RISK_FOUNDATION_READY"]
    architecture_hash: Sha256Hex

    @classmethod
    def create(cls) -> M3PortfolioRiskArchitectureDecision:
        values: dict[str, object] = {
            "m2_engineering_closure_hash": M2_ENGINEERING_CLOSURE_HASH,
            "m2_to_m3_handoff_hash": M2_TO_M3_HANDOFF_HASH,
            "module_boundaries": (
                "PortfolioService",
                "RiskEngine",
                "RiskRule",
                "RiskPolicy",
                "RiskContext / RiskEvaluation",
                "IntentNormalizationService",
            ),
            "canonical_flow": (
                "Strategy",
                "Signal / State",
                "OrderIntent",
                "RiskEngine",
                "RiskDecision",
                "ExecutionEngine",
                "BrokerAdapter",
            ),
            "prohibited_shortcuts": (
                "Strategy -> ExecutionEngine",
                "Strategy -> BrokerAdapter",
                "OrderIntent -> BrokerAdapter",
            ),
            "reused_domain_models": (
                "OrderIntent",
                "RiskDecision",
                "Position",
                "PortfolioSnapshot",
                "Event",
            ),
            "reused_infrastructure": (
                "EventBus",
                "ApplicationService",
                "ServiceManager",
            ),
            "portfolio_responsibilities": (
                "current positions",
                "cash",
                "equity / NAV",
                "market value",
                "realized and unrealized PnL",
                "gross and net exposure",
                "position weights",
                "target-to-current delta inputs",
            ),
            "risk_responsibilities": (
                "ordered deterministic rule evaluation",
                "fail-safe decision aggregation",
                "idempotent evaluation",
                "auditable RiskDecision production",
                "execution authorization boundary",
            ),
            "execution_boundary": (
                "ONLY_RISK_DECISION_BOUND_INTENT_MAY_REACH_EXECUTION_ENGINE"
            ),
            "risk_engine_non_bypassable": True,
            "machine_pass_is_human_or_live_approval": False,
            "research_performance_dependency": False,
            "database_migration": "NONE",
            "zero_production_audit": zero_production_audit(),
            "readiness_state": "M3_PORTFOLIO_RISK_FOUNDATION_READY",
        }
        return _finalize(cls, values, "architecture", ARCHITECTURE_NAMESPACE)

    @model_validator(mode="after")
    def validate_architecture(self) -> Self:
        expected = _artifact_hash(self, "architecture")
        if (
            self.m2_engineering_closure_hash != M2_ENGINEERING_CLOSURE_HASH
            or self.m2_to_m3_handoff_hash != M2_TO_M3_HANDOFF_HASH
            or self.zero_production_audit != zero_production_audit()
            or self.architecture_hash != expected
            or self.architecture_id != uuid5(ARCHITECTURE_NAMESPACE, expected)
        ):
            raise ValueError("M3 Portfolio/Risk architecture identity differs.")
        return self


def m3_testing_policy() -> RiskPolicy:
    rules = initial_rules()
    return RiskPolicy.create_testing(
        version="1.0.0",
        name="M3-01 threshold-free testing policy",
        rule_registry=tuple(rule.identity for rule in rules),
        constraints=RiskPolicyConstraints(
            long_only=True,
            cash_only=True,
            no_leverage=True,
            no_short=True,
            active_kill_switches=(),
        ),
        created_at=M3_01_CREATED_AT,
    )


class M3RiskPolicyFoundation(DomainModel):
    foundation_version: Literal[1] = 1
    foundation_id: UUID
    architecture_hash: Sha256Hex
    testing_policy: RiskPolicy
    risk_policy_schema_hash: Sha256Hex
    rule_interface: tuple[str, ...]
    rule_categories: tuple[RiskRuleCategory, ...]
    rule_order_explicit: Literal[True]
    aggregation_precedence: tuple[Literal["REJECT"], Literal["MODIFY"], Literal["PASS"]]
    modification_conflict_semantics: Literal[
        "DETECT_CONFLICT_AND_REJECT_NO_SILENT_OVERRIDE"
    ]
    kill_switches: tuple[
        Literal["STOP_NEW_ORDERS"],
        Literal["CANCEL_OPEN_ORDERS"],
        Literal["CLOSE_POSITIONS"],
    ]
    stop_new_orders_semantics: Literal[
        "NEW_ORDER_INTENT_CANNOT_RECEIVE_EXECUTABLE_PASS"
    ]
    arbitrary_production_thresholds_defined: Literal[False]
    hidden_environment_thresholds_allowed: Literal[False]
    fail_safe_default: Literal["NON_EXECUTABLE_REJECT"]
    broker_actions_implemented: Literal[False]
    foundation_hash: Sha256Hex

    @classmethod
    def create(
        cls, architecture: M3PortfolioRiskArchitectureDecision
    ) -> M3RiskPolicyFoundation:
        values: dict[str, object] = {
            "architecture_hash": architecture.architecture_hash,
            "testing_policy": m3_testing_policy(),
            "risk_policy_schema_hash": _schema_hash(RiskPolicy),
            "rule_interface": (
                "rule_id",
                "rule_version",
                "name",
                "category",
                "evaluate(context)",
                "deterministic result",
                "reason code",
                "optional modification",
                "audit metadata",
            ),
            "rule_categories": tuple(RiskRuleCategory),
            "rule_order_explicit": True,
            "aggregation_precedence": ("REJECT", "MODIFY", "PASS"),
            "modification_conflict_semantics": (
                "DETECT_CONFLICT_AND_REJECT_NO_SILENT_OVERRIDE"
            ),
            "kill_switches": (
                "STOP_NEW_ORDERS",
                "CANCEL_OPEN_ORDERS",
                "CLOSE_POSITIONS",
            ),
            "stop_new_orders_semantics": (
                "NEW_ORDER_INTENT_CANNOT_RECEIVE_EXECUTABLE_PASS"
            ),
            "arbitrary_production_thresholds_defined": False,
            "hidden_environment_thresholds_allowed": False,
            "fail_safe_default": "NON_EXECUTABLE_REJECT",
            "broker_actions_implemented": False,
        }
        return _finalize(cls, values, "foundation", POLICY_FOUNDATION_NAMESPACE)

    @model_validator(mode="after")
    def validate_foundation(self) -> Self:
        expected = _artifact_hash(self, "foundation")
        if (
            self.testing_policy != m3_testing_policy()
            or self.risk_policy_schema_hash != _schema_hash(RiskPolicy)
            or self.arbitrary_production_thresholds_defined
            or self.hidden_environment_thresholds_allowed
            or self.foundation_hash != expected
            or self.foundation_id != uuid5(POLICY_FOUNDATION_NAMESPACE, expected)
        ):
            raise ValueError("M3 RiskPolicy foundation identity differs.")
        return self


class M3RiskAuditFoundation(DomainModel):
    audit_version: Literal[1] = 1
    audit_id: UUID
    architecture_hash: Sha256Hex
    policy_foundation_hash: Sha256Hex
    risk_context_schema_hash: Sha256Hex
    risk_evaluation_schema_hash: Sha256Hex
    risk_audit_record_schema_hash: Sha256Hex
    traceability_chain: tuple[str, str, str, str, str, str, str]
    traceability_gaps: tuple[M3TraceabilityGap, ...]
    idempotency_material: tuple[str, str, str, str]
    audit_fields: tuple[str, ...]
    event_bus_role: Literal["IN_PROCESS_NOTIFICATION_ONLY"]
    persistence_truth: Literal["DOMAIN_AND_DATABASE_NOT_EVENTBUS"]
    deterministic_hashes: tuple[str, str, str]
    sensitive_payload_logging_allowed: Literal[False]
    future_2027_access: Literal[0]
    audit_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        architecture: M3PortfolioRiskArchitectureDecision,
        policy: M3RiskPolicyFoundation,
    ) -> M3RiskAuditFoundation:
        values: dict[str, object] = {
            "architecture_hash": architecture.architecture_hash,
            "policy_foundation_hash": policy.foundation_hash,
            "risk_context_schema_hash": _schema_hash(RiskContext),
            "risk_evaluation_schema_hash": _schema_hash(RiskEvaluation),
            "risk_audit_record_schema_hash": _schema_hash(RiskAuditRecord),
            "traceability_chain": (
                "StrategyVersion",
                "Signal",
                "OrderIntent",
                "RiskEvaluation",
                "RiskDecision",
                "Order",
                "Trade",
            ),
            "traceability_gaps": traceability_gap_registry(),
            "idempotency_material": (
                "order_intent_id",
                "policy identity/version/hash",
                "portfolio snapshot identity/hash",
                "approved market context identity/hash",
            ),
            "audit_fields": (
                "intent identity",
                "portfolio/context hash",
                "policy identity/version/hash",
                "ordered rule identities and outcomes",
                "reason codes and modifications",
                "final RiskDecision identity/outcome",
                "evaluation and audit hashes",
            ),
            "event_bus_role": "IN_PROCESS_NOTIFICATION_ONLY",
            "persistence_truth": "DOMAIN_AND_DATABASE_NOT_EVENTBUS",
            "deterministic_hashes": (
                "RiskPolicy",
                "RiskContext",
                "RiskEvaluation",
            ),
            "sensitive_payload_logging_allowed": False,
            "future_2027_access": 0,
        }
        return _finalize(cls, values, "audit", AUDIT_FOUNDATION_NAMESPACE)

    @model_validator(mode="after")
    def validate_audit_foundation(self) -> Self:
        expected = _artifact_hash(self, "audit")
        if (
            self.traceability_gaps != traceability_gap_registry()
            or self.risk_context_schema_hash != _schema_hash(RiskContext)
            or self.risk_evaluation_schema_hash != _schema_hash(RiskEvaluation)
            or self.risk_audit_record_schema_hash != _schema_hash(RiskAuditRecord)
            or self.audit_hash != expected
            or self.audit_id != uuid5(AUDIT_FOUNDATION_NAMESPACE, expected)
        ):
            raise ValueError("M3 Risk audit foundation identity differs.")
        return self


class M3PortfolioRiskFoundationStore:
    """Append-only storage for the three ordered M3-01 artifacts."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def architecture_path(self) -> Path:
        return self._root / "m3_portfolio_risk_architecture_decision.json"

    @property
    def policy_path(self) -> Path:
        return self._root / "m3_risk_policy_foundation.json"

    @property
    def audit_path(self) -> Path:
        return self._root / "m3_risk_audit_foundation.json"

    def is_empty(self) -> bool:
        return not any(path.exists() for path in self._paths())

    def is_complete(self) -> bool:
        return all(path.is_file() for path in self._paths())

    def write_architecture(self, value: M3PortfolioRiskArchitectureDecision) -> Path:
        return self._write(self.architecture_path, value)

    def write_policy(self, value: M3RiskPolicyFoundation) -> Path:
        if value.architecture_hash != self.load_architecture().architecture_hash:
            raise ResearchProtocolError("M3 policy references another architecture.")
        return self._write(self.policy_path, value)

    def write_audit(self, value: M3RiskAuditFoundation) -> Path:
        if (
            value.architecture_hash != self.load_architecture().architecture_hash
            or value.policy_foundation_hash != self.load_policy().foundation_hash
        ):
            raise ResearchProtocolError("M3 audit foundation authority differs.")
        return self._write(self.audit_path, value)

    def load_architecture(self) -> M3PortfolioRiskArchitectureDecision:
        return self._load(self.architecture_path, M3PortfolioRiskArchitectureDecision)

    def load_policy(self) -> M3RiskPolicyFoundation:
        value = self._load(self.policy_path, M3RiskPolicyFoundation)
        if value.architecture_hash != self.load_architecture().architecture_hash:
            raise ResearchProtocolError("Stored M3 policy authority differs.")
        return value

    def load_audit(self) -> M3RiskAuditFoundation:
        value = self._load(self.audit_path, M3RiskAuditFoundation)
        if (
            value.architecture_hash != self.load_architecture().architecture_hash
            or value.policy_foundation_hash != self.load_policy().foundation_hash
        ):
            raise ResearchProtocolError("Stored M3 audit authority differs.")
        return value

    def _paths(self) -> tuple[Path, Path, Path]:
        return self.architecture_path, self.policy_path, self.audit_path

    def _write(self, path: Path, value: BaseModel) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe M3-01 artifact path.")
        content = value.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if not path.is_file() or path.read_bytes() != content:
                raise ResearchProtocolError("M3-01 artifact identity conflict.")
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError("M3-01 artifact staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError("M3-01 artifact write failed.") from error
        return path

    def _load(self, path: Path, model: type[_Model]) -> _Model:
        resolved = path.resolve()
        if (
            not resolved.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError("M3-01 artifact is absent or unsafe.")
        try:
            return model.model_validate_json(path.read_bytes())
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "M3-01 artifact failed integrity validation."
            ) from error


def _artifact_hash(value: DomainModel, prefix: str) -> str:
    return domain_model_hash(value, exclude={f"{prefix}_id", f"{prefix}_hash"})


def _finalize(
    model: type[_Artifact],
    values: dict[str, object],
    prefix: str,
    namespace: UUID,
) -> _Artifact:
    provisional_values: dict[str, Any] = {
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
