"""Immutable M4-07 execution closure and M5 PAPER handoff artifacts."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import BaseModel, ValidationError, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.portfolio.models import portfolio_semantic_hash

NAMESPACES = tuple(
    UUID(value)
    for value in (
        "660d85b5-0949-576b-9c67-bbf943c1803a",
        "846525ff-e9e9-5844-a023-7f87064f706e",
        "3830c3c0-061b-5a89-929b-4c145a95cd60",
        "4e349bad-31f0-5b2b-b085-b5d27d977c57",
        "bb6aa2a0-108f-52de-a5fa-06d59faaf5ce",
    )
)

_Artifact = TypeVar("_Artifact", bound=DomainModel)
_Model = TypeVar("_Model", bound=BaseModel)


class M4MilestoneAuthority(DomainModel):
    milestone: str
    state: str
    migration: str
    artifact_hashes: tuple[Sha256Hex, Sha256Hex, Sha256Hex, Sha256Hex]


M4_AUTHORITIES = (
    M4MilestoneAuthority(
        milestone="M4-01",
        state="M4_EXECUTION_FOUNDATION_READY",
        migration="0010_execution_foundation",
        artifact_hashes=(
            "0a2bed5f01187b8f6d2472a8e04847db5641dd5554493a24a0c2067f05a870fe",
            "aa59d6d8b99af40b132a37af14545d91179de69a21af9f81e97e5425867b5375",
            "09e951b481f257f7e2926372af9b6a54cfd5ec78b276da1daab46e71b637018c",
            "d47fddce94a9f8e03b737f125666fa94c8d6ea12c2b2885dba61d535b701a84e",
        ),
    ),
    M4MilestoneAuthority(
        milestone="M4-02",
        state="M4_ORDER_LIFECYCLE_FOUNDATION_READY",
        migration="0011_order_lifecycle",
        artifact_hashes=(
            "f3fef14b6a9dade153d5b8218b3a5ac8f4dd17dc63575dc119af7610151a5a6b",
            "100d79712a2dad650ccc3b03bfbfb9a7c76aae8c79c83be7050a8ddee4fff77c",
            "bdb210cd07434c432613b21f9bb73eb7370cb32bd52da40bc7df388f1441957f",
            "de1b2d2cfd97057b240334af5422cc1046d255d1ac56cba6cf2c1068daa40722",
        ),
    ),
    M4MilestoneAuthority(
        milestone="M4-03",
        state="M4_BROKER_SUBMISSION_FOUNDATION_READY",
        migration="0012_broker_submission_foundation",
        artifact_hashes=(
            "a066e3378cbd81b43ba8b2081d9540467d42411161b6767737e237f16921e113",
            "86a6da4f238ab56438eb99dcb84f59e6fd5704844777073b1bfa0948032779ca",
            "7b360038a344f12b9f97fa393121cf2e6f49a4b78d70bb9c01b71ab945814d47",
            "9158cb09096a975db6b3f1e0df6a9baa23a445b7554245a501ecc17d47cf6901",
        ),
    ),
    M4MilestoneAuthority(
        milestone="M4-04",
        state="M4_FILL_TRADE_FOUNDATION_READY",
        migration="0013_fill_trade_foundation",
        artifact_hashes=(
            "e19dc751761794515b8b773f274053c51be154d1fbb5323532a06d953f661fd9",
            "95b0f365771d15e3527df8d4f3ba4a62fead7ac00b56e9c80e0acebce6087bc0",
            "47cc8860f1f9741146210d10089d5f291a3a58c626f226b1bc50044bcc6de22a",
            "27534dbf6b3b99ec0a4abec08631480397b8559b37f670a95de3442836b09f0f",
        ),
    ),
    M4MilestoneAuthority(
        milestone="M4-05",
        state="M4_CANCEL_RECONCILIATION_FOUNDATION_READY",
        migration="0014_cancel_reconciliation",
        artifact_hashes=(
            "cc35d622636e323633dc133823d62b20d591efa2c2f628c9f0773a87f08b969b",
            "a377c12090759deb863cfd895c1dbc3997e31ff037f9e2f5dce229101624cf9a",
            "73c7e0cbfc30261b70309c5ccb7435b54336b28c7f5b464ec5c2018acad45559",
            "d90fe0d7800338a3e26b0d99b572c4c0a494b818c8cb9f486efbd23fe5b9a588",
        ),
    ),
    M4MilestoneAuthority(
        milestone="M4-06",
        state="M4_EXECUTION_RECOVERY_READY",
        migration="0015_execution_recovery",
        artifact_hashes=(
            "1c093b4acfa457955c31f4a28c97062d110039f33f9fb8a97e78ed213f983e0b",
            "915032fc4c8f0622ac73b48388a88c2c34a544b103b51f10c380dbe9e4bf055d",
            "4df11cb47589efbfaf7e41b2ce4a4d98c92ad1a06b7cf32577110d490253f60c",
            "5aa06e6e92c78ad749ad361ad859dfb5adfcfd74dfb714a35c47886234e9ea86",
        ),
    ),
)

EXECUTION_CHAIN = (
    "Strategy",
    "OrderIntent",
    "RiskEngine",
    "RiskEvaluation",
    "RiskDecision",
    "RiskAuthorizationRecord",
    "ExecutionAuthorizationEnvelope",
    "ExecutionRequest",
    "ExecutionAttempt",
    "core Order",
    "BrokerSubmission",
    "BrokerOrderLink",
    "BrokerFillEvent",
    "core Trade",
    "PortfolioAccounting",
    "Cancellation",
    "Reconciliation",
    "Recovery",
)

APPLICATION_TRACE = (
    "RiskAuthorization",
    "ExecutionRequest",
    "ExecutionAttempt",
    "ExecutionOrderLink",
    "core Order",
    "client_order_id",
    "SubmissionRecord",
    "BrokerOrderLink",
    "BrokerFillEvent",
    "TradeExecutionLink",
    "core Trade",
    "PortfolioAccountingTransition",
    "Cancel/Reconciliation",
    "RecoveryAudit",
)

PAPER_ACTIVATION_PREREQUISITES = (
    "M4 execution engineering complete",
    "PaperBrokerAdapter implemented",
    "PaperExecutionPolicy versioned",
    "paper account identity configured",
    "paper market-data authority defined",
    "paper fill model defined",
    "paper cancellation semantics defined",
    "recovery tests pass",
    "versioned governance activation exists",
    "LIVE remains separately disabled",
)

REAL_BROKER_GAPS = (
    "actual broker selection absent",
    "broker authentication absent",
    "broker account identity absent",
    "real client-order-ID constraints unvalidated",
    "real broker fill-ID semantics unvalidated",
    "actual rate limits unvalidated",
    "cancel semantics unvalidated",
    "order status mapping unvalidated",
    "reconnect/session semantics unvalidated",
    "broker maintenance/outage behavior unvalidated",
    "real market-hours behavior unvalidated",
    "compliance/governance not evaluated",
)


class M4ReadinessItem(DomainModel):
    dimension: str
    status: str


M4_READINESS_MATRIX = tuple(
    M4ReadinessItem(dimension=dimension, status=status)
    for dimension, status in (
        ("authorization", "COMPLETE"),
        ("execution start", "COMPLETE"),
        ("Order creation", "COMPLETE"),
        ("lifecycle", "COMPLETE"),
        ("submission", "COMPLETE"),
        ("fill", "COMPLETE"),
        ("Trade", "COMPLETE"),
        ("accounting", "COMPLETE"),
        ("cancel", "COMPLETE"),
        ("reconciliation", "COMPLETE"),
        ("recovery", "COMPLETE"),
        ("traceability", "COMPLETE_WITH_RETAINED_CORE_GAPS"),
        ("Paper engineering readiness", "READY_TO_START"),
        ("PAPER enabled", "NO"),
        ("real broker readiness", "NOT_STARTED"),
        ("LIVE readiness", "NOT_EVALUATED_DISABLED"),
    )
)


class ZeroClosureSideEffects(DomainModel):
    production_orders: Literal[0] = 0
    production_trades: Literal[0] = 0
    real_broker_calls: Literal[0] = 0
    paper_actions: Literal[0] = 0
    live_actions: Literal[0] = 0
    provider_calls: Literal[0] = 0
    broker_credentials: Literal[0] = 0
    research_actions: Literal[0] = 0
    future_2027_access: Literal[0] = 0


class M4ExecutionEngineeringClosure(DomainModel):
    closure_id: UUID
    authorities: tuple[M4MilestoneAuthority, ...]
    execution_chain: tuple[str, ...]
    broker_neutral: Literal[True]
    durable_authorization_only: Literal[True]
    single_use_authorization: Literal[True]
    core_order_reused: Literal[True]
    core_trade_reused: Literal[True]
    migration_head: Literal["0015_execution_recovery"]
    migration_added: Literal[False]
    final_test_status: Literal["PASS"]
    readiness_matrix: tuple[M4ReadinessItem, ...]
    zero_side_effects: ZeroClosureSideEffects
    unresolved_gaps: tuple[str, ...]
    state: Literal["M4_EXECUTION_ENGINEERING_COMPLETE"]
    overall: Literal["M4_ENGINEERING_COMPLETE_READY_FOR_PAPER_LAYER"]
    paper_enabled: Literal[False]
    live_enabled: Literal[False]
    closure_hash: Sha256Hex

    @classmethod
    def create(cls) -> M4ExecutionEngineeringClosure:
        return _finish(
            cls,
            {
                "authorities": M4_AUTHORITIES,
                "execution_chain": EXECUTION_CHAIN,
                "broker_neutral": True,
                "durable_authorization_only": True,
                "single_use_authorization": True,
                "core_order_reused": True,
                "core_trade_reused": True,
                "migration_head": "0015_execution_recovery",
                "migration_added": False,
                "final_test_status": "PASS",
                "readiness_matrix": M4_READINESS_MATRIX,
                "zero_side_effects": ZeroClosureSideEffects(),
                "unresolved_gaps": (
                    "OrderIntent strategy_version application provenance only",
                    "core Order authorization field absent",
                    "core Trade upstream execution fields absent",
                    "real broker identity and semantics unvalidated",
                ),
                "state": "M4_EXECUTION_ENGINEERING_COMPLETE",
                "overall": "M4_ENGINEERING_COMPLETE_READY_FOR_PAPER_LAYER",
                "paper_enabled": False,
                "live_enabled": False,
            },
            "closure",
            NAMESPACES[0],
        )

    @model_validator(mode="after")
    def validate_artifact(self) -> Self:
        if self.authorities != M4_AUTHORITIES:
            raise ValueError("M4 authority manifest differs")
        _check(self, "closure", NAMESPACES[0])
        return self


class M4ToM5PaperTradingHandoff(DomainModel):
    handoff_id: UUID
    closure_hash: Sha256Hex
    adapter_contract: tuple[str, ...]
    reuse_requirements: tuple[str, ...]
    forbidden_duplicate_stack: tuple[str, ...]
    market_data_boundary: Literal["EXPLICIT_PAPER_MARKET_AUTHORITY_REQUIRED"]
    paper_account_identity: Literal["OPAQUE_NON_CREDENTIAL_IDENTITY_REQUIRED"]
    paper_execution_policy_requirements: tuple[str, ...]
    adapter_externalization: Literal["VENUE_OUTCOMES_ONLY_NO_DOMAIN_MUTATION"]
    fill_model_requirement: Literal["VERSIONED_REPRODUCIBLE_MODEL_REQUIRED"]
    recovery_requirement: Literal["REUSE_M4_EXECUTION_RECOVERY"]
    environment_rules: tuple[str, ...]
    initial_module_boundaries: tuple[str, ...]
    unresolved_gaps: tuple[str, ...]
    readiness: Literal["READY_FOR_M5_PAPER_TRADING_ENGINEERING"]
    paper_enabled: Literal[False]
    live_enabled: Literal[False]
    handoff_hash: Sha256Hex

    @classmethod
    def create(
        cls, closure: M4ExecutionEngineeringClosure
    ) -> M4ToM5PaperTradingHandoff:
        return _finish(
            cls,
            {
                "closure_hash": closure.closure_hash,
                "adapter_contract": (
                    "submit_order",
                    "get_order_status",
                    "cancel_order",
                    "M4 strong BrokerFillEvent contract",
                ),
                "reuse_requirements": (
                    "RiskAuthorization",
                    "ExecutionEngine",
                    "ExecutionRequest",
                    "core Order",
                    "OrderLifecycleService",
                    "core Trade",
                    "PortfolioAccountingEngine",
                    "M4 cancellation and recovery",
                    "client_order_id and strong fill identity",
                ),
                "forbidden_duplicate_stack": (
                    "PaperExecutionEngine",
                    "PaperOrderLifecycleService",
                    "PaperRiskEngine",
                    "PaperPortfolioAccountingEngine",
                    "PaperOrder economic truth",
                    "PaperTrade economic truth",
                ),
                "market_data_boundary": "EXPLICIT_PAPER_MARKET_AUTHORITY_REQUIRED",
                "paper_account_identity": "OPAQUE_NON_CREDENTIAL_IDENTITY_REQUIRED",
                "paper_execution_policy_requirements": (
                    "adapter identity",
                    "PAPER environment",
                    "fill model identity",
                    "latency model identity",
                    "commission model identity",
                    "slippage and execution assumptions",
                    "supported order vocabulary",
                    "cancellation semantics",
                    "explicit deterministic or seeded randomness policy",
                    "immutable policy hash",
                ),
                "adapter_externalization": "VENUE_OUTCOMES_ONLY_NO_DOMAIN_MUTATION",
                "fill_model_requirement": "VERSIONED_REPRODUCIBLE_MODEL_REQUIRED",
                "recovery_requirement": "REUSE_M4_EXECUTION_RECOVERY",
                "environment_rules": (
                    "default DISABLED",
                    "engineering SIMULATION only",
                    "PAPER requires separate versioned activation",
                    "LIVE remains independently disabled",
                    "environment variables cannot escalate authority",
                ),
                "initial_module_boundaries": (
                    "PaperBrokerAdapter",
                    "PaperAccount",
                    "PaperExecutionPolicy",
                    "PaperFillModel",
                    "PaperLatencyModel",
                    "PaperCommissionModel",
                    "PaperMarketContext",
                    "PaperExecutionScenario",
                    "PaperReadinessService",
                    "PaperGovernanceActivation",
                ),
                "unresolved_gaps": closure.unresolved_gaps,
                "readiness": "READY_FOR_M5_PAPER_TRADING_ENGINEERING",
                "paper_enabled": False,
                "live_enabled": False,
            },
            "handoff",
            NAMESPACES[1],
        )

    @model_validator(mode="after")
    def validate_artifact(self) -> Self:
        _check(self, "handoff", NAMESPACES[1])
        return self


class M4PaperEnablementGovernanceDecision(DomainModel):
    decision_id: UUID
    handoff_hash: Sha256Hex
    paper_enabled_now: Literal[False]
    activation_prerequisites: tuple[str, ...]
    environment_variable_escalation_allowed: Literal[False]
    explicit_versioned_authority_required: Literal[True]
    activation_separate_from_implementation: Literal[True]
    live_authorization_separate: Literal[True]
    no_invented_paper_economics: Literal[True]
    deterministic_randomness_requirement: Literal[
        "EXPLICIT_SEED_MODEL_VERSION_AND_SCENARIO_IDENTITY"
    ]
    decision_hash: Sha256Hex

    @classmethod
    def create(
        cls, handoff: M4ToM5PaperTradingHandoff
    ) -> M4PaperEnablementGovernanceDecision:
        return _finish(
            cls,
            {
                "handoff_hash": handoff.handoff_hash,
                "paper_enabled_now": False,
                "activation_prerequisites": PAPER_ACTIVATION_PREREQUISITES,
                "environment_variable_escalation_allowed": False,
                "explicit_versioned_authority_required": True,
                "activation_separate_from_implementation": True,
                "live_authorization_separate": True,
                "no_invented_paper_economics": True,
                "deterministic_randomness_requirement": (
                    "EXPLICIT_SEED_MODEL_VERSION_AND_SCENARIO_IDENTITY"
                ),
            },
            "decision",
            NAMESPACES[2],
        )

    @model_validator(mode="after")
    def validate_artifact(self) -> Self:
        if self.activation_prerequisites != PAPER_ACTIVATION_PREREQUISITES:
            raise ValueError("PAPER activation prerequisites differ")
        _check(self, "decision", NAMESPACES[2])
        return self


class M4RealBrokerGapRegistry(DomainModel):
    registry_id: UUID
    closure_hash: Sha256Hex
    integration_status: Literal["NOT_STARTED"]
    identity_status: Literal["UNVALIDATED"]
    credential_status: Literal["ABSENT"]
    live_readiness: Literal["NOT_EVALUATED"]
    gaps: tuple[str, ...]
    fake_broker_validated: tuple[str, ...]
    remains_unknown: tuple[str, ...]
    registry_hash: Sha256Hex

    @classmethod
    def create(cls, closure: M4ExecutionEngineeringClosure) -> M4RealBrokerGapRegistry:
        return _finish(
            cls,
            {
                "closure_hash": closure.closure_hash,
                "integration_status": "NOT_STARTED",
                "identity_status": "UNVALIDATED",
                "credential_status": "ABSENT",
                "live_readiness": "NOT_EVALUATED",
                "gaps": REAL_BROKER_GAPS,
                "fake_broker_validated": (
                    "broker-neutral protocol behavior",
                    "idempotency",
                    "acknowledgement ambiguity",
                    "retry and recovery boundaries",
                    "fill and cancellation foundations",
                ),
                "remains_unknown": (
                    "real API behavior",
                    "real identity constraints",
                    "real session and outage behavior",
                    "real market-hours behavior",
                    "regulatory and compliance requirements",
                ),
            },
            "registry",
            NAMESPACES[3],
        )

    @model_validator(mode="after")
    def validate_artifact(self) -> Self:
        if len(self.gaps) < 12:
            raise ValueError("real broker gap registry is incomplete")
        _check(self, "registry", NAMESPACES[3])
        return self


class TraceabilityGapDecision(DomainModel):
    gap: str
    status: str
    paper_engineering_impact: Literal["NON_BLOCKING_FOR_PAPER_ENGINEERING"]
    fully_resolved: Literal[False]


class M4ExecutionTraceabilityClosure(DomainModel):
    traceability_id: UUID
    closure_hash: Sha256Hex
    handoff_hash: Sha256Hex
    governance_decision_hash: Sha256Hex
    real_broker_gap_registry_hash: Sha256Hex
    application_trace: tuple[str, ...]
    gaps: tuple[TraceabilityGapDecision, ...]
    application_linkage_sufficient_for_paper_engineering: Literal[True]
    core_gaps_fully_resolved: Literal[False]
    paper_handoff_impact: Literal["NON_BLOCKING_WITH_EXPLICIT_GAP_RETENTION"]
    state: Literal["M4_ENGINEERING_COMPLETE_READY_FOR_PAPER_LAYER"]
    traceability_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        closure: M4ExecutionEngineeringClosure,
        handoff: M4ToM5PaperTradingHandoff,
        governance: M4PaperEnablementGovernanceDecision,
        registry: M4RealBrokerGapRegistry,
    ) -> M4ExecutionTraceabilityClosure:
        statuses = (
            (
                "OrderIntent explicit strategy_version",
                "UNRESOLVED_APPLICATION_LEVEL_PROVENANCE_ONLY",
            ),
            (
                "core Order authorization/risk fields",
                "APPLICATION_LEVEL_AUTHORIZATION_LINKAGE_READY_CORE_FIELD_ABSENT",
            ),
            (
                "core Trade upstream execution fields",
                "APPLICATION_LEVEL_UPSTREAM_LINKAGE_READY_CORE_FIELDS_STILL_ABSENT",
            ),
            (
                "ExecutionRequest identity",
                "RESOLVED_AT_EXECUTION_FOUNDATION",
            ),
            (
                "broker/client-order identity",
                "BROKER_SUBMISSION_LINKAGE_FOUNDATION_READY_REAL_BROKER_IDENTITY_UNVALIDATED",
            ),
        )
        return _finish(
            cls,
            {
                "closure_hash": closure.closure_hash,
                "handoff_hash": handoff.handoff_hash,
                "governance_decision_hash": governance.decision_hash,
                "real_broker_gap_registry_hash": registry.registry_hash,
                "application_trace": APPLICATION_TRACE,
                "gaps": tuple(
                    TraceabilityGapDecision(
                        gap=gap,
                        status=status,
                        paper_engineering_impact="NON_BLOCKING_FOR_PAPER_ENGINEERING",
                        fully_resolved=False,
                    )
                    for gap, status in statuses
                ),
                "application_linkage_sufficient_for_paper_engineering": True,
                "core_gaps_fully_resolved": False,
                "paper_handoff_impact": ("NON_BLOCKING_WITH_EXPLICIT_GAP_RETENTION"),
                "state": "M4_ENGINEERING_COMPLETE_READY_FOR_PAPER_LAYER",
            },
            "traceability",
            NAMESPACES[4],
        )

    @model_validator(mode="after")
    def validate_artifact(self) -> Self:
        if self.application_trace != APPLICATION_TRACE:
            raise ValueError("application trace differs")
        _check(self, "traceability", NAMESPACES[4])
        return self


class M4ClosureArtifactError(RuntimeError):
    pass


class M4ClosureArtifactStore:
    NAMES = (
        "m4_execution_engineering_closure.json",
        "m4_to_m5_paper_trading_handoff.json",
        "m4_paper_enablement_governance_decision.json",
        "m4_real_broker_gap_registry.json",
        "m4_execution_traceability_closure.json",
    )

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def paths(self) -> tuple[Path, ...]:
        return tuple(self.root / name for name in self.NAMES)

    def write_all(self, values: tuple[DomainModel, ...]) -> tuple[Path, ...]:
        if len(values) != 5:
            raise M4ClosureArtifactError("artifact count differs")
        existence = tuple(path.exists() for path in self.paths())
        if any(existence) and not all(existence):
            raise M4ClosureArtifactError("partial artifact set")
        for path, value in zip(self.paths(), values, strict=True):
            _write(self.root, path, value)
        return self.paths()

    def load_all(
        self,
    ) -> tuple[
        M4ExecutionEngineeringClosure,
        M4ToM5PaperTradingHandoff,
        M4PaperEnablementGovernanceDecision,
        M4RealBrokerGapRegistry,
        M4ExecutionTraceabilityClosure,
    ]:
        values = (
            _load(self.root, self.paths()[0], M4ExecutionEngineeringClosure),
            _load(self.root, self.paths()[1], M4ToM5PaperTradingHandoff),
            _load(
                self.root,
                self.paths()[2],
                M4PaperEnablementGovernanceDecision,
            ),
            _load(self.root, self.paths()[3], M4RealBrokerGapRegistry),
            _load(self.root, self.paths()[4], M4ExecutionTraceabilityClosure),
        )
        closure, handoff, governance, registry, traceability = values
        if (
            handoff.closure_hash != closure.closure_hash
            or governance.handoff_hash != handoff.handoff_hash
            or registry.closure_hash != closure.closure_hash
            or traceability.closure_hash != closure.closure_hash
            or traceability.handoff_hash != handoff.handoff_hash
            or traceability.governance_decision_hash != governance.decision_hash
            or traceability.real_broker_gap_registry_hash != registry.registry_hash
        ):
            raise M4ClosureArtifactError("artifact authority chain differs")
        return values


def create_m4_closure_artifacts() -> tuple[
    M4ExecutionEngineeringClosure,
    M4ToM5PaperTradingHandoff,
    M4PaperEnablementGovernanceDecision,
    M4RealBrokerGapRegistry,
    M4ExecutionTraceabilityClosure,
]:
    closure = M4ExecutionEngineeringClosure.create()
    handoff = M4ToM5PaperTradingHandoff.create(closure)
    governance = M4PaperEnablementGovernanceDecision.create(handoff)
    registry = M4RealBrokerGapRegistry.create(closure)
    traceability = M4ExecutionTraceabilityClosure.create(
        closure, handoff, governance, registry
    )
    return closure, handoff, governance, registry, traceability


def _write(root: Path, path: Path, value: BaseModel) -> None:
    if not path.resolve().is_relative_to(root) or path.is_symlink():
        raise M4ClosureArtifactError("unsafe artifact path")
    content = value.model_dump_json(indent=2).encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if not path.is_file() or path.read_bytes() != content:
            raise M4ClosureArtifactError("artifact conflict")
        return
    temporary = path.with_suffix(".tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except OSError as exc:
        raise M4ClosureArtifactError("artifact write failed") from exc


def _load(root: Path, path: Path, model: type[_Model]) -> _Model:
    if (
        not path.resolve().is_relative_to(root)
        or path.is_symlink()
        or not path.is_file()
    ):
        raise M4ClosureArtifactError("artifact absent or unsafe")
    try:
        return model.model_validate_json(path.read_bytes())
    except (OSError, ValidationError, ValueError) as exc:
        raise M4ClosureArtifactError("artifact integrity failure") from exc


def _finish(
    model: type[_Artifact], values: dict[str, object], prefix: str, namespace: UUID
) -> _Artifact:
    identity = f"{prefix}_id"
    digest = f"{prefix}_hash"
    provisional = cast(Any, model).model_construct(
        **{**values, identity: UUID(int=0), digest: "0" * 64}
    )
    value_hash = portfolio_semantic_hash(
        cast(DomainModel, provisional).model_dump(
            mode="json", exclude={identity, digest}
        )
    )
    return model.model_validate(
        {**values, identity: uuid5(namespace, value_hash), digest: value_hash}
    )


def _check(value: DomainModel, prefix: str, namespace: UUID) -> None:
    identity = f"{prefix}_id"
    digest = f"{prefix}_hash"
    expected = portfolio_semantic_hash(
        value.model_dump(mode="json", exclude={identity, digest})
    )
    if getattr(value, digest) != expected or getattr(value, identity) != uuid5(
        namespace, expected
    ):
        raise ValueError(f"{prefix} identity differs")
