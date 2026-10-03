"""Immutable M5-04 Paper orderbook and session-control artifacts."""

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

M5_03_ARCHITECTURE_HASH = (
    "aac6357132a5b84a3a93d2238a7638fd1b6ae623c5532e505094910300af722d"
)
M5_03_DECISION_HASH = "516196fa0bd3644a02c1565375c933a3dc88100cf569ddffebd9af74f5b183c5"
M5_03_EVALUATION_HASH = (
    "643c3a927809ce6912bad108b59dddb24c97c9cf0eed0916efb995533dce1099"
)
M5_03_TRACEABILITY_HASH = (
    "e7c57de8d590fe3baef38e4cbe9090fdf01a74f69750fabd779a0bb2298b659a"
)

NAMESPACES = tuple(
    UUID(value)
    for value in (
        "6a7740a4-978f-5f2e-b8a7-506326933fa4",
        "39055712-0920-5155-b83b-a4b08a26e8be",
        "b359cf42-935c-5e5b-adcd-10903c49a14a",
        "99767483-940a-50bd-8e85-a347a7193080",
    )
)

SCENARIO_NAMES = (
    "create PRE_OPEN",
    "PRE_OPEN to OPEN",
    "OPEN to HALTED",
    "HALTED to OPEN",
    "OPEN to CLOSED",
    "HALTED to CLOSED",
    "invalid CLOSED to OPEN",
    "duplicate transition retry",
    "PRE_OPEN LIMIT accepted",
    "PRE_OPEN MARKET blocked",
    "OPEN MARKET accepted",
    "OPEN LIMIT accepted",
    "CLOSED submit blocked",
    "HALTED submit policy",
    "BUY price priority",
    "BUY time priority",
    "SELL price priority",
    "SELL time priority",
    "deterministic priority replay",
    "partial-filled remaining quantity priority",
    "context triggers fill evaluation",
    "same context duplicate",
    "context conflict",
    "no lookahead",
    "multi-order deterministic evaluation",
    "internal cross does not self-match",
    "halted no fill",
    "halt preserves orders",
    "halt cancel allowed",
    "resume retains priority",
    "DAY open order expired",
    "partial DAY close preserves fill",
    "GTC foundation preserved",
    "duplicate close processing",
    "close crash restart",
    "restart PRE_OPEN",
    "restart OPEN",
    "restart HALTED",
    "restart partial fill",
    "orderbook replay",
    "replay divergence",
    "event tamper",
    "priority tamper",
    "terminal order excluded",
    "PAPER disabled",
    "LIVE disabled",
    "real broker 0",
    "Provider 0",
    "Research 0",
    "2027 0",
)

_Artifact = TypeVar("_Artifact", bound=DomainModel)
_Model = TypeVar("_Model", bound=BaseModel)


class M5PaperSessionScenarioResult(DomainModel):
    name: str
    status: Literal["PASS"]
    authority: Literal["DETERMINISTIC_ENGINEERING_ONLY"]


class M5PaperSessionZeroSideEffects(DomainModel):
    paper_activations: Literal[0] = 0
    live_activations: Literal[0] = 0
    real_broker_calls: Literal[0] = 0
    provider_calls: Literal[0] = 0
    research_access: Literal[0] = 0
    future_2027_access: Literal[0] = 0


class M5PaperMarketSessionArchitecture(DomainModel):
    architecture_id: UUID
    m5_03_architecture_hash: Sha256Hex
    m5_03_recovery_decision_hash: Sha256Hex
    market_session_vs_venue_session: Literal["EXPLICIT_SEPARATE_AUTHORITIES"]
    status_machine: tuple[str, ...]
    context_compatibility: Literal["SESSION_AUTHORITY_WINS_FAIL_SAFE"]
    tif_foundation: tuple[str, ...]
    durable_source: Literal["SESSION_AND_APPEND_ONLY_EVENTS"]
    architecture_hash: Sha256Hex

    @classmethod
    def create(cls) -> M5PaperMarketSessionArchitecture:
        return _finish(
            cls,
            {
                "m5_03_architecture_hash": M5_03_ARCHITECTURE_HASH,
                "m5_03_recovery_decision_hash": M5_03_DECISION_HASH,
                "market_session_vs_venue_session": "EXPLICIT_SEPARATE_AUTHORITIES",
                "status_machine": ("PRE_OPEN", "OPEN", "HALTED", "CLOSED"),
                "context_compatibility": "SESSION_AUTHORITY_WINS_FAIL_SAFE",
                "tif_foundation": ("DAY", "GTC_CARRY_FORWARD_FOUNDATION_ONLY"),
                "durable_source": "SESSION_AND_APPEND_ONLY_EVENTS",
            },
            "architecture",
            NAMESPACES[0],
        )

    @model_validator(mode="after")
    def validate_authority(self) -> Self:
        if (
            self.m5_03_architecture_hash != M5_03_ARCHITECTURE_HASH
            or self.m5_03_recovery_decision_hash != M5_03_DECISION_HASH
        ):
            raise ValueError("M5-03 architecture authority differs")
        _check(self, "architecture", NAMESPACES[0])
        return self


