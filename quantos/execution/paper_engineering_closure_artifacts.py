"""Immutable M5-07 Paper engineering closure and activation handoff."""

from __future__ import annotations

import os
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import BaseModel, ValidationError, model_validator
from typing_extensions import Self

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.portfolio.models import portfolio_semantic_hash

NAMESPACES = tuple(
    UUID(value)
    for value in (
        "822f78d0-aefe-57eb-914a-9f6076c043d6",
        "f9327bd8-4819-565e-b329-0e0c1068465a",
        "f8159aab-c237-5aed-bb3e-e02b2f53d1a6",
        "7bd26cd2-d626-544f-86c2-c76f9a024c52",
        "e3355223-b817-5f56-8801-b0d5ac0cc87d",
    )
)

_Artifact = TypeVar("_Artifact", bound=DomainModel)
_Loaded = TypeVar("_Loaded", bound=BaseModel)


class M5BlockerClassification(StrEnum):
    BLOCKS_PAPER_ACTIVATION = "BLOCKS_PAPER_ACTIVATION"
    BLOCKS_FEATURE_SCOPE = "BLOCKS_FEATURE_SCOPE"
    NON_BLOCKING_FOR_PAPER = "NON_BLOCKING_FOR_PAPER"
    BLOCKS_LIVE_ONLY = "BLOCKS_LIVE_ONLY"
    INFORMATIONAL = "INFORMATIONAL"


class M5MilestoneAuthority(DomainModel):
    milestone: str
    state: str
    handoff: str
    artifact_hashes: tuple[Sha256Hex, Sha256Hex, Sha256Hex, Sha256Hex]


M5_AUTHORITIES = (
    M5MilestoneAuthority(
        milestone="M5-01",
        state="M5_PAPER_BROKER_FOUNDATION_READY",
        handoff="READY_FOR_M5_PAPER_MARKET_EXECUTION_MODELS",
        artifact_hashes=(
            "8ab31e42c89691076e2000c2770aa49501404e3abea9458a90f894b37534571d",
            "b8c6726687160e4a2d83ba0ff27124d0c0c93baa6c5015dd6eccfd1e86925491",
            "71386dd69bf70ad0e56fbf99c1ae2780da48015fe84a70be067cf9faa2387710",
            "579f17b26447ea10d9d8aa64043136b6fa2306b4773c9b234d4541a2893ddc41",
        ),
    ),
    M5MilestoneAuthority(
        milestone="M5-02",
        state="M5_PAPER_EXECUTION_MODELS_READY",
        handoff="READY_FOR_M5_PAPER_VENUE_STATE_AND_SESSION",
        artifact_hashes=(
            "7ef503b95353099b7a978478709d7a3afbb066951e56ea663234d0b6fd62afab",
            "3ceaad4900a570144ddd4ebcf6dfef3a96824870b2f3c30dc14864534afbb153",
            "1e5d3085d5d302b5a4fa458050184c2c053cdd78f82376f4b6c3943ed52ee3fe",
            "bc819d69fe962937e53258986518e5cb2ccfec363344364dc14e5815ad647257",
        ),
    ),
    M5MilestoneAuthority(
        milestone="M5-03",
        state="M5_PAPER_VENUE_DURABILITY_READY",
        handoff="READY_FOR_M5_PAPER_ORDERBOOK_AND_SESSION_CONTROL",
        artifact_hashes=(
            "aac6357132a5b84a3a93d2238a7638fd1b6ae623c5532e505094910300af722d",
            "516196fa0bd3644a02c1565375c933a3dc88100cf569ddffebd9af74f5b183c5",
            "643c3a927809ce6912bad108b59dddb24c97c9cf0eed0916efb995533dce1099",
            "e7c57de8d590fe3baef38e4cbe9090fdf01a74f69750fabd779a0bb2298b659a",
        ),
    ),
    M5MilestoneAuthority(
        milestone="M5-04",
        state="M5_PAPER_ORDERBOOK_SESSION_CONTROL_READY",
        handoff="READY_FOR_M5_PAPER_RUNTIME_ORCHESTRATION",
        artifact_hashes=(
            "01dc6855fd51659236e80e31fc39f1a9a6cb83cc6d9f09d28bb17f88ac6b1f68",
            "3a5cfb5b03340cff641d4efe123e200d0ca525449cb12e4ea5a9c0a02b9df4ea",
            "b9043afb361fdc86fa166c18d3538b8b7a6c16d12f8794ac2e165f21ed603b08",
            "ac3df7b661561a6d77afa046b564e9198fe56192b1458a433c509220d2cac9d6",
        ),
    ),
    M5MilestoneAuthority(
        milestone="M5-05",
        state="M5_PAPER_RUNTIME_READY",
        handoff="READY_FOR_M5_PAPER_OPERATIONAL_READINESS",
        artifact_hashes=(
            "372e4bed236f74c8a544680a1bebf1268c0fddf972605d0558528299574a8e9a",
            "056f5ef6629c3bff910e6edc928364973364356f6a6592ceca818481f66e6d06",
            "042df067d19bc152d0be2395de0b1662234995ca4dc0ea5cc35848bf8b2a2ff4",
            "6ace7690cd05f5b3829b24f83020d7eccb9e3d1cc88a55ed6150f2ae29740b3c",
        ),
    ),
    M5MilestoneAuthority(
        milestone="M5-06",
        state="M5_PAPER_OPERATIONAL_READINESS_READY",
        handoff="READY_FOR_M5_PAPER_ENGINEERING_CLOSURE",
        artifact_hashes=(
            "d83730b6b00555801b545cd73109e43d66c5023923898b6a0260070c12336004",
            "caf756dbeef0166ce6318dddc72a8ae5d721e1da8105338336a07acce41610b8",
            "a151da8caacd3007c459660e4cafebbf1981d71f7b2a771ba5ab32381171a1cf",
            "c6864c29c180435dd0051ecfe5082f64fe6824aa744afc7417ff2edbef56854a",
        ),
    ),
)


