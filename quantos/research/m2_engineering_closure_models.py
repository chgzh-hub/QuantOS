"""Immutable M2-08 engineering closure and M3 handoff contracts."""

from __future__ import annotations

import hashlib
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.models import OrderIntent, PortfolioSnapshot, Position, RiskDecision
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.data.snapshot.hashing import canonical_json_bytes

M2_CLOSURE_NAMESPACE = UUID("2f26a43d-790c-58a7-af19-ac87db55f34c")
M3_HANDOFF_NAMESPACE = UUID("b8e3f294-62a7-5fd3-a567-5d6a14f54dc5")

M1_TO_M2_HANDOFF_HASH = (
    "cc6cb1631309d016546d15c848bbb7e012625361b08ff6e7ab55ac9ed05fc118"
)
M2_01_DECISION_HASH = "3c7bda7df841a0738644166f2be33e66d3964dadebdf1f05647c83a83ff1b6b7"
M2_01_SEMANTIC_SPECIFICATION_HASH = (
    "6495a87f912be8e8259e57b2cba81ec6ea9a41c7ff6bfa51874b656a452653bc"
)
M2_02_ORIGINAL_PROTOCOL_HASH = (
    "a873246a549ffccb0703a1837acb2633ee2e3548c915044fba75a4c85a172ac0"
)
M2_04_AMENDMENT_HASH = (
    "04a5553451ba5238ca64e5112a29d3a121f604503a835bd0be84185ef9b9cac9"
)
M2_04_EFFECTIVE_PROTOCOL_HASH = (
    "5841f7a389601933e97e5f96f76b07c65e4c190c4cf8a85b3dca8cd5e0199474"
)
M2_05R_EXPOSURE_AUDIT_HASH = (
    "5285a3f8486be400391084155d933fa677a8a71e695444365150453fb8317bf1"
)
M2_05R_RECOVERY_DECISION_HASH = (
    "65fd48b1af99d35f481e5f44ca3e2383d2259a18398c2ab3051347b5ad17ffae"
)
M2_06_FAILURE_SYNTHESIS_HASH = (
    "2b9137140717f1b6e7ac5c02b9ba99b1414f1bf27d005199e7866665ed00ded9"
)
M2_06_NEW_RESEARCH_DESIGN_HASH = (
    "e3c876d3a64d33cbf5dac69f4bcd2305b4903243f37f9b14248d78943fe31154"
)
M2_07_ENGINEERING_PROVENANCE_HASH = (
    "5f2747b30733fe9a8083aba58cb85282cdad07488c3a09f5c11bf4f742d90967"
)
M2_07_REPAIR_HASH = "6514119db8ce5c8f09520d16418c30563d1f8fd47612abeb9cfb71bda1e12048"
M2_07_HARDENING_HASH = (
    "52066d4dc5e9026e88c6ecbbc9574cbca8d55c89182d1dee409870e6d32d627f"
)

_Artifact = TypeVar("_Artifact", bound=DomainModel)


class AuthorityReference(DomainModel):
    """One immutable link in the M2 authority chain."""

    authority: str = Field(min_length=1)
    artifact_hash: Sha256Hex


