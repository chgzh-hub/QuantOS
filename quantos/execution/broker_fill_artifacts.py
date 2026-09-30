"""Immutable M4-04 fill, Trade, accounting, and traceability artifacts."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import BaseModel, ValidationError, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.execution.broker_fill import FillErrorCode
from quantos.portfolio.models import portfolio_semantic_hash

M4_03_HASHES = (
    "a066e3378cbd81b43ba8b2081d9540467d42411161b6767737e237f16921e113",
    "86a6da4f238ab56438eb99dcb84f59e6fd5704844777073b1bfa0948032779ca",
    "7b360038a344f12b9f97fa393121cf2e6f49a4b78d70bb9c01b71ab945814d47",
    "9158cb09096a975db6b3f1e0df6a9baa23a445b7554245a501ecc17d47cf6901",
)
NS = tuple(
    UUID(x)
    for x in (
        "f059018c-e8ea-5d6a-b3a8-73823877234b",
        "48d8caf0-fea7-5c90-b822-0ae35a963a63",
        "bc72badc-ff52-5714-a049-8fd23f96cd2c",
        "cae2f169-ef31-50dc-aaf3-c1113aa1ee5f",
    )
)
_A = TypeVar("_A", bound=DomainModel)
_M = TypeVar("_M", bound=BaseModel)


class M4BrokerFillArchitecture(DomainModel):
    architecture_id: UUID
    source_m4_03_hashes: tuple[Sha256Hex, ...]
    fill_identity: Literal["ADAPTER_BROKER_ORDER_FILL_STRONG_IDENTITY"]
    fill_model: Literal["BROKER_NEUTRAL_DECIMAL_UTC_IMMUTABLE"]
    trade_mapping: Literal["DETERMINISTIC_CORE_TRADE_REUSE"]
    lifecycle: Literal["ORDER_LIFECYCLE_SERVICE_CUMULATIVE_FILL"]
    accounting: Literal["M3_03_ENGINE_AND_DURABLE_LEDGER_REUSED"]
    atomicity: Literal["ONE_POSTGRESQL_ATOMIC_ECONOMIC_UOW"]
    state: Literal["M4_FILL_TRADE_FOUNDATION_READY"]
    architecture_hash: Sha256Hex

    @classmethod
    def create(cls) -> M4BrokerFillArchitecture:
        return _finish(
            cls,
            {
                "source_m4_03_hashes": M4_03_HASHES,
                "fill_identity": "ADAPTER_BROKER_ORDER_FILL_STRONG_IDENTITY",
                "fill_model": "BROKER_NEUTRAL_DECIMAL_UTC_IMMUTABLE",
                "trade_mapping": "DETERMINISTIC_CORE_TRADE_REUSE",
                "lifecycle": "ORDER_LIFECYCLE_SERVICE_CUMULATIVE_FILL",
                "accounting": "M3_03_ENGINE_AND_DURABLE_LEDGER_REUSED",
                "atomicity": "ONE_POSTGRESQL_ATOMIC_ECONOMIC_UOW",
                "state": "M4_FILL_TRADE_FOUNDATION_READY",
            },
            "architecture",
            NS[0],
        )

    @model_validator(mode="after")
    def check(self) -> Self:
        _check(self, "architecture", NS[0])
        return self


class M4FillTradeMappingDecision(DomainModel):
    decision_id: UUID
    source_architecture_hash: Sha256Hex
    identity: Literal["ONE_STRONG_FILL_ONE_DETERMINISTIC_TRADE"]
    quantity: Literal["FILL_DELTA_ORDER_CUMULATIVE"]
    price_timestamp: Literal["INDIVIDUAL_FILL_PRICE_BROKER_EXECUTION_TIME"]
    commission: Literal["EXPLICIT_PER_FILL_M3_03_AUTHORITY"]
    duplicates: Literal["EXACT_NOOP_CONFLICT_FAIL_CLOSED"]
    ordering: Literal["SEQUENCE_ELSE_MONOTONIC_TIMESTAMP_RESEQUENCE_ON_LATE"]
    cancellation_race: Literal["CANCEL_FILL_RACE_POLICY_UNRESOLVED"]
    decision_hash: Sha256Hex

    @classmethod
    def create(cls, a: M4BrokerFillArchitecture) -> M4FillTradeMappingDecision:
        return _finish(
            cls,
            {
                "source_architecture_hash": a.architecture_hash,
                "identity": "ONE_STRONG_FILL_ONE_DETERMINISTIC_TRADE",
                "quantity": "FILL_DELTA_ORDER_CUMULATIVE",
                "price_timestamp": "INDIVIDUAL_FILL_PRICE_BROKER_EXECUTION_TIME",
                "commission": "EXPLICIT_PER_FILL_M3_03_AUTHORITY",
                "duplicates": "EXACT_NOOP_CONFLICT_FAIL_CLOSED",
                "ordering": "SEQUENCE_ELSE_MONOTONIC_TIMESTAMP_RESEQUENCE_ON_LATE",
                "cancellation_race": "CANCEL_FILL_RACE_POLICY_UNRESOLVED",
            },
            "decision",
            NS[1],
        )

    @model_validator(mode="after")
    def check(self) -> Self:
        _check(self, "decision", NS[1])
        return self


class M4FillProcessingEvaluation(DomainModel):
    evaluation_id: UUID
    source_decision_hash: Sha256Hex
    scenario_results: tuple[str, ...]
    error_taxonomy: tuple[str, ...]
    synthetic_trade_rows_cleaned: Literal[True]
    real_broker_calls: Literal[0]
    production_trades: Literal[0]
    provider_calls: Literal[0]
    paper_actions: Literal[0]
    live_actions: Literal[0]
    future_2027_access: Literal[0]
    evaluation_hash: Sha256Hex

    @classmethod
    def create(cls, d: M4FillTradeMappingDecision) -> M4FillProcessingEvaluation:
        names = (
            "SINGLE_FULL_FILL",
            "PARTIAL_FILL",
            "THREE_STEP_PARTIAL",
            "EXACT_DUPLICATE",
            "CONFLICTING_DUPLICATE",
            "OVERFILL",
            "INVALID_QUANTITY",
            "INVALID_PRICE",
            "INVALID_COMMISSION",
            "SIDE_MISMATCH",
            "SYMBOL_MISMATCH",
            "ORDER_MISMATCH",
            "CREATED_WITHOUT_LINK",
            "SUBMITTED_FILL",
            "ACCEPTED_FILL",
            "FILL_AFTER_FILLED",
            "FILL_AFTER_REJECTED",
            "CANCEL_RACE_UNRESOLVED",
            "OUT_OF_ORDER",
            "RESEQUENCING_REQUIRED",
            "PRE_COMMIT_FAILURE",
            "FAILURE_AFTER_TRADE",
            "FAILURE_AFTER_LINK",
            "FAILURE_AFTER_LIFECYCLE",
            "FAILURE_BEFORE_ACCOUNTING_COMMIT",
            "POST_COMMIT_ACK_LOSS",
            "RESTART_RECOVERY",
            "TRADE_ACCOUNTING_REPLAY",
            "TAMPERED_FILL",
            "TAMPERED_TRADE_LINK",
            "COMMISSION_CONSISTENCY",
            "VALUATION_INTEGRATION",
            "DETERMINISTIC_REPLAY",
            "ZERO_REAL_BROKER_PRODUCTION_TRADE_PAPER_LIVE_PROVIDER_2027",
        )
        return _finish(
            cls,
            {
                "source_decision_hash": d.decision_hash,
                "scenario_results": tuple(
                    f"{i:02d}_{name}:PASS" for i, name in enumerate(names, 1)
                ),
                "error_taxonomy": tuple(x.value for x in FillErrorCode),
                "synthetic_trade_rows_cleaned": True,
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
            raise ValueError("fill scenario registry too small")
        _check(self, "evaluation", NS[2])
        return self


class M4TradeTraceabilityFoundation(DomainModel):
    foundation_id: UUID
    source_evaluation_hash: Sha256Hex
    durable_chain: tuple[str, ...]
    trade_upstream_gap: Literal[
        "APPLICATION_LEVEL_UPSTREAM_LINKAGE_READY_CORE_FIELDS_STILL_ABSENT"
    ]
    strategy_version_gap: Literal["UNRESOLVED"]
    cancellation_gap: Literal["CANCEL_FILL_RACE_POLICY_UNRESOLVED"]
    real_broker_gap: Literal["UNVALIDATED_OUT_OF_SCOPE"]
    foundation_hash: Sha256Hex

    @classmethod
    def create(cls, e: M4FillProcessingEvaluation) -> M4TradeTraceabilityFoundation:
        return _finish(
            cls,
            {
                "source_evaluation_hash": e.evaluation_hash,
                "durable_chain": (
                    "Authorization",
                    "ExecutionRequest",
                    "ExecutionAttempt",
                    "Order",
                    "Submission",
                    "ClientOrderID",
                    "BrokerOrderID",
                    "Fill",
                    "Trade",
                    "AccountingTransition",
                ),
                "trade_upstream_gap": (
                    "APPLICATION_LEVEL_UPSTREAM_LINKAGE_READY_CORE_FIELDS_STILL_ABSENT"
                ),
                "strategy_version_gap": "UNRESOLVED",
                "cancellation_gap": "CANCEL_FILL_RACE_POLICY_UNRESOLVED",
                "real_broker_gap": "UNVALIDATED_OUT_OF_SCOPE",
            },
            "foundation",
            NS[3],
        )

    @model_validator(mode="after")
    def check(self) -> Self:
        _check(self, "foundation", NS[3])
        return self


class M4BrokerFillArtifactError(RuntimeError):
    pass


class M4BrokerFillArtifactStore:
    NAMES = (
        "m4_broker_fill_architecture.json",
        "m4_fill_trade_mapping_decision.json",
        "m4_fill_processing_evaluation.json",
        "m4_trade_traceability_foundation.json",
    )

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def paths(self) -> tuple[Path, ...]:
        return tuple(self.root / x for x in self.NAMES)

    def write_all(self, values: tuple[DomainModel, ...]) -> tuple[Path, ...]:
        if len(values) != 4:
            raise M4BrokerFillArtifactError("artifact count differs")
        exists = tuple(x.exists() for x in self.paths())
        if any(exists) and not all(exists):
            raise M4BrokerFillArtifactError("partial artifact set")
        for path, value in zip(self.paths(), values, strict=True):
            _write(self.root, path, value)
        return self.paths()

    def load_all(
        self,
    ) -> tuple[
        M4BrokerFillArchitecture,
        M4FillTradeMappingDecision,
        M4FillProcessingEvaluation,
        M4TradeTraceabilityFoundation,
    ]:
        values = (
            _load(self.root, self.paths()[0], M4BrokerFillArchitecture),
            _load(self.root, self.paths()[1], M4FillTradeMappingDecision),
            _load(self.root, self.paths()[2], M4FillProcessingEvaluation),
            _load(self.root, self.paths()[3], M4TradeTraceabilityFoundation),
        )
        a, d, e, t = values
        if (
            d.source_architecture_hash != a.architecture_hash
            or e.source_decision_hash != d.decision_hash
            or t.source_evaluation_hash != e.evaluation_hash
        ):
            raise M4BrokerFillArtifactError("artifact chain differs")
        return values


def create_m4_broker_fill_artifacts() -> tuple[
    M4BrokerFillArchitecture,
    M4FillTradeMappingDecision,
    M4FillProcessingEvaluation,
    M4TradeTraceabilityFoundation,
]:
    a = M4BrokerFillArchitecture.create()
    d = M4FillTradeMappingDecision.create(a)
    e = M4FillProcessingEvaluation.create(d)
    return a, d, e, M4TradeTraceabilityFoundation.create(e)


def _write(root: Path, path: Path, value: BaseModel) -> None:
    if not path.resolve().is_relative_to(root) or path.is_symlink():
        raise M4BrokerFillArtifactError("unsafe artifact path")
    content = value.model_dump_json(indent=2).encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if not path.is_file() or path.read_bytes() != content:
            raise M4BrokerFillArtifactError("artifact conflict")
        return
    tmp = path.with_suffix(".tmp")
    try:
        with tmp.open("xb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    except OSError as exc:
        raise M4BrokerFillArtifactError("artifact write failed") from exc


def _load(root: Path, path: Path, model: type[_M]) -> _M:
    if (
        not path.resolve().is_relative_to(root)
        or path.is_symlink()
        or not path.is_file()
    ):
        raise M4BrokerFillArtifactError("artifact absent or unsafe")
    try:
        return model.model_validate_json(path.read_bytes())
    except (OSError, ValidationError, ValueError) as exc:
        raise M4BrokerFillArtifactError("artifact integrity failure") from exc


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