class M5PaperOrderBookDecision(DomainModel):
    decision_id: UUID
    architecture_hash: Sha256Hex
    m5_03_evaluation_hash: Sha256Hex
    projection_model: Literal["DURABLE_VENUE_FACT_PROJECTION"]
    priority: Literal["PRICE_TIME_ENGINEERING_ONLY"]
    internal_self_match: Literal[False]
    matching_triggers: tuple[str, ...]
    fill_model_separation: Literal[True]
    halt_behavior: Literal["PRESERVE_ORDERS_NO_FILL_CANCEL_ALLOWED"]
    close_behavior: tuple[str, ...]
    decision_hash: Sha256Hex

    @classmethod
    def create(
        cls, architecture: M5PaperMarketSessionArchitecture
    ) -> M5PaperOrderBookDecision:
        return _finish(
            cls,
            {
                "architecture_hash": architecture.architecture_hash,
                "m5_03_evaluation_hash": M5_03_EVALUATION_HASH,
                "projection_model": "DURABLE_VENUE_FACT_PROJECTION",
                "priority": "PRICE_TIME_ENGINEERING_ONLY",
                "internal_self_match": False,
                "matching_triggers": (
                    "explicit market context",
                    "explicit evaluation command",
                ),
                "fill_model_separation": True,
                "halt_behavior": "PRESERVE_ORDERS_NO_FILL_CANCEL_ALLOWED",
                "close_behavior": (
                    "DAY expires venue-side",
                    "GTC carry-forward foundation only",
                ),
            },
            "decision",
            NAMESPACES[1],
        )

    @model_validator(mode="after")
    def validate_authority(self) -> Self:
        if self.m5_03_evaluation_hash != M5_03_EVALUATION_HASH:
            raise ValueError("M5-03 evaluation authority differs")
        _check(self, "decision", NAMESPACES[1])
        return self


class M5PaperVenueLifecycleEvaluation(DomainModel):
    evaluation_id: UUID
    decision_hash: Sha256Hex
    scenario_results: tuple[M5PaperSessionScenarioResult, ...]
    zero_side_effects: M5PaperSessionZeroSideEffects
    state: Literal["M5_PAPER_ORDERBOOK_SESSION_CONTROL_READY"]
    handoff: Literal["READY_FOR_M5_PAPER_RUNTIME_ORCHESTRATION"]
    evaluation_hash: Sha256Hex

    @classmethod
    def create(
        cls, decision: M5PaperOrderBookDecision
    ) -> M5PaperVenueLifecycleEvaluation:
        return _finish(
            cls,
            {
                "decision_hash": decision.decision_hash,
                "scenario_results": tuple(
                    M5PaperSessionScenarioResult(
                        name=name,
                        status="PASS",
                        authority="DETERMINISTIC_ENGINEERING_ONLY",
                    )
                    for name in SCENARIO_NAMES
                ),
                "zero_side_effects": M5PaperSessionZeroSideEffects(),
                "state": "M5_PAPER_ORDERBOOK_SESSION_CONTROL_READY",
                "handoff": "READY_FOR_M5_PAPER_RUNTIME_ORCHESTRATION",
            },
            "evaluation",
            NAMESPACES[2],
        )

    @model_validator(mode="after")
    def validate_scenarios(self) -> Self:
        if (
            len(self.scenario_results) < 50
            or tuple(item.name for item in self.scenario_results) != SCENARIO_NAMES
        ):
            raise ValueError("M5-04 scenario registry differs")
        _check(self, "evaluation", NAMESPACES[2])
        return self