def authority_chain() -> tuple[AuthorityReference, ...]:
    """Return the complete ordered authority chain required by M2-08."""

    return tuple(
        AuthorityReference(authority=name, artifact_hash=value)
        for name, value in (
            ("M1_TO_M2_HANDOFF", M1_TO_M2_HANDOFF_HASH),
            ("M2_01_ARCHITECTURE_DECISION", M2_01_DECISION_HASH),
            (
                "M2_01_SEMANTIC_SPECIFICATION",
                M2_01_SEMANTIC_SPECIFICATION_HASH,
            ),
            ("M2_02_ORIGINAL_PROTOCOL", M2_02_ORIGINAL_PROTOCOL_HASH),
            ("M2_04_REDUNDANCY_AMENDMENT", M2_04_AMENDMENT_HASH),
            ("M2_04_EFFECTIVE_PROTOCOL", M2_04_EFFECTIVE_PROTOCOL_HASH),
            ("M2_05R_EXPOSURE_AUDIT", M2_05R_EXPOSURE_AUDIT_HASH),
            ("M2_05R_RECOVERY_DECISION", M2_05R_RECOVERY_DECISION_HASH),
            ("M2_06_FAILURE_SYNTHESIS", M2_06_FAILURE_SYNTHESIS_HASH),
            ("M2_06_NEW_RESEARCH_DESIGN", M2_06_NEW_RESEARCH_DESIGN_HASH),
            ("M2_07_ENGINEERING_PROVENANCE", M2_07_ENGINEERING_PROVENANCE_HASH),
            ("M2_07_REPAIR", M2_07_REPAIR_HASH),
            ("M2_07_HARDENING", M2_07_HARDENING_HASH),
        )
    )


class HistoricalDatasetGovernance(DomainModel):
    """Dataset status recorded without reading market or performance data."""

    period: str = Field(min_length=1)
    role: str = Field(min_length=1)
    observation_state: str = Field(min_length=1)
    m2_08_access: Literal["AUTHORITY_METADATA_ONLY", "NO_ACCESS"]


def historical_dataset_governance() -> tuple[HistoricalDatasetGovernance, ...]:
    return (
        HistoricalDatasetGovernance(
            period="2010-2017",
            role="ASSEMBLY_DEVELOPMENT_AUTHORITY",
            observation_state="OBSERVED / NOT_REUSABLE_AS_CLEAN_RESEARCH_DATA",
            m2_08_access="AUTHORITY_METADATA_ONLY",
        ),
        HistoricalDatasetGovernance(
            period="2018-2021",
            role="VALIDATION_AUTHORITY",
            observation_state="OBSERVED / NOT_REUSABLE_AS_CLEAN_VALIDATION_DATA",
            m2_08_access="AUTHORITY_METADATA_ONLY",
        ),
        HistoricalDatasetGovernance(
            period="2027",
            role="PROTECTED_FUTURE_STRATEGY_LEVEL_HOLDOUT_CANDIDATE",
            observation_state="NOT_FETCHED / NOT_OBSERVED",
            m2_08_access="NO_ACCESS",
        ),
    )


class StrategyBoundaryFreeze(DomainModel):
    """Frozen application boundary, not an execution implementation."""

    canonical_path: tuple[
        Literal["Strategy"],
        Literal["Signal / State"],
        Literal["OrderIntent"],
        Literal["RiskEngine"],
        Literal["ExecutionEngine"],
        Literal["BrokerAdapter"],
    ]
    strategy_terminal_output: Literal["OrderIntent"]
    prohibited_strategy_actions: tuple[
        Literal["CALL_BROKER"],
        Literal["PLACE_ORDER"],
        Literal["BYPASS_RISK_ENGINE"],
        Literal["MUTATE_PORTFOLIO"],
        Literal["CREATE_ORDER"],
        Literal["CREATE_TRADE"],
    ]
    interfaces_frozen: Literal[True]


def strategy_boundary_freeze() -> StrategyBoundaryFreeze:
    return StrategyBoundaryFreeze(
        canonical_path=(
            "Strategy",
            "Signal / State",
            "OrderIntent",
            "RiskEngine",
            "ExecutionEngine",
            "BrokerAdapter",
        ),
        strategy_terminal_output="OrderIntent",
        prohibited_strategy_actions=(
            "CALL_BROKER",
            "PLACE_ORDER",
            "BYPASS_RISK_ENGINE",
            "MUTATE_PORTFOLIO",
            "CREATE_ORDER",
            "CREATE_TRADE",
        ),
        interfaces_frozen=True,
    )


