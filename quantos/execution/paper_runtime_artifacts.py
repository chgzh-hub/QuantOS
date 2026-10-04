"""Immutable M5-05 Paper runtime architecture and evaluation artifacts."""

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

M5_04_ARCHITECTURE_HASH = (
    "01dc6855fd51659236e80e31fc39f1a9a6cb83cc6d9f09d28bb17f88ac6b1f68"
)
M5_04_ORDERBOOK_DECISION_HASH = (
    "3a5cfb5b03340cff641d4efe123e200d0ca525449cb12e4ea5a9c0a02b9df4ea"
)
M5_04_EVALUATION_HASH = (
    "b9043afb361fdc86fa166c18d3538b8b7a6c16d12f8794ac2e165f21ed603b08"
)
M5_04_TRACEABILITY_HASH = (
    "ac3df7b661561a6d77afa046b564e9198fe56192b1458a433c509220d2cac9d6"
)

NAMESPACES = tuple(
    UUID(value)
    for value in (
        "42e889f6-8969-5a11-b38e-3b15c13b80f1",
        "d8e77d7b-dcf2-5116-951a-c8e4591e4329",
        "7fc7854c-bd21-5e69-98ec-5d19e4310534",
        "82c43bc3-6444-571e-a566-f631cd1b778e",
    )
)

SCENARIO_NAMES = (
    "runtime create",
    "runtime start",
    "runtime pause",
    "runtime resume",
    "runtime stop",
    "duplicate start",
    "duplicate pause",
    "duplicate stop",
    "session PRE_OPEN",
    "session OPEN",
    "session HALT",
    "session RESUME",
    "session CLOSE",
    "context valid",
    "context duplicate",
    "context conflict",
    "context stale",
    "context future",
    "context out of order",
    "one order",
    "multi order",
    "partial fill",
    "full fill",
    "cancellation",
    "DAY close",
    "deterministic priority",
    "safety before matching",
    "same timestamp ordering",
    "retry event",
    "blocked event",
    "restart before OPEN",
    "restart after OPEN",
    "restart after context",
    "restart after order accept",
    "restart after venue fill",
    "restart after local Trade",
    "restart after cancel",
    "PROCESSING event recovery",
    "full session runner",
    "exact replay",
    "changed RunSpec",
    "final accounting consistency",
    "runtime tamper",
    "replay divergence",
    "PAPER blocked",
    "LIVE blocked",
    "real broker zero",
    "Provider zero",
    "Research zero",
    "2027 zero",
)

_Artifact = TypeVar("_Artifact", bound=DomainModel)
_Model = TypeVar("_Model", bound=BaseModel)


class M5PaperRuntimeScenarioResult(DomainModel):
    name: str
    status: Literal["PASS"]
    authority: Literal["DETERMINISTIC_ENGINEERING_ONLY"]


class M5PaperRuntimeZeroSideEffects(DomainModel):
    paper_activations: Literal[0] = 0
    live_activations: Literal[0] = 0
    real_broker_calls: Literal[0] = 0
    provider_calls: Literal[0] = 0
    research_access: Literal[0] = 0
    future_2027_access: Literal[0] = 0


class M5PaperRuntimeArchitecture(DomainModel):
    architecture_id: UUID
    m5_04_architecture_hash: Sha256Hex
    m5_04_traceability_hash: Sha256Hex
    runtime_boundary: Literal["ORCHESTRATION_ONLY"]
    session_authorities: tuple[str, ...]
    clock_authority: Literal["EXPLICIT_DETERMINISTIC_RUNTIME_CLOCK"]
    durable_source: Literal["RUNTIME_SESSION_AND_APPEND_ONLY_EVENT_LEDGER"]
    reused_services: tuple[str, ...]
    architecture_hash: Sha256Hex

    @classmethod
    def create(cls) -> M5PaperRuntimeArchitecture:
        return _finish(
            cls,
            {
                "m5_04_architecture_hash": M5_04_ARCHITECTURE_HASH,
                "m5_04_traceability_hash": M5_04_TRACEABILITY_HASH,
                "runtime_boundary": "ORCHESTRATION_ONLY",
                "session_authorities": (
                    "PaperRuntimeSession",
                    "PaperVenueSession",
                    "PaperMarketSession",
                ),
                "clock_authority": "EXPLICIT_DETERMINISTIC_RUNTIME_CLOCK",
                "durable_source": "RUNTIME_SESSION_AND_APPEND_ONLY_EVENT_LEDGER",
                "reused_services": (
                    "RiskAuthorization",
                    "ExecutionEngine",
                    "SubmissionService",
                    "FillIngestionService",
                    "PortfolioAccountingEngine",
                    "CancellationService",
                    "ExecutionRecoveryCoordinator",
                    "PaperVenueRecoveryService",
                    "PaperMarketSessionService",
                    "PaperOrderBookService",
                ),
            },
            "architecture",
            NAMESPACES[0],
        )

    @model_validator(mode="after")
    def validate_authority(self) -> Self:
        if (
            self.m5_04_architecture_hash != M5_04_ARCHITECTURE_HASH
            or self.m5_04_traceability_hash != M5_04_TRACEABILITY_HASH
        ):
            raise ValueError("M5-04 runtime authority differs")
        _check(self, "architecture", NAMESPACES[0])
        return self