class M5ReadinessDimension(DomainModel):
    dimension: str
    state: str


READINESS_MATRIX = tuple(
    M5ReadinessDimension(dimension=dimension, state=state)
    for dimension, state in (
        ("Paper Broker Architecture", "COMPLETE"),
        ("Execution Models", "COMPLETE"),
        ("Durable Venue", "COMPLETE"),
        ("Market Session / Orderbook", "COMPLETE_WITH_GTC_GAP"),
        ("Runtime", "COMPLETE"),
        ("Operational Readiness", "COMPLETE"),
        ("Governance Model", "COMPLETE"),
        ("PAPER Authorization", "NO"),
        ("PAPER Enabled", "NO"),
        ("Operational Market Feed", "NOT_CONFIGURED"),
        ("External Paper Broker", "NOT_REQUIRED_INTERNAL_DEFAULT"),
        ("Real Broker", "NOT_STARTED"),
        ("LIVE", "DISABLED"),
    )
)


class M5ClosureZeroSideEffects(DomainModel):
    paper_activations: Literal[0] = 0
    live_activations: Literal[0] = 0
    real_broker_calls: Literal[0] = 0
    provider_calls: Literal[0] = 0
    research_access: Literal[0] = 0
    future_2027_access: Literal[0] = 0


class M5PaperEngineeringClosure(DomainModel):
    closure_id: UUID
    authorities: tuple[M5MilestoneAuthority, ...]
    architecture_chain: tuple[str, ...]
    readiness_matrix: tuple[M5ReadinessDimension, ...]
    unresolved_gaps: tuple[str, ...]
    final_test_status: Literal["PASS"]
    migration_head: Literal["0018_paper_runtime"]
    migration_added: Literal[False]
    zero_side_effects: M5ClosureZeroSideEffects
    state: Literal["M5_PAPER_ENGINEERING_COMPLETE"]
    overall: Literal["M5_ENGINEERING_COMPLETE_READY_FOR_ACTIVATION_REVIEW"]
    paper_activation_authorized: Literal[False]
    paper_enabled: Literal[False]
    live_enabled: Literal[False]
    closure_hash: Sha256Hex

    @classmethod
    def create(cls) -> M5PaperEngineeringClosure:
        return _finish(
            cls,
            {
                "authorities": M5_AUTHORITIES,
                "architecture_chain": (
                    "RiskAuthorization",
                    "ExecutionEngine",
                    "core Order",
                    "BrokerSubmission",
                    "PaperBrokerAdapter",
                    "Durable Paper Venue",
                    "Paper Market Session",
                    "Paper Runtime",
                    "PaperExecutionModelSet",
                    "BrokerFillEvent",
                    "core Trade",
                    "PortfolioAccounting",
                    "Cancellation",
                    "Reconciliation",
                    "Recovery",
                    "Operational Readiness",
                    "Governance Gate",
                ),
                "readiness_matrix": READINESS_MATRIX,
                "unresolved_gaps": (
                    "GTC_CARRY_FORWARD_FOUNDATION_ONLY",
                    "PAPER_CLOSE_POSITIONS_AUTOMATION_NOT_IMPLEMENTED",
                    "KILL_SWITCH_AUTHORIZATION_REVOCATION_POLICY_UNRESOLVED",
                    "PAPER_MARKET_DATA_SOURCE_NOT_OPERATIONAL",
                    "application-level core provenance gaps retained",
                    "Paper execution economics realism unvalidated",
                ),
                "final_test_status": "PASS",
                "migration_head": "0018_paper_runtime",
                "migration_added": False,
                "zero_side_effects": M5ClosureZeroSideEffects(),
                "state": "M5_PAPER_ENGINEERING_COMPLETE",
                "overall": "M5_ENGINEERING_COMPLETE_READY_FOR_ACTIVATION_REVIEW",
                "paper_activation_authorized": False,
                "paper_enabled": False,
                "live_enabled": False,
            },
            "closure",
            NAMESPACES[0],
        )

    @model_validator(mode="after")
    def validate_closure(self) -> Self:
        if (
            self.authorities != M5_AUTHORITIES
            or self.readiness_matrix != READINESS_MATRIX
        ):
            raise ValueError("M5 authority or readiness matrix differs")
        _check(self, "closure", NAMESPACES[0])
        return self