class ZeroExecutionAudit(DomainModel):
    """Explicit proof obligations for this architecture-only milestone."""

    strategy_runs: Literal[0]
    backtests: Literal[0]
    metrics: Literal[0]
    replay_runs: Literal[0]
    provider_calls: Literal[0]
    snapshot_delta: Literal[0]
    signal_production: Literal[0]
    order_intent_production: Literal[0]
    risk_decision_production: Literal[0]
    order_production: Literal[0]
    trade_production: Literal[0]
    approval_delta: Literal[0]
    paper_delta: Literal[0]
    live_delta: Literal[0]
    future_2027_access: Literal[0]


def zero_execution_audit() -> ZeroExecutionAudit:
    return ZeroExecutionAudit(
        strategy_runs=0,
        backtests=0,
        metrics=0,
        replay_runs=0,
        provider_calls=0,
        snapshot_delta=0,
        signal_production=0,
        order_intent_production=0,
        risk_decision_production=0,
        order_production=0,
        trade_production=0,
        approval_delta=0,
        paper_delta=0,
        live_delta=0,
        future_2027_access=0,
    )


class StrategyAssemblyEngineeringClosure(DomainModel):
    """Append-only M2 research-preserving engineering closure."""

    closure_version: Literal[1] = 1
    closure_id: UUID
    authority_chain: tuple[AuthorityReference, ...]
    research_state: Literal["M2_ASSEMBLY_RESEARCH_CYCLE_1_CLOSED"]
    engineering_state: Literal["M2_ASSEMBLY_ENGINEERING_COMPLETE"]
    overall_state: Literal["M2_ENGINEERING_COMPLETE_RESEARCH_DEFERRED"]
    runtime_identity: Literal["simple_trend_filter_assembled_target_percent@1.0.0"]
    runtime_role: Literal["ENGINEERING_REFERENCE_RUNTIME"]
    engineering_provenance_hash: Sha256Hex
    repair_hash: Sha256Hex
    hardening_hash: Sha256Hex
    c4_role: Literal["ENGINEERING_REFERENCE_ONLY"]
    c4_reason: Literal["MAXIMAL_INTEGRATION_SURFACE_REFERENCE"]
    empirically_selected_assembly_candidate: None
    dataset_governance: tuple[HistoricalDatasetGovernance, ...]
    future_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    future_2027_access: Literal[0]
    interface_freeze: StrategyBoundaryFreeze
    zero_execution_audit: ZeroExecutionAudit
    deterministic_artifacts: Literal[True]
    research_boundary_preserved: Literal[True]
    handoff_defined: Literal[True]
    closure_state: Literal["M2_ENGINEERING_CLOSED"]
    closure_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        engineering_provenance_hash: str,
        repair_hash: str,
        hardening_hash: str,
    ) -> StrategyAssemblyEngineeringClosure:
        if (
            engineering_provenance_hash != M2_07_ENGINEERING_PROVENANCE_HASH
            or repair_hash != M2_07_REPAIR_HASH
            or hardening_hash != M2_07_HARDENING_HASH
        ):
            raise ValueError("M2-07 engineering authority changed.")
        values: dict[str, object] = {
            "authority_chain": authority_chain(),
            "research_state": "M2_ASSEMBLY_RESEARCH_CYCLE_1_CLOSED",
            "engineering_state": "M2_ASSEMBLY_ENGINEERING_COMPLETE",
            "overall_state": "M2_ENGINEERING_COMPLETE_RESEARCH_DEFERRED",
            "runtime_identity": ("simple_trend_filter_assembled_target_percent@1.0.0"),
            "runtime_role": "ENGINEERING_REFERENCE_RUNTIME",
            "engineering_provenance_hash": engineering_provenance_hash,
            "repair_hash": repair_hash,
            "hardening_hash": hardening_hash,
            "c4_role": "ENGINEERING_REFERENCE_ONLY",
            "c4_reason": "MAXIMAL_INTEGRATION_SURFACE_REFERENCE",
            "empirically_selected_assembly_candidate": None,
            "dataset_governance": historical_dataset_governance(),
            "future_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "future_2027_access": 0,
            "interface_freeze": strategy_boundary_freeze(),
            "zero_execution_audit": zero_execution_audit(),
            "deterministic_artifacts": True,
            "research_boundary_preserved": True,
            "handoff_defined": True,
            "closure_state": "M2_ENGINEERING_CLOSED",
        }
        return _finalize(cls, values, "closure", M2_CLOSURE_NAMESPACE)

    @model_validator(mode="after")
    def validate_closure(self) -> Self:
        expected_hash = _artifact_hash(self, "closure")
        if (
            self.authority_chain != authority_chain()
            or self.dataset_governance != historical_dataset_governance()
            or self.interface_freeze != strategy_boundary_freeze()
            or self.zero_execution_audit != zero_execution_audit()
            or self.engineering_provenance_hash != M2_07_ENGINEERING_PROVENANCE_HASH
            or self.repair_hash != M2_07_REPAIR_HASH
            or self.hardening_hash != M2_07_HARDENING_HASH
            or self.empirically_selected_assembly_candidate is not None
            or self.closure_hash != expected_hash
            or self.closure_id != uuid5(M2_CLOSURE_NAMESPACE, expected_hash)
        ):
            raise ValueError("M2 engineering closure changed.")
        return self


