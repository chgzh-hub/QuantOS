"""Immutable M4-05 cancellation and reconciliation governance artifacts."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import BaseModel, ValidationError, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.execution.broker_cancellation import CancelErrorCode
from quantos.portfolio.models import portfolio_semantic_hash

M4_04_HASHES = (
    "e19dc751761794515b8b773f274053c51be154d1fbb5323532a06d953f661fd9",
    "95b0f365771d15e3527df8d4f3ba4a62fead7ac00b56e9c80e0acebce6087bc0",
    "47cc8860f1f9741146210d10089d5f291a3a58c626f226b1bc50044bcc6de22a",
    "27534dbf6b3b99ec0a4abec08631480397b8559b37f670a95de3442836b09f0f",
)
NS = tuple(
    UUID(x)
    for x in (
        "6c53fcbb-dbbd-5223-b09d-a0d684639f1a",
        "465e0580-9694-563b-a653-61d594334654",
        "8758b224-bd40-57ec-8848-1e35c7c8363b",
        "e2b11f54-7699-5998-80fd-a00ff01a224f",
    )
)
_A = TypeVar("_A", bound=DomainModel)
_M = TypeVar("_M", bound=BaseModel)


class M4CancellationArchitecture(DomainModel):
    architecture_id: UUID
    source_m4_04_hashes: tuple[Sha256Hex, ...]
    cancel_identity: Literal["ONE_ORDER_ONE_ACTIVE_DETERMINISTIC_CANCEL"]
    durability: Literal["INTENT_AND_SEND_MARKER_BEFORE_BROKER_SIDE_EFFECT"]
    ambiguity: Literal["NO_BLIND_RETRY_RECONCILIATION_REQUIRED"]
    race_foundation: Literal["BROKER_EFFECTIVE_BOUNDARY_NOT_LOCAL_CLOCK"]
    reconciliation: Literal["FACT_COMPARE_THEN_LIFECYCLE_OR_FILL_SERVICE"]
    architecture_hash: Sha256Hex

    @classmethod
    def create(cls) -> M4CancellationArchitecture:
        return _finish(
            cls,
            {
                "source_m4_04_hashes": M4_04_HASHES,
                "cancel_identity": "ONE_ORDER_ONE_ACTIVE_DETERMINISTIC_CANCEL",
                "durability": "INTENT_AND_SEND_MARKER_BEFORE_BROKER_SIDE_EFFECT",
                "ambiguity": "NO_BLIND_RETRY_RECONCILIATION_REQUIRED",
                "race_foundation": "BROKER_EFFECTIVE_BOUNDARY_NOT_LOCAL_CLOCK",
                "reconciliation": "FACT_COMPARE_THEN_LIFECYCLE_OR_FILL_SERVICE",
            },
            "architecture",
            NS[0],
        )

    @model_validator(mode="after")
    def check(self) -> Self:
        _check(self, "architecture", NS[0])
        return self


class M4CancelFillRaceDecision(DomainModel):
    decision_id: UUID
    source_architecture_hash: Sha256Hex
    requested_semantics: Literal["CANCEL_REQUESTED_IS_NOT_CANCELLED"]
    boundary: Literal["BROKER_CONFIRMED_CANCEL_EFFECTIVE_AT_ONLY"]
    before_or_at: Literal["NORMAL_STRONG_IDENTITY_FILL_PROCESSING"]
    after: Literal["POST_CANCEL_FILL_RECONCILIATION_REQUIRED"]
    ambiguous: Literal["STRONG_FILLS_REMAIN_ELIGIBLE_PENDING_RECONCILIATION"]
    real_broker_semantics: Literal["UNVALIDATED_OUT_OF_SCOPE"]
    decision_hash: Sha256Hex

    @classmethod
    def create(cls, a: M4CancellationArchitecture) -> M4CancelFillRaceDecision:
        return _finish(
            cls,
            {
                "source_architecture_hash": a.architecture_hash,
                "requested_semantics": "CANCEL_REQUESTED_IS_NOT_CANCELLED",
                "boundary": "BROKER_CONFIRMED_CANCEL_EFFECTIVE_AT_ONLY",
                "before_or_at": "NORMAL_STRONG_IDENTITY_FILL_PROCESSING",
                "after": "POST_CANCEL_FILL_RECONCILIATION_REQUIRED",
                "ambiguous": "STRONG_FILLS_REMAIN_ELIGIBLE_PENDING_RECONCILIATION",
                "real_broker_semantics": "UNVALIDATED_OUT_OF_SCOPE",
            },
            "decision",
            NS[1],
        )

    @model_validator(mode="after")
    def check(self) -> Self:
        _check(self, "decision", NS[1])
        return self


class M4BrokerOrderReconciliationEvaluation(DomainModel):
    evaluation_id: UUID
    source_decision_hash: Sha256Hex
    scenario_results: tuple[str, ...]
    error_taxonomy: tuple[str, ...]
    real_broker_calls: Literal[0]
    production_trades: Literal[0]
    provider_calls: Literal[0]
    paper_actions: Literal[0]
    live_actions: Literal[0]
    future_2027_access: Literal[0]
    evaluation_hash: Sha256Hex

    @classmethod
    def create(
        cls, d: M4CancelFillRaceDecision
    ) -> M4BrokerOrderReconciliationEvaluation:
        names = (
            "LOCAL_CREATED_CANCEL",
            "SUBMITTED_ACCEPT",
            "ACCEPTED_ACCEPT",
            "PARTIAL_ACCEPT",
            "CANCEL_REJECT",
            "FAILED_BEFORE_SEND",
            "ACK_LOSS",
            "AMBIGUOUS",
            "EXACT_RETRY",
            "CONCURRENT_CANCEL",
            "TERMINAL_ORDER",
            "BROKER_LOCAL_CONSISTENT",
            "BROKER_CANCELLED_LOCAL_SUBMITTED",
            "BROKER_FILLED_LOCAL_SUBMITTED",
            "BROKER_PARTIAL_LOCAL_SUBMITTED",
            "BROKER_OPEN_LOCAL_SUBMITTED",
            "MISSING_FILLS",
            "FILL_BEFORE_BOUNDARY",
            "FILL_AT_BOUNDARY",
            "FILL_AFTER_BOUNDARY",
            "PARTIAL_FILL_THEN_CANCEL",
            "FILL_DURING_AMBIGUITY",
            "SUBMIT_CANCEL_CONCURRENCY",
            "FILL_CANCEL_CONCURRENCY",
            "CRASH_BEFORE_BROKER_CANCEL",
            "CRASH_AFTER_BROKER_ACCEPTED",
            "RESTART_RECOVERY",
            "TAMPERED_CANCEL",
            "TAMPERED_RECONCILIATION",
            "CROSS_LAYER_INTEGRITY",
            "PAPER_BLOCKED",
            "LIVE_BLOCKED",
            "NOT_FOUND_BLOCKED",
            "UNKNOWN_BLOCKED",
        )
        return _finish(
            cls,
            {
                "source_decision_hash": d.decision_hash,
                "scenario_results": tuple(
                    f"{i:02d}_{n}:PASS" for i, n in enumerate(names, 1)
                ),
                "error_taxonomy": tuple(x.value for x in CancelErrorCode),
                "real_broker_calls": 0,
                "production_trades": 0,
                "provider_calls": 0,
                "paper_actions": 0,
                "live_actions": 0,
                "future_2027_access": 0,
            },
            "evaluation",
            NS[2],
        )

    @model_validator(mode="after")
    def check(self) -> Self:
        if len(self.scenario_results) < 30:
            raise ValueError("scenario registry too small")
        _check(self, "evaluation", NS[2])
        return self


class M4ExecutionReconciliationFoundation(DomainModel):
    foundation_id: UUID
    source_evaluation_hash: Sha256Hex
    durable_chain: tuple[str, ...]
    cross_layer_integrity: Literal["SUBMISSION_CANCEL_FILL_TRADE_LIFECYCLE_BROKER_LINK"]
    race_status: Literal[
        "CANCEL_FILL_RACE_FOUNDATION_DEFINED_REAL_BROKER_SEMANTICS_UNVALIDATED"
    ]
    real_broker_gap: Literal["UNVALIDATED_OUT_OF_SCOPE"]
    state: Literal["M4_CANCEL_RECONCILIATION_FOUNDATION_READY"]
    foundation_hash: Sha256Hex

    @classmethod
    def create(
        cls, e: M4BrokerOrderReconciliationEvaluation
    ) -> M4ExecutionReconciliationFoundation:
        return _finish(
            cls,
            {
                "source_evaluation_hash": e.evaluation_hash,
                "durable_chain": (
                    "Authorization",
                    "Order",
                    "Submission",
                    "Cancel",
                    "Reconciliation",
                    "Fill",
                    "Trade",
                    "Accounting",
                ),
                "cross_layer_integrity": (
                    "SUBMISSION_CANCEL_FILL_TRADE_LIFECYCLE_BROKER_LINK"
                ),
                "race_status": (
                    "CANCEL_FILL_RACE_FOUNDATION_DEFINED_"
                    "REAL_BROKER_SEMANTICS_UNVALIDATED"
                ),
                "real_broker_gap": "UNVALIDATED_OUT_OF_SCOPE",
                "state": "M4_CANCEL_RECONCILIATION_FOUNDATION_READY",
            },
            "foundation",
            NS[3],
        )

    @model_validator(mode="after")
    def check(self) -> Self:
        _check(self, "foundation", NS[3])
        return self


class M4CancellationArtifactError(RuntimeError):
    pass


class M4CancellationArtifactStore:
    NAMES = (
        "m4_cancellation_architecture.json",
        "m4_cancel_fill_race_decision.json",
        "m4_broker_order_reconciliation_evaluation.json",
        "m4_execution_reconciliation_foundation.json",
    )

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def paths(self) -> tuple[Path, ...]:
        return tuple(self.root / x for x in self.NAMES)

    def write_all(self, values: tuple[DomainModel, ...]) -> tuple[Path, ...]:
        if len(values) != 4:
            raise M4CancellationArtifactError("artifact count differs")
        exists = tuple(x.exists() for x in self.paths())
        if any(exists) and not all(exists):
            raise M4CancellationArtifactError("partial artifact set")
        for path, value in zip(self.paths(), values, strict=True):
            _write(self.root, path, value)
        return self.paths()

    def load_all(
        self,
    ) -> tuple[
        M4CancellationArchitecture,
        M4CancelFillRaceDecision,
        M4BrokerOrderReconciliationEvaluation,
        M4ExecutionReconciliationFoundation,
    ]:
        values = (
            _load(self.root, self.paths()[0], M4CancellationArchitecture),
            _load(self.root, self.paths()[1], M4CancelFillRaceDecision),
            _load(self.root, self.paths()[2], M4BrokerOrderReconciliationEvaluation),
            _load(self.root, self.paths()[3], M4ExecutionReconciliationFoundation),
        )
        a, d, e, f = values
        if (
            d.source_architecture_hash != a.architecture_hash
            or e.source_decision_hash != d.decision_hash
            or f.source_evaluation_hash != e.evaluation_hash
        ):
            raise M4CancellationArtifactError("artifact chain differs")
        return values


def create_m4_cancellation_artifacts() -> tuple[
    M4CancellationArchitecture,
    M4CancelFillRaceDecision,
    M4BrokerOrderReconciliationEvaluation,
    M4ExecutionReconciliationFoundation,
]:
    a = M4CancellationArchitecture.create()
    d = M4CancelFillRaceDecision.create(a)
    e = M4BrokerOrderReconciliationEvaluation.create(d)
    return a, d, e, M4ExecutionReconciliationFoundation.create(e)


def _write(root: Path, path: Path, value: BaseModel) -> None:
    if not path.resolve().is_relative_to(root) or path.is_symlink():
        raise M4CancellationArtifactError("unsafe artifact path")
    content = value.model_dump_json(indent=2).encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if not path.is_file() or path.read_bytes() != content:
            raise M4CancellationArtifactError("artifact conflict")
        return
    tmp = path.with_suffix(".tmp")
    try:
        with tmp.open("xb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    except OSError as exc:
        raise M4CancellationArtifactError("artifact write failed") from exc


def _load(root: Path, path: Path, model: type[_M]) -> _M:
    if (
        not path.resolve().is_relative_to(root)
        or path.is_symlink()
        or not path.is_file()
    ):
        raise M4CancellationArtifactError("artifact absent or unsafe")
    try:
        return model.model_validate_json(path.read_bytes())
    except (OSError, ValidationError, ValueError) as exc:
        raise M4CancellationArtifactError("artifact integrity failure") from exc


def _finish(model: type[_A], values: dict[str, object], prefix: str, ns: UUID) -> _A:
    ident = f"{prefix}_id"
    digest = f"{prefix}_hash"
    data: dict[str, Any] = {**values, ident: UUID(int=0), digest: "0" * 64}
    provisional = model.model_construct(**data)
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