class M5ActivationBlocker(DomainModel):
    code: str
    classification: M5BlockerClassification
    rationale: str
    remediation_milestone: str


BLOCKERS = (
    M5ActivationBlocker(
        code="GOVERNANCE_APPROVAL_ABSENT",
        classification=M5BlockerClassification.BLOCKS_PAPER_ACTIVATION,
        rationale="Explicit human approval does not exist.",
        remediation_milestone="M6 governance preparation",
    ),
    M5ActivationBlocker(
        code="ACTIVATION_AUTHORITY_ABSENT",
        classification=M5BlockerClassification.BLOCKS_PAPER_ACTIVATION,
        rationale="No effective immutable activation authority exists.",
        remediation_milestone="M6 activation authority",
    ),
    M5ActivationBlocker(
        code="PAPER_ENVIRONMENT_DISABLED",
        classification=M5BlockerClassification.BLOCKS_PAPER_ACTIVATION,
        rationale="Execution environment remains disabled.",
        remediation_milestone="Future explicitly authorized activation",
    ),
    M5ActivationBlocker(
        code="GTC_CARRY_FORWARD_INCOMPLETE",
        classification=M5BlockerClassification.BLOCKS_FEATURE_SCOPE,
        rationale="Non-blocking only when activation scope is DAY-only.",
        remediation_milestone="GTC feature milestone",
    ),
    M5ActivationBlocker(
        code="CLOSE_POSITIONS_AUTOMATION_INCOMPLETE",
        classification=M5BlockerClassification.BLOCKS_FEATURE_SCOPE,
        rationale="Blocks any scope promising automated close-position safety.",
        remediation_milestone="Kill-switch remediation",
    ),
    M5ActivationBlocker(
        code="KILL_SWITCH_AUTHORIZATION_REVOCATION_UNRESOLVED",
        classification=M5BlockerClassification.BLOCKS_PAPER_ACTIVATION,
        rationale="Outstanding authorizations need an explicit revocation policy.",
        remediation_milestone="M6 kill-switch remediation",
    ),
    M5ActivationBlocker(
        code="PAPER_MARKET_DATA_SOURCE_NOT_OPERATIONAL",
        classification=M5BlockerClassification.BLOCKS_PAPER_ACTIVATION,
        rationale="Synthetic contexts do not provide an operational market feed.",
        remediation_milestone="M6 operational market-data authority",
    ),
    M5ActivationBlocker(
        code="EXTERNAL_PAPER_BROKER_NOT_CONNECTED",
        classification=M5BlockerClassification.NON_BLOCKING_FOR_PAPER,
        rationale="Internal durable Paper venue is the default architecture.",
        remediation_milestone="Optional external Paper broker integration",
    ),
    M5ActivationBlocker(
        code="PAPER_ECONOMICS_REALISM_UNVALIDATED",
        classification=M5BlockerClassification.INFORMATIONAL,
        rationale="M5 validates deterministic semantics, not market realism.",
        remediation_milestone="Future model validation",
    ),
    M5ActivationBlocker(
        code="REAL_BROKER_SEMANTICS_UNVALIDATED",
        classification=M5BlockerClassification.BLOCKS_LIVE_ONLY,
        rationale="Real broker behavior is outside internal Paper scope.",
        remediation_milestone="Real broker integration",
    ),
    M5ActivationBlocker(
        code="LIVE_GOVERNANCE_ABSENT",
        classification=M5BlockerClassification.BLOCKS_LIVE_ONLY,
        rationale="PAPER authority can never authorize LIVE.",
        remediation_milestone="Future LIVE governance",
    ),
    M5ActivationBlocker(
        code="2027_NOT_FETCHED_NOT_OBSERVED",
        classification=M5BlockerClassification.INFORMATIONAL,
        rationale="Future holdout remains untouched and is not an activation input.",
        remediation_milestone="None",
    ),
)