class DomainModelIdentity(DomainModel):
    """A stable identity for one reused core domain contract."""

    model_name: str = Field(min_length=1)
    source_path: str = Field(min_length=1)
    schema_hash: Sha256Hex
    reused_without_parallel_model: Literal[True]


def _schema_hash(model: type[DomainModel]) -> str:
    return hashlib.sha256(canonical_json_bytes(model.model_json_schema())).hexdigest()


def domain_model_identities() -> tuple[DomainModelIdentity, ...]:
    rows: tuple[tuple[str, str, type[DomainModel]], ...] = (
        ("OrderIntent", "quantos/core/models/order.py", OrderIntent),
        ("PortfolioSnapshot", "quantos/core/models/portfolio.py", PortfolioSnapshot),
        ("Position", "quantos/core/models/position.py", Position),
        ("RiskDecision", "quantos/core/models/risk.py", RiskDecision),
    )
    return tuple(
        DomainModelIdentity(
            model_name=name,
            source_path=source_path,
            schema_hash=_schema_hash(model),
            reused_without_parallel_model=True,
        )
        for name, source_path, model in rows
    )


class TargetPercentContract(DomainModel):
    final_on_target_percent: Literal["1"]
    final_off_target_percent: Literal["0"]
    strategy_proposes: Literal["DESIRED_TARGET"]
    downstream_responsibilities: tuple[
        Literal["TARGET_TO_CURRENT_QUANTITY_DELTA"],
        Literal["CASH_FEASIBILITY"],
        Literal["LEVERAGE_CHECKS"],
        Literal["CONCENTRATION_CHECKS"],
        Literal["RISK_LIMITS"],
        Literal["ORDER_SLICING"],
        Literal["BROKER_EXECUTION"],
    ]


def target_percent_contract() -> TargetPercentContract:
    return TargetPercentContract(
        final_on_target_percent="1",
        final_off_target_percent="0",
        strategy_proposes="DESIRED_TARGET",
        downstream_responsibilities=(
            "TARGET_TO_CURRENT_QUANTITY_DELTA",
            "CASH_FEASIBILITY",
            "LEVERAGE_CHECKS",
            "CONCENTRATION_CHECKS",
            "RISK_LIMITS",
            "ORDER_SLICING",
            "BROKER_EXECUTION",
        ),
    )


class RiskRuleCategory(DomainModel):
    category: Literal[
        "POSITION_EXPOSURE", "CAPITAL", "ORDER", "PORTFOLIO", "OPERATIONAL"
    ]
    reserved_rules: tuple[str, ...] = Field(min_length=1)