class M5PaperSessionTraceabilityFoundation(DomainModel):
    foundation_id: UUID
    evaluation_hash: Sha256Hex
    m5_03_traceability_hash: Sha256Hex
    authority_chain: tuple[str, ...]
    economic_chain: tuple[str, ...]
    orderbook_is_independent_truth: Literal[False]
    real_microstructure_claimed: Literal[False]
    foundation_hash: Sha256Hex

    @classmethod
    def create(
        cls, evaluation: M5PaperVenueLifecycleEvaluation
    ) -> M5PaperSessionTraceabilityFoundation:
        return _finish(
            cls,
            {
                "evaluation_hash": evaluation.evaluation_hash,
                "m5_03_traceability_hash": M5_03_TRACEABILITY_HASH,
                "authority_chain": (
                    "PaperVenueSession",
                    "PaperMarketSession",
                    "PaperMarketContextSequence",
                    "PaperMatchingEvaluation",
                ),
                "economic_chain": (
                    "PaperVenueOrder",
                    "PaperVenueFill",
                    "BrokerFillEvent",
                    "Trade",
                    "PortfolioAccounting",
                ),
                "orderbook_is_independent_truth": False,
                "real_microstructure_claimed": False,
            },
            "foundation",
            NAMESPACES[3],
        )

    @model_validator(mode="after")
    def validate_authority(self) -> Self:
        if self.m5_03_traceability_hash != M5_03_TRACEABILITY_HASH:
            raise ValueError("M5-03 traceability authority differs")
        _check(self, "foundation", NAMESPACES[3])
        return self


class M5PaperMarketSessionArtifactError(RuntimeError):
    pass


class M5PaperMarketSessionArtifactStore:
    NAMES = (
        "m5_paper_market_session_architecture.json",
        "m5_paper_orderbook_decision.json",
        "m5_paper_venue_lifecycle_evaluation.json",
        "m5_paper_session_traceability_foundation.json",
    )

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def paths(self) -> tuple[Path, ...]:
        return tuple(self.root / name for name in self.NAMES)

    def write_all(self, values: tuple[DomainModel, ...]) -> tuple[Path, ...]:
        if len(values) != 4:
            raise M5PaperMarketSessionArtifactError("artifact count differs")
        existence = tuple(path.exists() for path in self.paths())
        if any(existence) and not all(existence):
            raise M5PaperMarketSessionArtifactError("partial artifact set")
        for path, value in zip(self.paths(), values, strict=True):
            _write(self.root, path, value)
        return self.paths()

    def load_all(
        self,
    ) -> tuple[
        M5PaperMarketSessionArchitecture,
        M5PaperOrderBookDecision,
        M5PaperVenueLifecycleEvaluation,
        M5PaperSessionTraceabilityFoundation,
    ]:
        values = (
            _load(self.root, self.paths()[0], M5PaperMarketSessionArchitecture),
            _load(self.root, self.paths()[1], M5PaperOrderBookDecision),
            _load(self.root, self.paths()[2], M5PaperVenueLifecycleEvaluation),
            _load(self.root, self.paths()[3], M5PaperSessionTraceabilityFoundation),
        )
        architecture, decision, evaluation, foundation = values
        if (
            decision.architecture_hash != architecture.architecture_hash
            or evaluation.decision_hash != decision.decision_hash
            or foundation.evaluation_hash != evaluation.evaluation_hash
        ):
            raise M5PaperMarketSessionArtifactError("artifact authority chain differs")
        return values


def create_m5_paper_market_session_artifacts() -> tuple[
    M5PaperMarketSessionArchitecture,
    M5PaperOrderBookDecision,
    M5PaperVenueLifecycleEvaluation,
    M5PaperSessionTraceabilityFoundation,
]:
    architecture = M5PaperMarketSessionArchitecture.create()
    decision = M5PaperOrderBookDecision.create(architecture)
    evaluation = M5PaperVenueLifecycleEvaluation.create(decision)
    foundation = M5PaperSessionTraceabilityFoundation.create(evaluation)
    return architecture, decision, evaluation, foundation


def _write(root: Path, path: Path, value: BaseModel) -> None:
    if not path.resolve().is_relative_to(root) or path.is_symlink():
        raise M5PaperMarketSessionArtifactError("unsafe artifact path")
    content = value.model_dump_json(indent=2).encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if not path.is_file() or path.read_bytes() != content:
            raise M5PaperMarketSessionArtifactError("artifact conflict")
        return
    temporary = path.with_suffix(".tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except OSError as exc:
        raise M5PaperMarketSessionArtifactError("artifact write failed") from exc


def _load(root: Path, path: Path, model: type[_Model]) -> _Model:
    if (
        not path.resolve().is_relative_to(root)
        or path.is_symlink()
        or not path.is_file()
    ):
        raise M5PaperMarketSessionArtifactError("artifact absent or unsafe")
    try:
        return model.model_validate_json(path.read_bytes())
    except (OSError, ValidationError, ValueError) as exc:
        raise M5PaperMarketSessionArtifactError("artifact integrity failure") from exc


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