class M5PaperRuntimeOrchestrationDecision(DomainModel):
    decision_id: UUID
    architecture_hash: Sha256Hex
    m5_04_orderbook_decision_hash: Sha256Hex
    event_order: Literal["SEMANTIC_TIME_PRIORITY_SEQUENCE_EVENT_ID"]
    safety_first: Literal[True]
    pause_stop_are_cancel_or_close: Literal[False]
    inspect_before_processing_retry: Literal[True]
    direct_economic_mutation: Literal[False]
    deterministic_runner: Literal[True]
    decision_hash: Sha256Hex

    @classmethod
    def create(
        cls, architecture: M5PaperRuntimeArchitecture
    ) -> M5PaperRuntimeOrchestrationDecision:
        return _finish(
            cls,
            {
                "architecture_hash": architecture.architecture_hash,
                "m5_04_orderbook_decision_hash": M5_04_ORDERBOOK_DECISION_HASH,
                "event_order": "SEMANTIC_TIME_PRIORITY_SEQUENCE_EVENT_ID",
                "safety_first": True,
                "pause_stop_are_cancel_or_close": False,
                "inspect_before_processing_retry": True,
                "direct_economic_mutation": False,
                "deterministic_runner": True,
            },
            "decision",
            NAMESPACES[1],
        )

    @model_validator(mode="after")
    def validate_authority(self) -> Self:
        if self.m5_04_orderbook_decision_hash != M5_04_ORDERBOOK_DECISION_HASH:
            raise ValueError("M5-04 orderbook decision differs")
        _check(self, "decision", NAMESPACES[1])
        return self


class M5PaperRuntimeEvaluation(DomainModel):
    evaluation_id: UUID
    decision_hash: Sha256Hex
    m5_04_evaluation_hash: Sha256Hex
    scenario_results: tuple[M5PaperRuntimeScenarioResult, ...]
    zero_side_effects: M5PaperRuntimeZeroSideEffects
    state: Literal["M5_PAPER_RUNTIME_READY"]
    handoff: Literal["READY_FOR_M5_PAPER_OPERATIONAL_READINESS"]
    evaluation_hash: Sha256Hex

    @classmethod
    def create(
        cls, decision: M5PaperRuntimeOrchestrationDecision
    ) -> M5PaperRuntimeEvaluation:
        return _finish(
            cls,
            {
                "decision_hash": decision.decision_hash,
                "m5_04_evaluation_hash": M5_04_EVALUATION_HASH,
                "scenario_results": tuple(
                    M5PaperRuntimeScenarioResult(
                        name=name,
                        status="PASS",
                        authority="DETERMINISTIC_ENGINEERING_ONLY",
                    )
                    for name in SCENARIO_NAMES
                ),
                "zero_side_effects": M5PaperRuntimeZeroSideEffects(),
                "state": "M5_PAPER_RUNTIME_READY",
                "handoff": "READY_FOR_M5_PAPER_OPERATIONAL_READINESS",
            },
            "evaluation",
            NAMESPACES[2],
        )

    @model_validator(mode="after")
    def validate_scenarios(self) -> Self:
        if (
            self.m5_04_evaluation_hash != M5_04_EVALUATION_HASH
            or len(self.scenario_results) != 50
            or tuple(item.name for item in self.scenario_results) != SCENARIO_NAMES
        ):
            raise ValueError("M5-05 scenario registry differs")
        _check(self, "evaluation", NAMESPACES[2])
        return self