def initial_risk_rule_categories() -> tuple[RiskRuleCategory, ...]:
    return (
        RiskRuleCategory(
            category="POSITION_EXPOSURE",
            reserved_rules=(
                "max position size",
                "max target percent",
                "gross exposure",
                "net exposure",
            ),
        ),
        RiskRuleCategory(
            category="CAPITAL",
            reserved_rules=("sufficient cash", "no leverage current policy"),
        ),
        RiskRuleCategory(
            category="ORDER",
            reserved_rules=(
                "quantity positive",
                "price sanity",
                "duplicate intent",
                "stale intent",
            ),
        ),
        RiskRuleCategory(
            category="PORTFOLIO",
            reserved_rules=(
                "concentration",
                "symbol availability",
                "current holdings consistency",
            ),
        ),
        RiskRuleCategory(
            category="OPERATIONAL",
            reserved_rules=("kill switch", "trading state", "strategy permission"),
        ),
    )


class M2ToM3PortfolioRiskHandoff(DomainModel):
    """Frozen architecture requirements for M3; no RiskEngine implementation."""

    handoff_version: Literal[1] = 1
    handoff_id: UUID
    source_m2_closure_hash: Sha256Hex
    strategy_boundary: StrategyBoundaryFreeze
    reused_domain_models: tuple[DomainModelIdentity, ...]
    order_intent_supported_types: tuple[
        Literal["QUANTITY"],
        Literal["TARGET_POSITION"],
        Literal["TARGET_PERCENT"],
    ]
    order_intent_contract_fields: tuple[str, ...]
    target_percent_contract: TargetPercentContract
    portfolio_responsibilities: tuple[str, ...]
    portfolio_prohibitions: tuple[str, ...]
    risk_engine_responsibilities: tuple[str, ...]
    risk_decision_semantics: tuple[str, str, str]
    non_bypassable_risk: Literal[True]
    execution_requires_bound_risk_decision: Literal[True]
    rejected_intent_may_execute: Literal[False]
    human_approval_boundary: Literal[
        "HIGHER_LEVEL_GOVERNANCE_NO_AI_SYSTEM_OR_AUTOMATION_AUTO_APPROVAL"
    ]
    strategy_approval_delta: Literal[0]
    paper_live_delta: Literal[0]
    kill_switch_placeholders: tuple[
        Literal["STOP_NEW_ORDERS"],
        Literal["CANCEL_OPEN_ORDERS"],
        Literal["CLOSE_POSITIONS"],
    ]
    kill_switch_broker_actions_implemented: Literal[False]
    current_policy_constraints: tuple[
        Literal["LONG_ONLY"],
        Literal["CASH_ONLY"],
        Literal["NO_LEVERAGE"],
        Literal["NO_SHORT"],
    ]
    current_policy_is_domain_capability_limit: Literal[False]
    preserved_position_semantics: tuple[
        Literal["LONG_QUANTITY_GTE_ZERO"],
        Literal["SHORT_QUANTITY_LTE_ZERO"],
        Literal["NET_SIGNED_QUANTITY"],
    ]
    financial_numeric_policy: Literal["DECIMAL_NO_SILENT_BINARY_FLOAT_CONVERSION"]
    third_party_float_policy: Literal["EXPLICIT_ADAPTER_BOUNDARY_CONVERSION_WITH_AUDIT"]
    time_policy: Literal["TIMEZONE_AWARE_UTC_AND_LEGAL_MONOTONIC_LIFECYCLE"]
    idempotency_requirements: tuple[str, str, str, str]
    traceability_chain: tuple[str, str, str, str, str, str]
    required_correlation_identities: tuple[str, str, str, str, str, str]
    m3_traceability_gaps: tuple[str, ...]
    event_bus_role: Literal["IN_PROCESS_NOTIFICATION_ONLY"]
    domain_truth_role: Literal["DOMAIN_MODELS_AND_AUTHORIZED_SERVICES"]
    persistent_audit_role: Literal["DATABASE_PERSISTENCE_NOT_EVENTBUS"]
    service_lifecycle_requirements: tuple[str, str, str, str]
    initial_module_boundaries: tuple[str, str, str, str, str, str]
    initial_risk_rule_categories: tuple[RiskRuleCategory, ...]
    arbitrary_production_thresholds_defined: Literal[False]
    risk_policy_requirements: tuple[str, str, str, str, str]
    risk_engine_determinism: Literal[
        "SAME_INTENT_PORTFOLIO_MARKET_POLICY_PRODUCES_SAME_DECISION"
    ]
    market_data_boundary: Literal[
        "APPROVED_MARKET_CONTEXT_ONLY_NO_PROVIDER_CALL_FROM_RISK_ENGINE"
    ]
    strategy_performance_dependency: Literal[False]
    synthetic_fixture_classification: Literal["ENGINEERING_ONLY"]
    empirically_selected_assembly_candidate: None
    m3_readiness_state: Literal["READY_FOR_M3_PORTFOLIO_RISK_ENGINEERING"]
    not_live_ready: Literal[True]
    not_strategy_approved: Literal[True]
    handoff_hash: Sha256Hex

    @classmethod
    def create(
        cls, closure: StrategyAssemblyEngineeringClosure
    ) -> M2ToM3PortfolioRiskHandoff:
        if (
            closure.research_state != "M2_ASSEMBLY_RESEARCH_CYCLE_1_CLOSED"
            or closure.engineering_state != "M2_ASSEMBLY_ENGINEERING_COMPLETE"
            or closure.empirically_selected_assembly_candidate is not None
        ):
            raise ValueError("M2 closure is not eligible for M3 handoff.")
        values: dict[str, object] = {
            "source_m2_closure_hash": closure.closure_hash,
            "strategy_boundary": strategy_boundary_freeze(),
            "reused_domain_models": domain_model_identities(),
            "order_intent_supported_types": (
                "QUANTITY",
                "TARGET_POSITION",
                "TARGET_PERCENT",
            ),
            "order_intent_contract_fields": (
                "order_intent_id",
                "strategy_id",
                "symbol",
                "side",
                "order_type",
                "intent_type",
                "created_at",
                "quantity",
                "target_quantity",
                "target_percent",
                "limit_price",
            ),
            "target_percent_contract": target_percent_contract(),
            "portfolio_responsibilities": (
                "current positions",
                "cash",
                "equity / NAV",
                "market value",
                "gross exposure",
                "net exposure",
                "realized PnL",
                "unrealized PnL",
                "position weights",
                "target-to-current delta inputs",
            ),
            "portfolio_prohibitions": (
                "strategy signal generation",
                "broker submission",
                "approval bypass",
            ),
            "risk_engine_responsibilities": (
                "evaluate every OrderIntent",
                "consume explicit Portfolio and approved Market context",
                "apply explicit versioned RiskPolicy",
                "produce one auditable RiskDecision",
                "block rejected intents from normal execution",
            ),
            "risk_decision_semantics": (
                "PASS: original intent may continue",
                "MODIFY: at least one modified field is explicit",
                "REJECT: intent must not enter normal execution",
            ),
            "non_bypassable_risk": True,
            "execution_requires_bound_risk_decision": True,
            "rejected_intent_may_execute": False,
            "human_approval_boundary": (
                "HIGHER_LEVEL_GOVERNANCE_NO_AI_SYSTEM_OR_AUTOMATION_AUTO_APPROVAL"
            ),
            "strategy_approval_delta": 0,
            "paper_live_delta": 0,
            "kill_switch_placeholders": (
                "STOP_NEW_ORDERS",
                "CANCEL_OPEN_ORDERS",
                "CLOSE_POSITIONS",
            ),
            "kill_switch_broker_actions_implemented": False,
            "current_policy_constraints": (
                "LONG_ONLY",
                "CASH_ONLY",
                "NO_LEVERAGE",
                "NO_SHORT",
            ),
            "current_policy_is_domain_capability_limit": False,
            "preserved_position_semantics": (
                "LONG_QUANTITY_GTE_ZERO",
                "SHORT_QUANTITY_LTE_ZERO",
                "NET_SIGNED_QUANTITY",
            ),
            "financial_numeric_policy": ("DECIMAL_NO_SILENT_BINARY_FLOAT_CONVERSION"),
            "third_party_float_policy": (
                "EXPLICIT_ADAPTER_BOUNDARY_CONVERSION_WITH_AUDIT"
            ),
            "time_policy": ("TIMEZONE_AWARE_UTC_AND_LEGAL_MONOTONIC_LIFECYCLE"),
            "idempotency_requirements": (
                "repeated OrderIntent handling has one effect",
                "repeated RiskEngine evaluation has one authorized effect",
                "process-interruption retry cannot duplicate execution",
                "duplicate Event delivery cannot duplicate execution",
            ),
            "traceability_chain": (
                "StrategyVersion",
                "Signal",
                "OrderIntent",
                "RiskDecision",
                "Order",
                "Trade",
            ),
            "required_correlation_identities": (
                "strategy_id",
                "strategy_version",
                "order_intent_id",
                "risk_decision_id",
                "order_id",
                "trade_id",
            ),
            "m3_traceability_gaps": (
                "OrderIntent has strategy_id but no explicit strategy_version field",
                (
                    "Order links order_intent_id but has no explicit "
                    "risk_decision_id field"
                ),
                "Trade links order_id but does not directly carry all upstream IDs",
            ),
            "event_bus_role": "IN_PROCESS_NOTIFICATION_ONLY",
            "domain_truth_role": "DOMAIN_MODELS_AND_AUTHORIZED_SERVICES",
            "persistent_audit_role": "DATABASE_PERSISTENCE_NOT_EVENTBUS",
            "service_lifecycle_requirements": (
                "start and stop",
                "idempotent lifecycle",
                "rollback startup failure",
                "best-effort shutdown",
            ),
            "initial_module_boundaries": (
                "PortfolioService",
                "RiskEngine",
                "RiskRule",
                "RiskContext",
                "RiskEvaluation",
                "IntentNormalizationService",
            ),
            "initial_risk_rule_categories": initial_risk_rule_categories(),
            "arbitrary_production_thresholds_defined": False,
            "risk_policy_requirements": (
                "explicit",
                "versioned",
                "deterministic",
                "auditable",
                "immutable after use with no hidden environment thresholds",
            ),
            "risk_engine_determinism": (
                "SAME_INTENT_PORTFOLIO_MARKET_POLICY_PRODUCES_SAME_DECISION"
            ),
            "market_data_boundary": (
                "APPROVED_MARKET_CONTEXT_ONLY_NO_PROVIDER_CALL_FROM_RISK_ENGINE"
            ),
            "strategy_performance_dependency": False,
            "synthetic_fixture_classification": "ENGINEERING_ONLY",
            "empirically_selected_assembly_candidate": None,
            "m3_readiness_state": "READY_FOR_M3_PORTFOLIO_RISK_ENGINEERING",
            "not_live_ready": True,
            "not_strategy_approved": True,
        }
        return _finalize(cls, values, "handoff", M3_HANDOFF_NAMESPACE)

    @model_validator(mode="after")
    def validate_handoff(self) -> Self:
        expected_hash = _artifact_hash(self, "handoff")
        if (
            self.strategy_boundary != strategy_boundary_freeze()
            or self.reused_domain_models != domain_model_identities()
            or self.target_percent_contract != target_percent_contract()
            or self.initial_risk_rule_categories != initial_risk_rule_categories()
            or self.arbitrary_production_thresholds_defined
            or self.strategy_performance_dependency
            or self.empirically_selected_assembly_candidate is not None
            or self.handoff_hash != expected_hash
            or self.handoff_id != uuid5(M3_HANDOFF_NAMESPACE, expected_hash)
        ):
            raise ValueError("M2-to-M3 Portfolio/Risk handoff changed.")
        return self


def _artifact_hash(value: DomainModel, prefix: str) -> str:
    return hashlib.sha256(
        canonical_json_bytes(
            value.model_dump(mode="json", exclude={f"{prefix}_id", f"{prefix}_hash"})
        )
    ).hexdigest()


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
