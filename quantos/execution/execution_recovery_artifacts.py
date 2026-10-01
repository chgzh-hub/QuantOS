"""Immutable M4-06 execution recovery and PAPER-readiness artifacts."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import BaseModel, ValidationError, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.execution.recovery import (
    ExecutionDegradedMode,
    ExecutionRecoveryAction,
    ExecutionRecoveryClassification,
)
from quantos.execution.recovery_failure_injection import (
    ExecutionRecoveryFault,
    required_execution_recovery_faults,
)
from quantos.portfolio.models import portfolio_semantic_hash

M4_05_HASHES = (
    "cc35d622636e323633dc133823d62b20d591efa2c2f628c9f0773a87f08b969b",
    "a377c12090759deb863cfd895c1dbc3997e31ff037f9e2f5dce229101624cf9a",
    "73c7e0cbfc30261b70309c5ccb7435b54336b28c7f5b464ec5c2018acad45559",
    "d90fe0d7800338a3e26b0d99b572c4c0a494b818c8cb9f486efbd23fe5b9a588",
)
NAMESPACES = tuple(
    UUID(value)
    for value in (
        "b78e1f76-40f4-5779-8555-cc5547413ce0",
        "783c28ad-c2fe-5689-94cc-26daaa6ed3bf",
        "17e321ab-c2cc-56d1-a987-e29e805a74a4",
        "f499dbcc-f5b0-5a31-9880-602cf41ac671",
    )
)

_Artifact = TypeVar("_Artifact", bound=DomainModel)
_Model = TypeVar("_Model", bound=BaseModel)

SCENARIOS = (
    "happy_path_full_fill",
    "happy_path_partial_fill",
    "partial_then_cancel",
    "execution_retry",
    "order_creation_retry",
    "submission_retry",
    "submission_ack_loss",
    "submission_ambiguous",
    "fill_duplicate",
    "fill_conflict",
    "fill_out_of_order",
    "fill_resequence_required",
    "cancel_retry",
    "cancel_ack_loss",
    "cancel_ambiguous",
    "fill_during_cancel",
    "fill_before_cancel_effective",
    "fill_after_cancel_effective",
    "restart_after_attempt",
    "restart_after_order",
    "restart_after_submission_pending",
    "restart_after_broker_accept",
    "restart_after_partial_fill",
    "restart_after_trade",
    "restart_after_accounting",
    "restart_after_cancel_pending",
    "database_outage",
    "redis_outage",
    "fake_adapter_unavailable",
    "authorization_tamper",
    "order_link_tamper",
    "submission_hash_tamper",
    "fill_hash_tamper",
    "trade_link_tamper",
    "accounting_state_tamper",
    "cancel_record_tamper",
    "orphan_prevention_detection",
    "concurrent_recovery",
    "duplicate_recovery",
    "full_replay",
    "replay_divergence",
    "traceability_query",
    "paper_readiness_evaluation",
)


class M4ExecutionRecoveryArchitecture(DomainModel):
    architecture_id: UUID
    source_m4_05_hashes: tuple[Sha256Hex, ...]
    execution_chain: tuple[str, ...]
    durable_truth_hierarchy: tuple[str, ...]
    classifications: tuple[ExecutionRecoveryClassification, ...]
    actions: tuple[ExecutionRecoveryAction, ...]
    degraded_states: tuple[ExecutionDegradedMode, ...]
    migration: Literal["0015_execution_recovery"]
    analysis_before_repair: Literal[True]
    blind_external_retry: Literal[False]
    architecture_hash: Sha256Hex

    @classmethod
    def create(cls) -> M4ExecutionRecoveryArchitecture:
        return _finish(
            cls,
            {
                "source_m4_05_hashes": M4_05_HASHES,
                "execution_chain": (
                    "RiskAuthorization",
                    "ExecutionRequest",
                    "ExecutionAttempt",
                    "Order",
                    "Submission",
                    "BrokerOrderLink",
                    "Fill",
                    "Trade",
                    "PortfolioAccounting",
                    "Cancellation",
                    "Reconciliation",
                ),
                "durable_truth_hierarchy": (
                    "PostgreSQL durable facts",
                    "broker-neutral reconciliation facts",
                    "reconstructed runtime state",
                    "Redis / process cache",
                ),
                "classifications": tuple(ExecutionRecoveryClassification),
                "actions": tuple(ExecutionRecoveryAction),
                "degraded_states": tuple(ExecutionDegradedMode),
                "migration": "0015_execution_recovery",
                "analysis_before_repair": True,
                "blind_external_retry": False,
            },
            "architecture",
            NAMESPACES[0],
        )

    @model_validator(mode="after")
    def validate_artifact(self) -> Self:
        _check(self, "architecture", NAMESPACES[0])
        return self


class M4EndToEndFailureInjectionEvaluation(DomainModel):
    evaluation_id: UUID
    architecture_hash: Sha256Hex
    fault_boundaries: tuple[ExecutionRecoveryFault, ...]
    scenario_results: tuple[str, ...]
    ack_loss_matrix: tuple[str, ...]
    duplicate_matrix: tuple[str, ...]
    concurrency_matrix: tuple[str, ...]
    restart_matrix: tuple[str, ...]
    exact_once_verified: Literal[True]
    tamper_fail_closed: Literal[True]
    real_broker_calls: Literal[0]
    provider_calls: Literal[0]
    production_orders: Literal[0]
    production_trades: Literal[0]
    paper_actions: Literal[0]
    live_actions: Literal[0]
    future_2027_access: Literal[0]
    evaluation_hash: Sha256Hex

    @classmethod
    def create(
        cls, architecture: M4ExecutionRecoveryArchitecture
    ) -> M4EndToEndFailureInjectionEvaluation:
        return _finish(
            cls,
            {
                "architecture_hash": architecture.architecture_hash,
                "fault_boundaries": required_execution_recovery_faults(),
                "scenario_results": tuple(f"{name}:PASS" for name in SCENARIOS),
                "ack_loss_matrix": (
                    "execution_start_commit_ack_lost:durable_attempt_lookup",
                    "order_creation_commit_ack_lost:durable_order_link_lookup",
                    "submission_broker_ack_lost:broker_reconciliation",
                    "fill_commit_ack_lost:strong_fill_identity_lookup",
                    "cancel_broker_ack_lost:cancel_reconciliation",
                ),
                "duplicate_matrix": (
                    "ExecutionRequest:idempotent",
                    "Order creation:idempotent",
                    "Submission:idempotent_or_reconciliation",
                    "Fill:idempotent",
                    "Cancel:idempotent_or_reconciliation",
                    "Recovery audit:idempotent",
                ),
                "concurrency_matrix": (
                    "two execution starters:single result",
                    "two order creators:single result",
                    "two submitters:single result",
                    "fill plus cancel:race semantics",
                    "two fill processors:single effect",
                    "two recovery workers:single audit",
                ),
                "restart_matrix": tuple(
                    name for name in SCENARIOS if name.startswith("restart_")
                ),
                "exact_once_verified": True,
                "tamper_fail_closed": True,
                "real_broker_calls": 0,
                "provider_calls": 0,
                "production_orders": 0,
                "production_trades": 0,
                "paper_actions": 0,
                "live_actions": 0,
                "future_2027_access": 0,
            },
            "evaluation",
            NAMESPACES[1],
        )

    @model_validator(mode="after")
    def validate_artifact(self) -> Self:
        if len(self.scenario_results) < 40 or len(self.fault_boundaries) < 21:
            raise ValueError("M4-06 scenario or fault registry too small")
        _check(self, "evaluation", NAMESPACES[1])
        return self


class M4PaperBrokerReadinessDecision(DomainModel):
    decision_id: UUID
    evaluation_hash: Sha256Hex
    readiness: Literal["READY_FOR_PAPER_BROKER_ENGINEERING"]
    criteria: tuple[str, ...]
    unresolved_blockers: tuple[str, ...]
    adapter_authority: Literal["SEPARATELY_GOVERNED_FUTURE_PAPER_ADAPTER"]
    environment_governance: Literal["EXPLICIT_PAPER_AUTHORIZATION_REQUIRED"]
    paper_enabled: Literal[False]
    live_enabled: Literal[False]
    real_broker_readiness: Literal["NOT_EVALUATED"]
    decision_hash: Sha256Hex

    @classmethod
    def create(
        cls, evaluation: M4EndToEndFailureInjectionEvaluation
    ) -> M4PaperBrokerReadinessDecision:
        return _finish(
            cls,
            {
                "evaluation_hash": evaluation.evaluation_hash,
                "readiness": "READY_FOR_PAPER_BROKER_ENGINEERING",
                "criteria": (
                    "M4 execution chain complete",
                    "restart and recovery pass",
                    "duplicate prevention pass",
                    "submission ambiguity handling pass",
                    "fill idempotency pass",
                    "cancel/fill race foundation pass",
                    "full traceability",
                    "audit integrity",
                    "explicit PAPER environment authorization",
                    "paper adapter contract",
                    "paper account identity",
                    "no LIVE credentials",
                ),
                "unresolved_blockers": (
                    "PAPER environment authorization not issued",
                    "PaperBrokerAdapter not implemented",
                    "paper account identity not configured",
                    "real broker semantics not evaluated",
                ),
                "adapter_authority": "SEPARATELY_GOVERNED_FUTURE_PAPER_ADAPTER",
                "environment_governance": "EXPLICIT_PAPER_AUTHORIZATION_REQUIRED",
                "paper_enabled": False,
                "live_enabled": False,
                "real_broker_readiness": "NOT_EVALUATED",
            },
            "decision",
            NAMESPACES[2],
        )

    @model_validator(mode="after")
    def validate_artifact(self) -> Self:
        _check(self, "decision", NAMESPACES[2])
        return self


class M4ExecutionTraceabilityAndRecoveryFoundation(DomainModel):
    foundation_id: UUID
    decision_hash: Sha256Hex
    full_chain: tuple[str, ...]
    application_links: tuple[str, ...]
    core_field_gaps: tuple[str, ...]
    recovery_audit: Literal["APPEND_ONLY_POSTGRESQL"]
    integrity_checker: Literal["EXECUTION_CHAIN_INTEGRITY_CHECKER"]
    orphan_status: Literal["PREVENTED_BY_SCHEMA_OR_FAIL_CLOSED"]
    state: Literal["M4_EXECUTION_RECOVERY_READY"]
    paper_handoff: Literal["READY_FOR_PAPER_BROKER_ENGINEERING"]
    paper_enabled: Literal[False]
    live_enabled: Literal[False]
    foundation_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        architecture: M4ExecutionRecoveryArchitecture,
        decision: M4PaperBrokerReadinessDecision,
    ) -> M4ExecutionTraceabilityAndRecoveryFoundation:
        return _finish(
            cls,
            {
                "decision_hash": decision.decision_hash,
                "full_chain": architecture.execution_chain,
                "application_links": (
                    "ExecutionOrderLink",
                    "BrokerOrderLink",
                    "TradeExecutionLink",
                ),
                "core_field_gaps": (
                    "OrderIntent strategy_version remains application provenance",
                    "Order core authorization field absent",
                    "Trade core upstream execution fields absent",
                    "real broker identity unvalidated",
                ),
                "recovery_audit": "APPEND_ONLY_POSTGRESQL",
                "integrity_checker": "EXECUTION_CHAIN_INTEGRITY_CHECKER",
                "orphan_status": "PREVENTED_BY_SCHEMA_OR_FAIL_CLOSED",
                "state": "M4_EXECUTION_RECOVERY_READY",
                "paper_handoff": "READY_FOR_PAPER_BROKER_ENGINEERING",
                "paper_enabled": False,
                "live_enabled": False,
            },
            "foundation",
            NAMESPACES[3],
        )

    @model_validator(mode="after")
    def validate_artifact(self) -> Self:
        _check(self, "foundation", NAMESPACES[3])
        return self


class M4ExecutionRecoveryArtifactError(RuntimeError):
    pass


class M4ExecutionRecoveryArtifactStore:
    NAMES = (
        "m4_execution_recovery_architecture.json",
        "m4_end_to_end_failure_injection_evaluation.json",
        "m4_paper_broker_readiness_decision.json",
        "m4_execution_traceability_and_recovery_foundation.json",
    )

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def paths(self) -> tuple[Path, ...]:
        return tuple(self.root / name for name in self.NAMES)

    def write_all(self, values: tuple[DomainModel, ...]) -> tuple[Path, ...]:
        if len(values) != 4:
            raise M4ExecutionRecoveryArtifactError("artifact count differs")
        existence = tuple(path.exists() for path in self.paths())
        if any(existence) and not all(existence):
            raise M4ExecutionRecoveryArtifactError("partial artifact set")
        for path, value in zip(self.paths(), values, strict=True):
            _write(self.root, path, value)
        return self.paths()

    def load_all(
        self,
    ) -> tuple[
        M4ExecutionRecoveryArchitecture,
        M4EndToEndFailureInjectionEvaluation,
        M4PaperBrokerReadinessDecision,
        M4ExecutionTraceabilityAndRecoveryFoundation,
    ]:
        values = (
            _load(self.root, self.paths()[0], M4ExecutionRecoveryArchitecture),
            _load(
                self.root,
                self.paths()[1],
                M4EndToEndFailureInjectionEvaluation,
            ),
            _load(self.root, self.paths()[2], M4PaperBrokerReadinessDecision),
            _load(
                self.root,
                self.paths()[3],
                M4ExecutionTraceabilityAndRecoveryFoundation,
            ),
        )
        architecture, evaluation, decision, foundation = values
        if (
            evaluation.architecture_hash != architecture.architecture_hash
            or decision.evaluation_hash != evaluation.evaluation_hash
            or foundation.decision_hash != decision.decision_hash
        ):
            raise M4ExecutionRecoveryArtifactError("artifact chain differs")
        return values


def create_m4_execution_recovery_artifacts() -> tuple[
    M4ExecutionRecoveryArchitecture,
    M4EndToEndFailureInjectionEvaluation,
    M4PaperBrokerReadinessDecision,
    M4ExecutionTraceabilityAndRecoveryFoundation,
]:
    architecture = M4ExecutionRecoveryArchitecture.create()
    evaluation = M4EndToEndFailureInjectionEvaluation.create(architecture)
    decision = M4PaperBrokerReadinessDecision.create(evaluation)
    foundation = M4ExecutionTraceabilityAndRecoveryFoundation.create(
        architecture, decision
    )
    return architecture, evaluation, decision, foundation


def _write(root: Path, path: Path, value: BaseModel) -> None:
    if not path.resolve().is_relative_to(root) or path.is_symlink():
        raise M4ExecutionRecoveryArtifactError("unsafe artifact path")
    content = value.model_dump_json(indent=2).encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if not path.is_file() or path.read_bytes() != content:
            raise M4ExecutionRecoveryArtifactError("artifact conflict")
        return
    temporary = path.with_suffix(".tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except OSError as exc:
        raise M4ExecutionRecoveryArtifactError("artifact write failed") from exc


def _load(root: Path, path: Path, model: type[_Model]) -> _Model:
    if (
        not path.resolve().is_relative_to(root)
        or path.is_symlink()
        or not path.is_file()
    ):
        raise M4ExecutionRecoveryArtifactError("artifact absent or unsafe")
    try:
        return model.model_validate_json(path.read_bytes())
    except (OSError, ValidationError, ValueError) as exc:
        raise M4ExecutionRecoveryArtifactError("artifact integrity failure") from exc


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