class M5PaperActivationBlockerRegistry(DomainModel):
    registry_id: UUID
    closure_hash: Sha256Hex
    blockers: tuple[M5ActivationBlocker, ...]
    registry_hash: Sha256Hex

    @classmethod
    def create(
        cls, closure: M5PaperEngineeringClosure
    ) -> M5PaperActivationBlockerRegistry:
        return _finish(
            cls,
            {"closure_hash": closure.closure_hash, "blockers": BLOCKERS},
            "registry",
            NAMESPACES[1],
        )

    @model_validator(mode="after")
    def validate_registry(self) -> Self:
        if self.blockers != BLOCKERS:
            raise ValueError("activation blocker registry differs")
        _check(self, "registry", NAMESPACES[1])
        return self


class M5PaperActivationScopeDecision(DomainModel):
    scope_id: UUID
    closure_hash: Sha256Hex
    environment: Literal["PAPER_FUTURE_REVIEW_ONLY"]
    instrument_allowlist_required: Literal[True]
    instrument_allowlist_selected: Literal[False]
    allowed_order_types: tuple[Literal["MARKET", "LIMIT"], Literal["MARKET", "LIMIT"]]
    allowed_tif: tuple[Literal["DAY"]]
    gtc_status: Literal["NON_BLOCKING_IF_PAPER_ACTIVATION_SCOPE_DAY_ONLY"]
    venue: Literal["INTERNAL_DURABLE_PAPER_VENUE"]
    operational_market_data_required: Literal[True]
    automated_close_positions_allowed: Literal[False]
    external_broker_integration_required: Literal[False]
    explicit_human_approval_required: Literal[True]
    live_allowed: Literal[False]
    scope_hash: Sha256Hex

    @classmethod
    def create(
        cls, closure: M5PaperEngineeringClosure
    ) -> M5PaperActivationScopeDecision:
        return _finish(
            cls,
            {
                "closure_hash": closure.closure_hash,
                "environment": "PAPER_FUTURE_REVIEW_ONLY",
                "instrument_allowlist_required": True,
                "instrument_allowlist_selected": False,
                "allowed_order_types": ("MARKET", "LIMIT"),
                "allowed_tif": ("DAY",),
                "gtc_status": "NON_BLOCKING_IF_PAPER_ACTIVATION_SCOPE_DAY_ONLY",
                "venue": "INTERNAL_DURABLE_PAPER_VENUE",
                "operational_market_data_required": True,
                "automated_close_positions_allowed": False,
                "external_broker_integration_required": False,
                "explicit_human_approval_required": True,
                "live_allowed": False,
            },
            "scope",
            NAMESPACES[2],
        )

    @model_validator(mode="after")
    def validate_scope(self) -> Self:
        _check(self, "scope", NAMESPACES[2])
        return self


ACTIVATION_PREREQUISITES = (
    "M5 closure authority valid",
    "all required operational readiness components READY",
    "zero unresolved reconciliation blockers",
    "zero unresolved recovery blockers",
    "database and migrations healthy",
    "venue and runtime integrity PASS",
    "explicit PaperAccount",
    "explicit internal PaperVenue",
    "versioned PaperExecutionPolicy",
    "versioned PaperExecutionModelSet",
    "operational MarketDataAuthority",
    "versioned RuntimePolicy",
    "explicit immutable human governance approval",
    "known kill-switch state and revocation policy",
    "startup checklist PASS",
    "explicit instrument allowlist",
    "scope limited to MARKET/LIMIT and DAY until expanded",
    "LIVE remains separately disabled",
)


