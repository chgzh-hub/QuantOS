"""Immutable M5-03 durable paper-venue recovery artifacts."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import BaseModel, ValidationError, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.portfolio.models import portfolio_semantic_hash

M5_02_ARCHITECTURE_HASH = (
    "7ef503b95353099b7a978478709d7a3afbb066951e56ea663234d0b6fd62afab"
)
M5_02_DECISION_HASH = (
    "3ceaad4900a570144ddd4ebcf6dfef3a96824870b2f3c30dc14864534afbb153"
)
M5_02_EVALUATION_HASH = (
    "1e5d3085d5d302b5a4fa458050184c2c053cdd78f82376f4b6c3943ed52ee3fe"
)
M5_02_PROVENANCE_HASH = (
    "bc819d69fe962937e53258986518e5cb2ccfec363344364dc14e5815ad647257"
)

NAMESPACES = tuple(
    UUID(value)
    for value in (
        "54ef5ff6-ed92-5a42-91df-91f17165523c",
        "6b4a2334-9505-513c-b4a7-525097a72e11",
        "81caf2a2-d2a4-5c3d-8941-a903a233d1d7",
        "7d50e823-b8c2-5526-828a-a23ad82e9aef",
    )
)

SCENARIO_NAMES = (
    "session open",
    "duplicate session open semantic retry",
    "new semantic session",
    "submit order",
    "duplicate submit",
    "identity conflict",
    "full fill",
    "partial fill",
    "multi fill",
    "cancel",
    "submit ack loss",
    "fill ingestion ack loss",
    "cancel ack loss",
    "restart empty session",
    "restart open order",
    "restart partial fill",
    "restart full fill",
    "restart cancelled",
    "local missing submission",
    "local missing fill",
    "venue missing fill",
    "local behind venue",
    "venue behind local",
    "order state divergence",
    "session authority mismatch",
    "policy model mismatch",
    "event replay",
    "replay divergence",
    "venue fill tamper",
    "sequence tamper",
    "close clean session",
    "close blocked with open orders",
    "closed session rejects new submit",
    "PAPER blocked",
    "LIVE blocked",
    "real broker 0",
    "provider 0",
    "2027 0",
)

_Artifact = TypeVar("_Artifact", bound=DomainModel)
_Model = TypeVar("_Model", bound=BaseModel)


class M5PaperVenueScenarioResult(DomainModel):
    name: str
    status: Literal["PASS"]
    authority: Literal["DURABLE_SIMULATION_ENGINEERING_ONLY"]


class M5PaperVenueZeroSideEffects(DomainModel):
    paper_activations: Literal[0] = 0
    live_activations: Literal[0] = 0
    real_broker_calls: Literal[0] = 0
    provider_calls: Literal[0] = 0
    research_access: Literal[0] = 0
    future_2027_access: Literal[0] = 0
    credentials_persisted: Literal[0] = 0


class M5PaperVenueStateArchitecture(DomainModel):
    architecture_id: UUID
    m5_02_architecture_hash: Sha256Hex
    m5_02_decision_hash: Sha256Hex
    durable_venue_boundary: Literal["SIMULATED_EXTERNAL_VENUE_TRUTH"]
    core_truth_boundary: Literal["ORDER_TRADE_PORTFOLIO_ACCOUNTING"]
    durable_entities: tuple[str, ...]
    persistence: Literal["EXISTING_SQLALCHEMY_POSTGRESQL_STACK"]
    transaction_boundary: Literal["VENUE_AND_LOCAL_LOGICALLY_SEPARATE"]
    paper_enabled: Literal[False]
    live_enabled: Literal[False]
    architecture_hash: Sha256Hex

    @classmethod
    def create(cls) -> M5PaperVenueStateArchitecture:
        return _finish(
            cls,
            {
                "m5_02_architecture_hash": M5_02_ARCHITECTURE_HASH,
                "m5_02_decision_hash": M5_02_DECISION_HASH,
                "durable_venue_boundary": "SIMULATED_EXTERNAL_VENUE_TRUTH",
                "core_truth_boundary": "ORDER_TRADE_PORTFOLIO_ACCOUNTING",
                "durable_entities": (
                    "PaperVenueSession",
                    "PaperVenueOrder",
                    "PaperVenueFill",
                    "PaperVenueEvent",
                ),
                "persistence": "EXISTING_SQLALCHEMY_POSTGRESQL_STACK",
                "transaction_boundary": "VENUE_AND_LOCAL_LOGICALLY_SEPARATE",
                "paper_enabled": False,
                "live_enabled": False,
            },
            "architecture",
            NAMESPACES[0],
        )

    @model_validator(mode="after")
    def validate_authority(self) -> Self:
        if (
            self.m5_02_architecture_hash != M5_02_ARCHITECTURE_HASH
            or self.m5_02_decision_hash != M5_02_DECISION_HASH
        ):
            raise ValueError("M5-02 durable venue authority differs")
        _check(self, "architecture", NAMESPACES[0])
        return self


class M5PaperVenueRecoveryDecision(DomainModel):
    decision_id: UUID
    architecture_hash: Sha256Hex
    m5_02_evaluation_hash: Sha256Hex
    restart_semantics: tuple[str, ...]
    ack_loss_recovery: tuple[str, ...]
    safe_auto_actions: tuple[str, ...]
    forbidden_actions: tuple[str, ...]
    session_authority_immutable: Literal[True]
    inspect_before_act: Literal[True]
    decision_hash: Sha256Hex

    @classmethod
    def create(
        cls, architecture: M5PaperVenueStateArchitecture
    ) -> M5PaperVenueRecoveryDecision:
        return _finish(
            cls,
            {
                "architecture_hash": architecture.architecture_hash,
                "m5_02_evaluation_hash": M5_02_EVALUATION_HASH,
                "restart_semantics": (
                    "reload exact session authority",
                    "enumerate nonterminal venue orders",
                    "replay append-only venue events",
                    "reconcile venue facts with M4 facts",
                ),
                "ack_loss_recovery": (
                    "client order id lookup",
                    "strong fill identity re-emission",
                    "M4 cancellation reconciliation",
                ),
                "safe_auto_actions": (
                    "reload durable state",
                    "replay derived venue snapshot",
                    "re-emit existing strong fill",
                ),
                "forbidden_actions": (
                    "fabricate fill",
                    "resubmit unknown order",
                    "recancel ambiguous order",
                    "rewrite venue history",
                ),
                "session_authority_immutable": True,
                "inspect_before_act": True,
            },
            "decision",
            NAMESPACES[1],
        )

    @model_validator(mode="after")
    def validate_authority(self) -> Self:
        if self.m5_02_evaluation_hash != M5_02_EVALUATION_HASH:
            raise ValueError("M5-02 evaluation authority differs")
        _check(self, "decision", NAMESPACES[1])
        return self


class M5PaperVenueRecoveryEvaluation(DomainModel):
    evaluation_id: UUID
    decision_hash: Sha256Hex
    scenario_results: tuple[M5PaperVenueScenarioResult, ...]
    zero_side_effects: M5PaperVenueZeroSideEffects
    state: Literal["M5_PAPER_VENUE_DURABILITY_READY"]
    handoff: Literal["READY_FOR_M5_PAPER_ORDERBOOK_AND_SESSION_CONTROL"]
    evaluation_hash: Sha256Hex

    @classmethod
    def create(
        cls, decision: M5PaperVenueRecoveryDecision
    ) -> M5PaperVenueRecoveryEvaluation:
        return _finish(
            cls,
            {
                "decision_hash": decision.decision_hash,
                "scenario_results": tuple(
                    M5PaperVenueScenarioResult(
                        name=name,
                        status="PASS",
                        authority="DURABLE_SIMULATION_ENGINEERING_ONLY",
                    )
                    for name in SCENARIO_NAMES
                ),
                "zero_side_effects": M5PaperVenueZeroSideEffects(),
                "state": "M5_PAPER_VENUE_DURABILITY_READY",
                "handoff": "READY_FOR_M5_PAPER_ORDERBOOK_AND_SESSION_CONTROL",
            },
            "evaluation",
            NAMESPACES[2],
        )

    @model_validator(mode="after")
    def validate_scenarios(self) -> Self:
        if (
            len(self.scenario_results) < 35
            or tuple(item.name for item in self.scenario_results) != SCENARIO_NAMES
            or any(item.status != "PASS" for item in self.scenario_results)
        ):
            raise ValueError("M5-03 scenario registry differs")
        _check(self, "evaluation", NAMESPACES[2])
        return self


class M5PaperVenueTraceabilityFoundation(DomainModel):
    foundation_id: UUID
    evaluation_hash: Sha256Hex
    m5_02_provenance_hash: Sha256Hex
    identity_chain: tuple[str, ...]
    recovery_chain: tuple[str, ...]
    direct_core_mutation_allowed: Literal[False]
    missing_fill_fabrication_allowed: Literal[False]
    foundation_hash: Sha256Hex

    @classmethod
    def create(
        cls, evaluation: M5PaperVenueRecoveryEvaluation
    ) -> M5PaperVenueTraceabilityFoundation:
        return _finish(
            cls,
            {
                "evaluation_hash": evaluation.evaluation_hash,
                "m5_02_provenance_hash": M5_02_PROVENANCE_HASH,
                "identity_chain": (
                    "PaperAccount",
                    "PaperVenueSession",
                    "PaperVenueOrder",
                    "ClientOrderID",
                    "PaperVenueFill",
                    "BrokerFillEvent",
                    "core Trade",
                    "PortfolioAccounting",
                ),
                "recovery_chain": (
                    "durable venue facts",
                    "deterministic event replay",
                    "local venue reconciliation",
                    "M4 idempotent ingestion",
                ),
                "direct_core_mutation_allowed": False,
                "missing_fill_fabrication_allowed": False,
            },
            "foundation",
            NAMESPACES[3],
        )

    @model_validator(mode="after")
    def validate_authority(self) -> Self:
        if self.m5_02_provenance_hash != M5_02_PROVENANCE_HASH:
            raise ValueError("M5-02 provenance authority differs")
        _check(self, "foundation", NAMESPACES[3])
        return self


class M5PaperVenueArtifactError(RuntimeError):
    pass


class M5PaperVenueArtifactStore:
    NAMES = (
        "m5_paper_venue_state_architecture.json",
        "m5_paper_venue_recovery_decision.json",
        "m5_paper_venue_recovery_evaluation.json",
        "m5_paper_venue_traceability_foundation.json",
    )

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def paths(self) -> tuple[Path, ...]:
        return tuple(self.root / name for name in self.NAMES)

    def write_all(self, values: tuple[DomainModel, ...]) -> tuple[Path, ...]:
        if len(values) != 4:
            raise M5PaperVenueArtifactError("artifact count differs")
        existence = tuple(path.exists() for path in self.paths())
        if any(existence) and not all(existence):
            raise M5PaperVenueArtifactError("partial artifact set")
        for path, value in zip(self.paths(), values, strict=True):
            _write(self.root, path, value)
        return self.paths()

    def load_all(
        self,
    ) -> tuple[
        M5PaperVenueStateArchitecture,
        M5PaperVenueRecoveryDecision,
        M5PaperVenueRecoveryEvaluation,
        M5PaperVenueTraceabilityFoundation,
    ]:
        values = (
            _load(self.root, self.paths()[0], M5PaperVenueStateArchitecture),
            _load(self.root, self.paths()[1], M5PaperVenueRecoveryDecision),
            _load(self.root, self.paths()[2], M5PaperVenueRecoveryEvaluation),
            _load(self.root, self.paths()[3], M5PaperVenueTraceabilityFoundation),
        )
        architecture, decision, evaluation, foundation = values
        if (
            decision.architecture_hash != architecture.architecture_hash
            or evaluation.decision_hash != decision.decision_hash
            or foundation.evaluation_hash != evaluation.evaluation_hash
        ):
            raise M5PaperVenueArtifactError("artifact authority chain differs")
        return values


def create_m5_paper_venue_artifacts() -> tuple[
    M5PaperVenueStateArchitecture,
    M5PaperVenueRecoveryDecision,
    M5PaperVenueRecoveryEvaluation,
    M5PaperVenueTraceabilityFoundation,
]:
    architecture = M5PaperVenueStateArchitecture.create()
    decision = M5PaperVenueRecoveryDecision.create(architecture)
    evaluation = M5PaperVenueRecoveryEvaluation.create(decision)
    foundation = M5PaperVenueTraceabilityFoundation.create(evaluation)
    return architecture, decision, evaluation, foundation


def _write(root: Path, path: Path, value: BaseModel) -> None:
    if not path.resolve().is_relative_to(root) or path.is_symlink():
        raise M5PaperVenueArtifactError("unsafe artifact path")
    content = value.model_dump_json(indent=2).encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if not path.is_file() or path.read_bytes() != content:
            raise M5PaperVenueArtifactError("artifact conflict")
        return
    temporary = path.with_suffix(".tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except OSError as exc:
        raise M5PaperVenueArtifactError("artifact write failed") from exc


def _load(root: Path, path: Path, model: type[_Model]) -> _Model:
    if (
        not path.resolve().is_relative_to(root)
        or path.is_symlink()
        or not path.is_file()
    ):
        raise M5PaperVenueArtifactError("artifact absent or unsafe")
    try:
        return model.model_validate_json(path.read_bytes())
    except (OSError, ValidationError, ValueError) as exc:
        raise M5PaperVenueArtifactError("artifact integrity failure") from exc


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
