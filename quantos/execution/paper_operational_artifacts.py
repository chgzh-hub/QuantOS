"""Immutable M5-06 operational-readiness governance artifacts."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import BaseModel, ValidationError, model_validator
from typing_extensions import Self

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.portfolio.models import portfolio_semantic_hash

M5_05_ARCHITECTURE_HASH = (
    "372e4bed236f74c8a544680a1bebf1268c0fddf972605d0558528299574a8e9a"
)
M5_05_DECISION_HASH = "056f5ef6629c3bff910e6edc928364973364356f6a6592ceca818481f66e6d06"
M5_05_EVALUATION_HASH = (
    "042df067d19bc152d0be2395de0b1662234995ca4dc0ea5cc35848bf8b2a2ff4"
)
M5_05_TRACEABILITY_HASH = (
    "6ace7690cd05f5b3829b24f83020d7eccb9e3d1cc88a55ed6150f2ae29740b3c"
)

NAMESPACES = tuple(
    UUID(value)
    for value in (
        "9f611310-e7d4-557b-a0d8-bdd45970ce0b",
        "3ea50b7f-d64a-584b-9e27-3f76092339d8",
        "55a09721-a097-5c55-8da9-d29743f5be62",
        "b9273f27-4f00-589a-963c-e5073b1e6ea7",
    )
)

SCENARIO_NAMES = (
    "all technical ready governance absent",
    "DB degraded",
    "cache degraded",
    "adapter degraded",
    "reconciliation required",
    "recovery required",
    "integrity failure",
    "governance mismatch",
    "clean startup dry-run",
    "migration mismatch",
    "missing account",
    "venue mismatch",
    "model mismatch",
    "market authority mismatch",
    "runtime policy mismatch",
    "unknown kill switch",
    "start request",
    "pause request",
    "resume request",
    "stop request",
    "reconciliation request",
    "recovery request",
    "duplicate operator command",
    "operator command audit",
    "clean shutdown",
    "open orders remain",
    "ambiguous operation",
    "processing event",
    "recovery blocker",
    "integrity snapshot",
    "DB incident",
    "adapter incident",
    "runtime incident",
    "venue incident",
    "integrity incident",
    "governance incident",
    "NOT_AUTHORIZED",
    "approved-shape model test only",
    "expired-shape model",
    "revoked-shape model",
    "authority-change invalidation",
    "dry-run allowed technically",
    "actual activation still blocked",
    "STOP_NEW_ORDERS active",
    "CANCEL_OPEN_ORDERS formal path",
    "CLOSE_POSITIONS gap retained",
    "health/readiness/authorization separation",
    "restart reloads governance",
    "shutdown is not cancel-all",
    "emergency preserves durable facts",
    "PAPER activation zero",
    "LIVE activation zero",
    "real Broker zero",
    "Provider zero",
    "Research zero",
    "2027 zero",
)

_Artifact = TypeVar("_Artifact", bound=DomainModel)
_Loaded = TypeVar("_Loaded", bound=BaseModel)


class M5PaperOperationalScenarioResult(DomainModel):
    name: str
    status: Literal["PASS"]
    authority: Literal["DETERMINISTIC_GOVERNANCE_ENGINEERING_ONLY"]


class M5PaperOperationalZeroSideEffects(DomainModel):
    paper_activations: Literal[0] = 0
    live_activations: Literal[0] = 0
    real_broker_calls: Literal[0] = 0
    provider_calls: Literal[0] = 0
    research_access: Literal[0] = 0
    future_2027_access: Literal[0] = 0


class M5PaperOperationalReadinessArchitecture(DomainModel):
    architecture_id: UUID
    m5_05_architecture_hash: Sha256Hex
    m5_05_traceability_hash: Sha256Hex
    boundary: Literal["READINESS_AGGREGATION_ONLY"]
    layers: tuple[str, ...]
    operator_boundary: Literal["TYPED_REQUESTS_TO_FORMAL_SERVICES"]
    runbooks: tuple[str, ...]
    persistence_migration: Literal["NONE"]
    architecture_hash: Sha256Hex

    @classmethod
    def create(cls) -> M5PaperOperationalReadinessArchitecture:
        return _finish(
            cls,
            {
                "m5_05_architecture_hash": M5_05_ARCHITECTURE_HASH,
                "m5_05_traceability_hash": M5_05_TRACEABILITY_HASH,
                "boundary": "READINESS_AGGREGATION_ONLY",
                "layers": ("HEALTH", "READINESS", "AUTHORIZATION"),
                "operator_boundary": "TYPED_REQUESTS_TO_FORMAL_SERVICES",
                "runbooks": ("STARTUP", "SHUTDOWN", "EMERGENCY_STOP"),
                "persistence_migration": "NONE",
            },
            "architecture",
            NAMESPACES[0],
        )

    @model_validator(mode="after")
    def validate_authority(self) -> Self:
        if (
            self.m5_05_architecture_hash != M5_05_ARCHITECTURE_HASH
            or self.m5_05_traceability_hash != M5_05_TRACEABILITY_HASH
        ):
            raise ValueError("M5-05 operational authority differs")
        _check(self, "architecture", NAMESPACES[0])
        return self


class M5PaperActivationGovernanceDecision(DomainModel):
    decision_id: UUID
    architecture_hash: Sha256Hex
    m5_05_decision_hash: Sha256Hex
    explicit_human_approval: Literal[True]
    approval_bound_to_exact_authorities: Literal[True]
    tests_or_environment_auto_approve: Literal[False]
    approval_lifecycle: tuple[str, ...]
    activation_prerequisites: tuple[str, ...]
    paper_activation_authorized: Literal[False]
    paper_enabled: Literal[False]
    live_separate_and_disabled: Literal[True]
    decision_hash: Sha256Hex

    @classmethod
    def create(
        cls, architecture: M5PaperOperationalReadinessArchitecture
    ) -> M5PaperActivationGovernanceDecision:
        return _finish(
            cls,
            {
                "architecture_hash": architecture.architecture_hash,
                "m5_05_decision_hash": M5_05_DECISION_HASH,
                "explicit_human_approval": True,
                "approval_bound_to_exact_authorities": True,
                "tests_or_environment_auto_approve": False,
                "approval_lifecycle": (
                    "NOT_AUTHORIZED",
                    "APPROVED",
                    "SUSPENDED",
                    "REVOKED",
                    "EXPIRED",
                ),
                "activation_prerequisites": (
                    "M5 engineering complete",
                    "all required operational components READY",
                    "zero unresolved reconciliation blockers",
                    "zero unresolved recovery blockers",
                    "database and migrations healthy",
                    "venue and runtime integrity PASS",
                    "explicit PaperAccount",
                    "explicit PaperVenue",
                    "versioned PaperExecutionPolicy",
                    "versioned PaperExecutionModelSet",
                    "explicit MarketDataAuthority",
                    "explicit RuntimePolicy",
                    "explicit human governance approval",
                    "known kill-switch state",
                    "operator startup checklist PASS",
                    "LIVE separately disabled",
                ),
                "paper_activation_authorized": False,
                "paper_enabled": False,
                "live_separate_and_disabled": True,
            },
            "decision",
            NAMESPACES[1],
        )

    @model_validator(mode="after")
    def validate_authority(self) -> Self:
        if self.m5_05_decision_hash != M5_05_DECISION_HASH:
            raise ValueError("M5-05 decision authority differs")
        _check(self, "decision", NAMESPACES[1])
        return self


class M5PaperOperationalReadinessEvaluation(DomainModel):
    evaluation_id: UUID
    decision_hash: Sha256Hex
    m5_05_evaluation_hash: Sha256Hex
    scenario_results: tuple[M5PaperOperationalScenarioResult, ...]
    zero_side_effects: M5PaperOperationalZeroSideEffects
    close_positions_gap: Literal["PAPER_CLOSE_POSITIONS_AUTOMATION_NOT_IMPLEMENTED"]
    kill_switch_revocation_gap_retained: Literal[True]
    state: Literal["M5_PAPER_OPERATIONAL_READINESS_READY"]
    handoff: Literal["READY_FOR_M5_PAPER_ENGINEERING_CLOSURE"]
    evaluation_hash: Sha256Hex

    @classmethod
    def create(
        cls, decision: M5PaperActivationGovernanceDecision
    ) -> M5PaperOperationalReadinessEvaluation:
        return _finish(
            cls,
            {
                "decision_hash": decision.decision_hash,
                "m5_05_evaluation_hash": M5_05_EVALUATION_HASH,
                "scenario_results": tuple(
                    M5PaperOperationalScenarioResult(
                        name=name,
                        status="PASS",
                        authority="DETERMINISTIC_GOVERNANCE_ENGINEERING_ONLY",
                    )
                    for name in SCENARIO_NAMES
                ),
                "zero_side_effects": M5PaperOperationalZeroSideEffects(),
                "close_positions_gap": (
                    "PAPER_CLOSE_POSITIONS_AUTOMATION_NOT_IMPLEMENTED"
                ),
                "kill_switch_revocation_gap_retained": True,
                "state": "M5_PAPER_OPERATIONAL_READINESS_READY",
                "handoff": "READY_FOR_M5_PAPER_ENGINEERING_CLOSURE",
            },
            "evaluation",
            NAMESPACES[2],
        )

    @model_validator(mode="after")
    def validate_scenarios(self) -> Self:
        if (
            self.m5_05_evaluation_hash != M5_05_EVALUATION_HASH
            or len(self.scenario_results) != len(SCENARIO_NAMES)
            or tuple(item.name for item in self.scenario_results) != SCENARIO_NAMES
        ):
            raise ValueError("M5-06 scenario registry differs")
        _check(self, "evaluation", NAMESPACES[2])
        return self


class M5PaperOperationsTraceabilityFoundation(DomainModel):
    foundation_id: UUID
    evaluation_hash: Sha256Hex
    m5_05_traceability_hash: Sha256Hex
    traceability_chain: tuple[str, ...]
    direct_database_operator_actions: Literal[False]
    durable_economic_fact_deletion: Literal[False]
    foundation_hash: Sha256Hex

    @classmethod
    def create(
        cls, evaluation: M5PaperOperationalReadinessEvaluation
    ) -> M5PaperOperationsTraceabilityFoundation:
        return _finish(
            cls,
            {
                "evaluation_hash": evaluation.evaluation_hash,
                "m5_05_traceability_hash": M5_05_TRACEABILITY_HASH,
                "traceability_chain": (
                    "OperatorCommand",
                    "OperatorAudit",
                    "ReadinessSnapshot",
                    "StartupOrShutdownCheck",
                    "Incident",
                    "Governance",
                    "RuntimeAndVenueState",
                    "ExecutionAndAccountingLinkage",
                ),
                "direct_database_operator_actions": False,
                "durable_economic_fact_deletion": False,
            },
            "foundation",
            NAMESPACES[3],
        )

    @model_validator(mode="after")
    def validate_authority(self) -> Self:
        if self.m5_05_traceability_hash != M5_05_TRACEABILITY_HASH:
            raise ValueError("M5-05 traceability authority differs")
        _check(self, "foundation", NAMESPACES[3])
        return self


class M5PaperOperationalArtifactError(RuntimeError):
    pass


class M5PaperOperationalArtifactStore:
    NAMES = (
        "m5_paper_operational_readiness_architecture.json",
        "m5_paper_activation_governance_decision.json",
        "m5_paper_operational_readiness_evaluation.json",
        "m5_paper_operations_traceability_foundation.json",
    )

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def paths(self) -> tuple[Path, ...]:
        return tuple(self.root / name for name in self.NAMES)

    def write_all(self, values: tuple[DomainModel, ...]) -> tuple[Path, ...]:
        if len(values) != 4:
            raise M5PaperOperationalArtifactError("artifact count differs")
        existence = tuple(path.exists() for path in self.paths())
        if any(existence) and not all(existence):
            raise M5PaperOperationalArtifactError("partial artifact set")
        for path, value in zip(self.paths(), values, strict=True):
            _write(self.root, path, value)
        return self.paths()

    def load_all(
        self,
    ) -> tuple[
        M5PaperOperationalReadinessArchitecture,
        M5PaperActivationGovernanceDecision,
        M5PaperOperationalReadinessEvaluation,
        M5PaperOperationsTraceabilityFoundation,
    ]:
        values = (
            _load(self.root, self.paths()[0], M5PaperOperationalReadinessArchitecture),
            _load(self.root, self.paths()[1], M5PaperActivationGovernanceDecision),
            _load(self.root, self.paths()[2], M5PaperOperationalReadinessEvaluation),
            _load(self.root, self.paths()[3], M5PaperOperationsTraceabilityFoundation),
        )
        architecture, decision, evaluation, foundation = values
        if (
            decision.architecture_hash != architecture.architecture_hash
            or evaluation.decision_hash != decision.decision_hash
            or foundation.evaluation_hash != evaluation.evaluation_hash
        ):
            raise M5PaperOperationalArtifactError("artifact authority chain differs")
        return values


def create_m5_paper_operational_artifacts() -> tuple[
    M5PaperOperationalReadinessArchitecture,
    M5PaperActivationGovernanceDecision,
    M5PaperOperationalReadinessEvaluation,
    M5PaperOperationsTraceabilityFoundation,
]:
    architecture = M5PaperOperationalReadinessArchitecture.create()
    decision = M5PaperActivationGovernanceDecision.create(architecture)
    evaluation = M5PaperOperationalReadinessEvaluation.create(decision)
    foundation = M5PaperOperationsTraceabilityFoundation.create(evaluation)
    return architecture, decision, evaluation, foundation


def _write(root: Path, path: Path, value: BaseModel) -> None:
    if not path.resolve().is_relative_to(root) or path.is_symlink():
        raise M5PaperOperationalArtifactError("unsafe artifact path")
    content = value.model_dump_json(indent=2).encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if not path.is_file() or path.read_bytes() != content:
            raise M5PaperOperationalArtifactError("artifact conflict")
        return
    temporary = path.with_suffix(".tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except OSError as exc:
        raise M5PaperOperationalArtifactError("artifact write failed") from exc


def _load(root: Path, path: Path, model: type[_Loaded]) -> _Loaded:
    if (
        not path.resolve().is_relative_to(root)
        or path.is_symlink()
        or not path.is_file()
    ):
        raise M5PaperOperationalArtifactError("artifact absent or unsafe")
    try:
        return model.model_validate_json(path.read_bytes())
    except (OSError, ValidationError, ValueError) as exc:
        raise M5PaperOperationalArtifactError("artifact integrity failure") from exc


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