class M5ToPaperActivationHandoff(DomainModel):
    handoff_id: UUID
    closure_hash: Sha256Hex
    registry_hash: Sha256Hex
    scope_hash: Sha256Hex
    activation_prerequisites: tuple[str, ...]
    governance_requirement: Literal["EXPLICIT_IMMUTABLE_HUMAN_APPROVAL"]
    market_data_requirement: Literal["OPERATIONAL_NON_SYNTHETIC_AUTHORITY_REQUIRED"]
    kill_switch_requirements: tuple[str, ...]
    automatic_activation: Literal[False]
    activation_authority_present: Literal[False]
    handoff: Literal["READY_FOR_PAPER_ACTIVATION_MILESTONE"]
    handoff_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        closure: M5PaperEngineeringClosure,
        registry: M5PaperActivationBlockerRegistry,
        scope: M5PaperActivationScopeDecision,
    ) -> M5ToPaperActivationHandoff:
        return _finish(
            cls,
            {
                "closure_hash": closure.closure_hash,
                "registry_hash": registry.registry_hash,
                "scope_hash": scope.scope_hash,
                "activation_prerequisites": ACTIVATION_PREREQUISITES,
                "governance_requirement": "EXPLICIT_IMMUTABLE_HUMAN_APPROVAL",
                "market_data_requirement": (
                    "OPERATIONAL_NON_SYNTHETIC_AUTHORITY_REQUIRED"
                ),
                "kill_switch_requirements": (
                    "STOP_NEW_ORDERS continuously rechecked",
                    "CANCEL_OPEN_ORDERS uses formal cancellation path",
                    "CLOSE_POSITIONS excluded until implemented",
                    "authorization revocation policy resolved",
                ),
                "automatic_activation": False,
                "activation_authority_present": False,
                "handoff": "READY_FOR_PAPER_ACTIVATION_MILESTONE",
            },
            "handoff",
            NAMESPACES[3],
        )

    @model_validator(mode="after")
    def validate_handoff(self) -> Self:
        _check(self, "handoff", NAMESPACES[3])
        return self


class M5PaperTraceabilityClosure(DomainModel):
    traceability_id: UUID
    closure_hash: Sha256Hex
    full_chain: tuple[str, ...]
    application_level_links_sufficient_for_review: Literal[True]
    core_gaps_resolved: Literal[False]
    retained_core_gaps: tuple[str, ...]
    activation_assessment: Literal[
        "NON_BLOCKING_WITH_EXPLICIT_APPLICATION_LEVEL_TRACEABILITY"
    ]
    traceability_hash: Sha256Hex

    @classmethod
    def create(cls, closure: M5PaperEngineeringClosure) -> M5PaperTraceabilityClosure:
        return _finish(
            cls,
            {
                "closure_hash": closure.closure_hash,
                "full_chain": (
                    "Strategy",
                    "OrderIntent",
                    "RiskAuthorization",
                    "ExecutionRequest",
                    "ExecutionAttempt",
                    "core Order",
                    "SubmissionRecord",
                    "client_order_id",
                    "PaperVenueSession",
                    "PaperMarketSession",
                    "PaperRuntimeEvent",
                    "PaperMatchingEvaluation",
                    "PaperVenueOrder",
                    "PaperVenueFill",
                    "BrokerFillEvent",
                    "core Trade",
                    "PortfolioAccountingTransition",
                    "Cancellation/Reconciliation",
                    "Recovery",
                    "Operational Readiness",
                    "Governance Gate",
                ),
                "application_level_links_sufficient_for_review": True,
                "core_gaps_resolved": False,
                "retained_core_gaps": (
                    "OrderIntent strategy_version provenance remains application-level",
                    "core Order has no direct authorization/risk fields",
                    "core Trade has no direct upstream execution fields",
                    "real broker identity remains unvalidated",
                ),
                "activation_assessment": (
                    "NON_BLOCKING_WITH_EXPLICIT_APPLICATION_LEVEL_TRACEABILITY"
                ),
            },
            "traceability",
            NAMESPACES[4],
        )

    @model_validator(mode="after")
    def validate_traceability(self) -> Self:
        _check(self, "traceability", NAMESPACES[4])
        return self