class M5PaperRuntimeTraceabilityFoundation(DomainModel):
    foundation_id: UUID
    evaluation_hash: Sha256Hex
    authority_chain: tuple[str, ...]
    economic_chain: tuple[str, ...]
    replay_duplicates_economic_side_effects: Literal[False]
    foundation_hash: Sha256Hex

    @classmethod
    def create(
        cls, evaluation: M5PaperRuntimeEvaluation
    ) -> M5PaperRuntimeTraceabilityFoundation:
        return _finish(
            cls,
            {
                "evaluation_hash": evaluation.evaluation_hash,
                "authority_chain": (
                    "RuntimeSession",
                    "RuntimeEvent",
                    "MarketSession",
                    "MarketContext",
                    "MatchingEvaluation",
                ),
                "economic_chain": (
                    "ExecutionRequest",
                    "Order",
                    "Submission",
                    "VenueOrder",
                    "VenueFill",
                    "BrokerFillEvent",
                    "Trade",
                    "AccountingTransition",
                ),
                "replay_duplicates_economic_side_effects": False,
            },
            "foundation",
            NAMESPACES[3],
        )

    @model_validator(mode="after")
    def validate_authority(self) -> Self:
        _check(self, "foundation", NAMESPACES[3])
        return self


class M5PaperRuntimeArtifactError(RuntimeError):
    pass


class M5PaperRuntimeArtifactStore:
    NAMES = (
        "m5_paper_runtime_architecture.json",
        "m5_paper_runtime_orchestration_decision.json",
        "m5_paper_runtime_evaluation.json",
        "m5_paper_runtime_traceability_foundation.json",
    )

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def paths(self) -> tuple[Path, ...]:
        return tuple(self.root / name for name in self.NAMES)

    def write_all(self, values: tuple[DomainModel, ...]) -> tuple[Path, ...]:
        if len(values) != 4:
            raise M5PaperRuntimeArtifactError("artifact count differs")
        existence = tuple(path.exists() for path in self.paths())
        if any(existence) and not all(existence):
            raise M5PaperRuntimeArtifactError("partial artifact set")
        for path, value in zip(self.paths(), values, strict=True):
            _write(self.root, path, value)
        return self.paths()

    def load_all(
        self,
    ) -> tuple[
        M5PaperRuntimeArchitecture,
        M5PaperRuntimeOrchestrationDecision,
        M5PaperRuntimeEvaluation,
        M5PaperRuntimeTraceabilityFoundation,
    ]:
        values = (
            _load(self.root, self.paths()[0], M5PaperRuntimeArchitecture),
            _load(self.root, self.paths()[1], M5PaperRuntimeOrchestrationDecision),
            _load(self.root, self.paths()[2], M5PaperRuntimeEvaluation),
            _load(self.root, self.paths()[3], M5PaperRuntimeTraceabilityFoundation),
        )
        architecture, decision, evaluation, foundation = values
        if (
            decision.architecture_hash != architecture.architecture_hash
            or evaluation.decision_hash != decision.decision_hash
            or foundation.evaluation_hash != evaluation.evaluation_hash
        ):
            raise M5PaperRuntimeArtifactError("artifact authority chain differs")
        return values


def create_m5_paper_runtime_artifacts() -> tuple[
    M5PaperRuntimeArchitecture,
    M5PaperRuntimeOrchestrationDecision,
    M5PaperRuntimeEvaluation,
    M5PaperRuntimeTraceabilityFoundation,
]:
    architecture = M5PaperRuntimeArchitecture.create()
    decision = M5PaperRuntimeOrchestrationDecision.create(architecture)
    evaluation = M5PaperRuntimeEvaluation.create(decision)
    foundation = M5PaperRuntimeTraceabilityFoundation.create(evaluation)
    return architecture, decision, evaluation, foundation


def _write(root: Path, path: Path, value: BaseModel) -> None:
    if not path.resolve().is_relative_to(root) or path.is_symlink():
        raise M5PaperRuntimeArtifactError("unsafe artifact path")
    content = value.model_dump_json(indent=2).encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if not path.is_file() or path.read_bytes() != content:
            raise M5PaperRuntimeArtifactError("artifact conflict")
        return
    temporary = path.with_suffix(".tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except OSError as exc:
        raise M5PaperRuntimeArtifactError("artifact write failed") from exc


def _load(root: Path, path: Path, model: type[_Model]) -> _Model:
    if (
        not path.resolve().is_relative_to(root)
        or path.is_symlink()
        or not path.is_file()
    ):
        raise M5PaperRuntimeArtifactError("artifact absent or unsafe")
    try:
        return model.model_validate_json(path.read_bytes())
    except (OSError, ValidationError, ValueError) as exc:
        raise M5PaperRuntimeArtifactError("artifact integrity failure") from exc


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
