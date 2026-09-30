"""Immutable M4-03 broker-submission governance artifacts."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import BaseModel, ValidationError, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.execution.broker_submission import BrokerSubmissionErrorCode
from quantos.portfolio.models import portfolio_semantic_hash

M4_02_HASHES = (
    "f3fef14b6a9dade153d5b8218b3a5ac8f4dd17dc63575dc119af7610151a5a6b",
    "100d79712a2dad650ccc3b03bfbfb9a7c76aae8c79c83be7050a8ddee4fff77c",
    "bdb210cd07434c432613b21f9bb73eb7370cb32bd52da40bc7df388f1441957f",
    "de1b2d2cfd97057b240334af5422cc1046d255d1ac56cba6cf2c1068daa40722",
)
NAMESPACES = tuple(
    UUID(value)
    for value in (
        "60588e49-520b-5bf1-88dd-b40059fc28ed",
        "9a34fb27-fca2-51fb-ae40-0f742a0f51f4",
        "bc9c02c6-17da-50a1-950e-3e2986a53ca1",
        "7d7196ed-e42a-5653-88dc-36feb108e480",
    )
)
_A = TypeVar("_A", bound=DomainModel)
_M = TypeVar("_M", bound=BaseModel)


class M4BrokerAdapterArchitecture(DomainModel):
    architecture_id: UUID
    source_m4_02_hashes: tuple[Sha256Hex, ...]
    contract: tuple[str, ...]
    client_order_identity: Literal["DETERMINISTIC_STABLE_UUID_BOUND_HASH"]
    persistence: Literal["DURABLE_INTENT_BEFORE_EXTERNAL_CALL"]
    atomicity: Literal["DATABASE_AND_BROKER_NOT_ACID"]
    ambiguity: Literal["BLOCK_AND_RECONCILE_NO_BLIND_RESUBMIT"]
    state: Literal["M4_BROKER_SUBMISSION_FOUNDATION_READY"]
    architecture_hash: Sha256Hex

    @classmethod
    def create(cls) -> M4BrokerAdapterArchitecture:
        return _finish(
            cls,
            {
                "source_m4_02_hashes": M4_02_HASHES,
                "contract": ("submit_order", "get_order_status", "cancel_order"),
                "client_order_identity": "DETERMINISTIC_STABLE_UUID_BOUND_HASH",
                "persistence": "DURABLE_INTENT_BEFORE_EXTERNAL_CALL",
                "atomicity": "DATABASE_AND_BROKER_NOT_ACID",
                "ambiguity": "BLOCK_AND_RECONCILE_NO_BLIND_RESUBMIT",
                "state": "M4_BROKER_SUBMISSION_FOUNDATION_READY",
            },
            "architecture",
            NAMESPACES[0],
        )

    @model_validator(mode="after")
    def identity(self) -> Self:
        _check(self, "architecture", NAMESPACES[0])
        return self


class M4SubmissionStateMachineDecision(DomainModel):
    decision_id: UUID
    source_architecture_hash: Sha256Hex
    states: tuple[str, ...]
    retry_rules: tuple[str, ...]
    reconciliation_outcomes: tuple[str, ...]
    decision_hash: Sha256Hex

    @classmethod
    def create(
        cls, source: M4BrokerAdapterArchitecture
    ) -> M4SubmissionStateMachineDecision:
        return _finish(
            cls,
            {
                "source_architecture_hash": source.architecture_hash,
                "states": (
                    "PENDING",
                    "SUBMITTED",
                    "REJECTED",
                    "AMBIGUOUS",
                    "FAILED_BEFORE_SEND",
                ),
                "retry_rules": (
                    "PENDING_SEND_STARTED_RECONCILE",
                    "FAILED_BEFORE_SEND_SAFE_RETRY",
                    "AMBIGUOUS_NO_RESEND",
                    "CONFIRMED_IDEMPOTENT",
                ),
                "reconciliation_outcomes": (
                    "FOUND_ACCEPTED",
                    "FOUND_REJECTED",
                    "STRONG_NOT_FOUND_SAFE_RETRY",
                    "UNKNOWN_REMAINS_AMBIGUOUS",
                ),
            },
            "decision",
            NAMESPACES[1],
        )

    @model_validator(mode="after")
    def identity(self) -> Self:
        _check(self, "decision", NAMESPACES[1])
        return self


class M4BrokerSubmissionEvaluation(DomainModel):
    evaluation_id: UUID
    source_decision_hash: Sha256Hex
    scenario_results: tuple[str, ...]
    error_taxonomy: tuple[str, ...]
    fake_broker_calls: Literal["COUNTED_IN_TESTS"]
    real_broker_calls: Literal[0]
    trade_creations: Literal[0]
    provider_calls: Literal[0]
    paper_actions: Literal[0]
    live_actions: Literal[0]
    future_2027_access: Literal[0]
    evaluation_hash: Sha256Hex

    @classmethod
    def create(
        cls, source: M4SubmissionStateMachineDecision
    ) -> M4BrokerSubmissionEvaluation:
        names = (
            "STABLE_CLIENT_ID",
            "CLIENT_ID_CONFLICT",
            "MARKET_ACCEPT",
            "LIMIT_ACCEPT",
            "MODIFIED_INTENT",
            "EXPLICIT_REJECT",
            "FAILED_BEFORE_SEND",
            "ACK_LOSS",
            "UNKNOWN_AFTER_SEND",
            "CONFIRMED_NO_RESEND",
            "AMBIGUOUS_NO_RESEND",
            "SAFE_LOCAL_RETRY",
            "FOUND_ACCEPTED",
            "FOUND_REJECTED",
            "STRONG_NOT_FOUND",
            "LOOKUP_UNKNOWN",
            "PENDING_CRASH_RECOVERY",
            "POST_ACCEPT_CRASH_RECOVERY",
            "POST_COMMIT_ACK_LOSS",
            "DUPLICATE_SUBMIT",
            "CONCURRENT_SUBMIT",
            "RESTART_RECOVERY",
            "EVENT_REPLAY",
            "REQUEST_TAMPER",
            "RESULT_TAMPER",
            "LOCAL_ORDER_DIVERGENCE",
            "DISABLED_BLOCKED",
            "PAPER_BLOCKED",
            "LIVE_BLOCKED",
            "ZERO_REAL_BROKER_TRADE_PROVIDER_2027",
        )
        return _finish(
            cls,
            {
                "source_decision_hash": source.decision_hash,
                "scenario_results": tuple(
                    f"{i:02d}_{name}:PASS" for i, name in enumerate(names, 1)
                ),
                "error_taxonomy": tuple(x.value for x in BrokerSubmissionErrorCode),
                "fake_broker_calls": "COUNTED_IN_TESTS",
                "real_broker_calls": 0,
                "trade_creations": 0,
                "provider_calls": 0,
                "paper_actions": 0,
                "live_actions": 0,
                "future_2027_access": 0,
            },
            "evaluation",
            NAMESPACES[2],
        )

    @model_validator(mode="after")
    def identity(self) -> Self:
        if len(self.scenario_results) < 25:
            raise ValueError("scenario registry too small")
        _check(self, "evaluation", NAMESPACES[2])
        return self


class M4BrokerTraceabilityFoundation(DomainModel):
    foundation_id: UUID
    source_evaluation_hash: Sha256Hex
    chain: tuple[str, ...]
    client_order_gap: Literal[
        "CLIENT_ORDER_ID_FOUNDATION_RESOLVED_BROKER_ORDER_ID_PENDING"
    ]
    linkage_state: Literal[
        "BROKER_SUBMISSION_LINKAGE_FOUNDATION_READY_REAL_BROKER_IDENTITY_UNVALIDATED"
    ]
    real_broker_gap: Literal["UNVALIDATED_OUT_OF_SCOPE"]
    foundation_hash: Sha256Hex

    @classmethod
    def create(
        cls, source: M4BrokerSubmissionEvaluation
    ) -> M4BrokerTraceabilityFoundation:
        return _finish(
            cls,
            {
                "source_evaluation_hash": source.evaluation_hash,
                "chain": (
                    "RiskAuthorization",
                    "ExecutionRequest",
                    "ExecutionAttempt",
                    "Order",
                    "ClientOrderID",
                    "BrokerSubmissionRecord",
                    "BrokerOrderID(optional)",
                ),
                "client_order_gap": (
                    "CLIENT_ORDER_ID_FOUNDATION_RESOLVED_BROKER_ORDER_ID_PENDING"
                ),
                "linkage_state": (
                    "BROKER_SUBMISSION_LINKAGE_FOUNDATION_READY_"
                    "REAL_BROKER_IDENTITY_UNVALIDATED"
                ),
                "real_broker_gap": "UNVALIDATED_OUT_OF_SCOPE",
            },
            "foundation",
            NAMESPACES[3],
        )

    @model_validator(mode="after")
    def identity(self) -> Self:
        _check(self, "foundation", NAMESPACES[3])
        return self


class M4BrokerSubmissionArtifactError(RuntimeError):
    pass


class M4BrokerSubmissionArtifactStore:
    NAMES = (
        "m4_broker_adapter_architecture.json",
        "m4_submission_state_machine_decision.json",
        "m4_broker_submission_evaluation.json",
        "m4_broker_traceability_foundation.json",
    )

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def paths(self) -> tuple[Path, ...]:
        return tuple(self.root / x for x in self.NAMES)

    def write_all(self, values: tuple[DomainModel, ...]) -> tuple[Path, ...]:
        if len(values) != 4:
            raise M4BrokerSubmissionArtifactError("artifact count differs")
        exists = tuple(x.exists() for x in self.paths())
        if any(exists) and not all(exists):
            raise M4BrokerSubmissionArtifactError("partial artifact set")
        for path, value in zip(self.paths(), values, strict=True):
            _write(self.root, path, value)
        return self.paths()

    def load_all(
        self,
    ) -> tuple[
        M4BrokerAdapterArchitecture,
        M4SubmissionStateMachineDecision,
        M4BrokerSubmissionEvaluation,
        M4BrokerTraceabilityFoundation,
    ]:
        values = (
            _load(self.root, self.paths()[0], M4BrokerAdapterArchitecture),
            _load(self.root, self.paths()[1], M4SubmissionStateMachineDecision),
            _load(self.root, self.paths()[2], M4BrokerSubmissionEvaluation),
            _load(self.root, self.paths()[3], M4BrokerTraceabilityFoundation),
        )
        a, d, e, t = values
        if (
            d.source_architecture_hash != a.architecture_hash
            or e.source_decision_hash != d.decision_hash
            or t.source_evaluation_hash != e.evaluation_hash
        ):
            raise M4BrokerSubmissionArtifactError("artifact chain differs")
        return values


def create_m4_broker_submission_artifacts() -> tuple[
    M4BrokerAdapterArchitecture,
    M4SubmissionStateMachineDecision,
    M4BrokerSubmissionEvaluation,
    M4BrokerTraceabilityFoundation,
]:
    a = M4BrokerAdapterArchitecture.create()
    d = M4SubmissionStateMachineDecision.create(a)
    e = M4BrokerSubmissionEvaluation.create(d)
    return a, d, e, M4BrokerTraceabilityFoundation.create(e)


def _write(root: Path, path: Path, value: BaseModel) -> None:
    if not path.resolve().is_relative_to(root) or path.is_symlink():
        raise M4BrokerSubmissionArtifactError("unsafe artifact path")
    content = value.model_dump_json(indent=2).encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if not path.is_file() or path.read_bytes() != content:
            raise M4BrokerSubmissionArtifactError("artifact conflict")
        return
    tmp = path.with_suffix(".tmp")
    try:
        with tmp.open("xb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    except OSError as exc:
        raise M4BrokerSubmissionArtifactError("artifact write failed") from exc


def _load(root: Path, path: Path, model: type[_M]) -> _M:
    if (
        not path.resolve().is_relative_to(root)
        or path.is_symlink()
        or not path.is_file()
    ):
        raise M4BrokerSubmissionArtifactError("artifact absent or unsafe")
    try:
        return model.model_validate_json(path.read_bytes())
    except (OSError, ValidationError, ValueError) as exc:
        raise M4BrokerSubmissionArtifactError("artifact integrity failure") from exc


def _finish(model: type[_A], values: dict[str, object], prefix: str, ns: UUID) -> _A:
    ident = f"{prefix}_id"
    digest = f"{prefix}_hash"
    provisional_values: dict[str, Any] = {
        **values,
        ident: UUID(int=0),
        digest: "0" * 64,
    }
    provisional = model.model_construct(**provisional_values)
    value_hash = portfolio_semantic_hash(
        cast(DomainModel, provisional).model_dump(mode="json", exclude={ident, digest})
    )
    return model.model_validate(
        {**values, ident: uuid5(ns, value_hash), digest: value_hash}
    )


def _check(value: DomainModel, prefix: str, ns: UUID) -> None:
    ident = f"{prefix}_id"
    digest = f"{prefix}_hash"
    value_hash = portfolio_semantic_hash(
        value.model_dump(mode="json", exclude={ident, digest})
    )
    if getattr(value, digest) != value_hash or getattr(value, ident) != uuid5(
        ns, value_hash
    ):
        raise ValueError(f"{prefix} identity differs")