class M5PaperClosureArtifactError(RuntimeError):
    pass


class M5PaperClosureArtifactStore:
    NAMES = (
        "m5_paper_engineering_closure.json",
        "m5_to_paper_activation_handoff.json",
        "m5_paper_activation_scope_decision.json",
        "m5_paper_activation_blocker_registry.json",
        "m5_paper_traceability_closure.json",
    )

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def paths(self) -> tuple[Path, ...]:
        return tuple(self.root / name for name in self.NAMES)

    def write_all(self, values: tuple[DomainModel, ...]) -> tuple[Path, ...]:
        if len(values) != 5:
            raise M5PaperClosureArtifactError("artifact count differs")
        existence = tuple(path.exists() for path in self.paths())
        if any(existence) and not all(existence):
            raise M5PaperClosureArtifactError("partial artifact set")
        for path, value in zip(self.paths(), values, strict=True):
            _write(self.root, path, value)
        return self.paths()

    def load_all(
        self,
    ) -> tuple[
        M5PaperEngineeringClosure,
        M5ToPaperActivationHandoff,
        M5PaperActivationScopeDecision,
        M5PaperActivationBlockerRegistry,
        M5PaperTraceabilityClosure,
    ]:
        values = (
            _load(self.root, self.paths()[0], M5PaperEngineeringClosure),
            _load(self.root, self.paths()[1], M5ToPaperActivationHandoff),
            _load(self.root, self.paths()[2], M5PaperActivationScopeDecision),
            _load(self.root, self.paths()[3], M5PaperActivationBlockerRegistry),
            _load(self.root, self.paths()[4], M5PaperTraceabilityClosure),
        )
        closure, handoff, scope, registry, traceability = values
        if (
            handoff.closure_hash != closure.closure_hash
            or scope.closure_hash != closure.closure_hash
            or registry.closure_hash != closure.closure_hash
            or traceability.closure_hash != closure.closure_hash
            or handoff.registry_hash != registry.registry_hash
            or handoff.scope_hash != scope.scope_hash
        ):
            raise M5PaperClosureArtifactError("closure authority chain differs")
        return values


def create_m5_paper_closure_artifacts() -> tuple[
    M5PaperEngineeringClosure,
    M5ToPaperActivationHandoff,
    M5PaperActivationScopeDecision,
    M5PaperActivationBlockerRegistry,
    M5PaperTraceabilityClosure,
]:
    closure = M5PaperEngineeringClosure.create()
    registry = M5PaperActivationBlockerRegistry.create(closure)
    scope = M5PaperActivationScopeDecision.create(closure)
    handoff = M5ToPaperActivationHandoff.create(closure, registry, scope)
    traceability = M5PaperTraceabilityClosure.create(closure)
    return closure, handoff, scope, registry, traceability


def _write(root: Path, path: Path, value: BaseModel) -> None:
    if not path.resolve().is_relative_to(root) or path.is_symlink():
        raise M5PaperClosureArtifactError("unsafe artifact path")
    content = value.model_dump_json(indent=2).encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if not path.is_file() or path.read_bytes() != content:
            raise M5PaperClosureArtifactError("artifact conflict")
        return
    temporary = path.with_suffix(".tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except OSError as exc:
        raise M5PaperClosureArtifactError("artifact write failed") from exc


def _load(root: Path, path: Path, model: type[_Loaded]) -> _Loaded:
    if (
        not path.resolve().is_relative_to(root)
        or path.is_symlink()
        or not path.is_file()
    ):
        raise M5PaperClosureArtifactError("artifact absent or unsafe")
    try:
        return model.model_validate_json(path.read_bytes())
    except (OSError, ValidationError, ValueError) as exc:
        raise M5PaperClosureArtifactError("artifact integrity failure") from exc


def _finish(
    model: type[_Artifact], values: dict[str, object], prefix: str, namespace: UUID
) -> _Artifact:
    identity, digest = f"{prefix}_id", f"{prefix}_hash"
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
    identity, digest = f"{prefix}_id", f"{prefix}_hash"
    expected = portfolio_semantic_hash(
        value.model_dump(mode="json", exclude={identity, digest})
    )
    if getattr(value, digest) != expected or getattr(value, identity) != uuid5(
        namespace, expected
    ):
        raise ValueError(f"{prefix} identity differs")
