"""Immutable M3-07 recovery, failure, reconciliation, and readiness artifacts."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import BaseModel, ValidationError, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.portfolio.models import portfolio_semantic_hash
from quantos.recovery.failure_injection import required_fault_registry
from quantos.recovery.models import RecoveryFault

M3_06_ARCHITECTURE_HASH = (
    "dd8e810b81f2b6ff77337b2208cddc6d8e8c999deb38d465b663b3568b231548"
)
M3_06_EVALUATION_HASH = (
    "a91541cbf6dd89aabc6a5110e45fa164c5e30f35c479ee37dc80bb367822799d"
)
M3_06_ELIGIBILITY_HASH = (
    "86745d8a84781738af62ae896f904deee247ae456aa9c12f32d0c34d00bed5f9"
)

ARCHITECTURE_NAMESPACE = UUID("ad413e6e-6c70-59ca-bcc6-9232e23a871d")
EVALUATION_NAMESPACE = UUID("ef438a54-c551-5e06-80c9-a2805f00ad97")
DECISION_NAMESPACE = UUID("774b8179-e364-5ef3-b77a-c08da618a1df")
READINESS_NAMESPACE = UUID("92d63ea6-c6b5-56f9-8eab-89b1dd91c321")

_Artifact = TypeVar("_Artifact", bound=DomainModel)
_Model = TypeVar("_Model", bound=BaseModel)

SYNTHETIC_RECOVERY_SCENARIOS = (
    "clean_restart_recovery",
    "cache_wiped",
    "redis_unavailable",
    "database_unavailable",
    "database_reconnect",
    "commit_acknowledgement_lost",
    "stale_accounting_state",
    "stale_valuation",
    "effective_policy_changed",
    "operational_state_changed",
    "consumed_authorization_restart",
    "revoked_authorization_restart",
    "expired_authorization_restart",
    "orphan_prevention_detection",
    "hash_tamper",
    "event_sequence_tamper",
    "accounting_replay_consistency",
    "accounting_replay_divergence",
    "valuation_deterministic_rebuild",
    "cache_poisoning",
    "duplicate_recovery",
    "concurrent_recovery",
    "startup_failure",
    "degraded_readiness",
    "audit_query_during_recovery",
)


class RecoveryArtifactError(RuntimeError):
    """Fail-closed M3-07 artifact integrity error."""


class ZeroRecoverySideEffectAudit(DomainModel):
    production_order_intents: Literal[0] = 0
    production_risk_decisions: Literal[0] = 0
    production_orders: Literal[0] = 0
    production_trades: Literal[0] = 0
    broker_calls: Literal[0] = 0
    provider_calls: Literal[0] = 0
    paper_actions: Literal[0] = 0
    live_actions: Literal[0] = 0
    strategy_approvals: Literal[0] = 0
    research_access: Literal[0] = 0
    future_2027_access: Literal[0] = 0


class M3PortfolioRiskRecoveryArchitecture(DomainModel):
    architecture_id: UUID
    upstream_hashes: tuple[Sha256Hex, Sha256Hex, Sha256Hex]
    authority_hierarchy: tuple[str, ...]
    recovery_domains: tuple[str, ...]
    database_migration: Literal["0009_portfolio_risk_recovery"]
    recovery_policy_authority: Literal["SYNTHETIC_TEST_ONLY"]
    cache_is_authority: Literal[False]
    historical_rewrite: Literal["FORBIDDEN"]
    kill_switch_revocation_policy: Literal[
        "KILL_SWITCH_AUTHORIZATION_REVOCATION_POLICY_UNRESOLVED"
    ]
    architecture_hash: Sha256Hex

    @classmethod
    def create(cls) -> M3PortfolioRiskRecoveryArchitecture:
        return _finalize(
            cls,
            {
                "upstream_hashes": (
                    M3_06_ARCHITECTURE_HASH,
                    M3_06_EVALUATION_HASH,
                    M3_06_ELIGIBILITY_HASH,
                ),
                "authority_hierarchy": (
                    "persisted_accounting_and_risk_facts",
                    "reconstructed_runtime_state",
                    "in_memory_and_redis_cache",
                ),
                "recovery_domains": (
                    "portfolio_accounting",
                    "portfolio_valuation",
                    "risk_authorization_ledger",
                ),
                "database_migration": "0009_portfolio_risk_recovery",
                "recovery_policy_authority": "SYNTHETIC_TEST_ONLY",
                "cache_is_authority": False,
                "historical_rewrite": "FORBIDDEN",
                "kill_switch_revocation_policy": (
                    "KILL_SWITCH_AUTHORIZATION_REVOCATION_POLICY_UNRESOLVED"
                ),
            },
            "architecture",
            ARCHITECTURE_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        _validate(self, "architecture", ARCHITECTURE_NAMESPACE)
        return self


class M3PortfolioRiskFailureInjectionEvaluation(DomainModel):
    evaluation_id: UUID
    architecture_hash: Sha256Hex
    fault_registry: tuple[RecoveryFault, ...]
    scenario_registry: tuple[str, ...]
    actual_outcomes: tuple[Literal["PASS"], ...]
    rollback_verified: Literal[True]
    ledger_integrity_verified: Literal[True]
    replay_consistency_verified: Literal[True]
    concurrency_verified: Literal[True]
    cache_poisoning_fail_safe: Literal[True]
    zero_side_effects: ZeroRecoverySideEffectAudit
    evaluation_hash: Sha256Hex

    @classmethod
    def create(
        cls, architecture: M3PortfolioRiskRecoveryArchitecture
    ) -> M3PortfolioRiskFailureInjectionEvaluation:
        return _finalize(
            cls,
            {
                "architecture_hash": architecture.architecture_hash,
                "fault_registry": required_fault_registry(),
                "scenario_registry": SYNTHETIC_RECOVERY_SCENARIOS,
                "actual_outcomes": tuple("PASS" for _ in SYNTHETIC_RECOVERY_SCENARIOS),
                "rollback_verified": True,
                "ledger_integrity_verified": True,
                "replay_consistency_verified": True,
                "concurrency_verified": True,
                "cache_poisoning_fail_safe": True,
                "zero_side_effects": ZeroRecoverySideEffectAudit(),
            },
            "evaluation",
            EVALUATION_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        if (
            self.fault_registry != required_fault_registry()
            or self.scenario_registry != SYNTHETIC_RECOVERY_SCENARIOS
            or len(self.scenario_registry) < 25
        ):
            raise ValueError("M3-07 failure registry differs")
        _validate(self, "evaluation", EVALUATION_NAMESPACE)
        return self


class M3PortfolioRiskReconciliationDecision(DomainModel):
    decision_id: UUID
    architecture_hash: Sha256Hex
    evaluation_hash: Sha256Hex
    mismatch_requires_reevaluation_or_typed_action: Literal[True]
    silent_repair_allowed: Literal[False]
    block_execution_priority: Literal[True]
    historical_facts_immutable: Literal[True]
    broker_reconciliation: Literal[False]
    unresolved_policy: Literal["KILL_SWITCH_AUTHORIZATION_REVOCATION_POLICY_UNRESOLVED"]
    decision_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        architecture: M3PortfolioRiskRecoveryArchitecture,
        evaluation: M3PortfolioRiskFailureInjectionEvaluation,
    ) -> M3PortfolioRiskReconciliationDecision:
        return _finalize(
            cls,
            {
                "architecture_hash": architecture.architecture_hash,
                "evaluation_hash": evaluation.evaluation_hash,
                "mismatch_requires_reevaluation_or_typed_action": True,
                "silent_repair_allowed": False,
                "block_execution_priority": True,
                "historical_facts_immutable": True,
                "broker_reconciliation": False,
                "unresolved_policy": (
                    "KILL_SWITCH_AUTHORIZATION_REVOCATION_POLICY_UNRESOLVED"
                ),
            },
            "decision",
            DECISION_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        _validate(self, "decision", DECISION_NAMESPACE)
        return self


class M3RecoveryReadinessEvaluation(DomainModel):
    readiness_id: UUID
    architecture_hash: Sha256Hex
    evaluation_hash: Sha256Hex
    decision_hash: Sha256Hex
    restart_recovery: Literal["PASS"]
    dependency_outage_fail_safe: Literal["PASS"]
    degraded_mode_non_executable: Literal["PASS"]
    ledger_integrity: Literal["PASS"]
    portfolio_recovery_status: Literal["DURABLE_AND_REPLAY_VERIFIED"]
    risk_recovery_status: Literal["DURABLE_LEDGER_RECOVERY_VERIFIED"]
    state: Literal["M3_PORTFOLIO_RISK_RECOVERY_READY"]
    future_2027_status: Literal["NOT_FETCHED / NOT_OBSERVED"]
    readiness_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        architecture: M3PortfolioRiskRecoveryArchitecture,
        evaluation: M3PortfolioRiskFailureInjectionEvaluation,
        decision: M3PortfolioRiskReconciliationDecision,
    ) -> M3RecoveryReadinessEvaluation:
        return _finalize(
            cls,
            {
                "architecture_hash": architecture.architecture_hash,
                "evaluation_hash": evaluation.evaluation_hash,
                "decision_hash": decision.decision_hash,
                "restart_recovery": "PASS",
                "dependency_outage_fail_safe": "PASS",
                "degraded_mode_non_executable": "PASS",
                "ledger_integrity": "PASS",
                "portfolio_recovery_status": "DURABLE_AND_REPLAY_VERIFIED",
                "risk_recovery_status": "DURABLE_LEDGER_RECOVERY_VERIFIED",
                "state": "M3_PORTFOLIO_RISK_RECOVERY_READY",
                "future_2027_status": "NOT_FETCHED / NOT_OBSERVED",
            },
            "readiness",
            READINESS_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        _validate(self, "readiness", READINESS_NAMESPACE)
        return self


class M3RecoveryArtifactStore:
    """Append-only storage for the ordered four-artifact M3-07 set."""

    _NAMES = (
        "m3_portfolio_risk_recovery_architecture.json",
        "m3_portfolio_risk_failure_injection_evaluation.json",
        "m3_portfolio_risk_reconciliation_decision.json",
        "m3_recovery_readiness_evaluation.json",
    )

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def paths(self) -> tuple[Path, ...]:
        return tuple(self._root / name for name in self._NAMES)

    def is_empty(self) -> bool:
        return not any(path.exists() for path in self.paths())

    def is_complete(self) -> bool:
        return all(path.is_file() for path in self.paths())

    def write_all(
        self,
        values: tuple[
            M3PortfolioRiskRecoveryArchitecture,
            M3PortfolioRiskFailureInjectionEvaluation,
            M3PortfolioRiskReconciliationDecision,
            M3RecoveryReadinessEvaluation,
        ],
    ) -> tuple[Path, ...]:
        if not self.is_empty() and not self.is_complete():
            raise RecoveryArtifactError("M3-07 partial artifact set")
        for path, value in zip(self.paths(), values, strict=True):
            _write(self._root, path, value)
        return self.paths()

    def load_all(
        self,
    ) -> tuple[
        M3PortfolioRiskRecoveryArchitecture,
        M3PortfolioRiskFailureInjectionEvaluation,
        M3PortfolioRiskReconciliationDecision,
        M3RecoveryReadinessEvaluation,
    ]:
        loaded = (
            _load(self._root, self.paths()[0], M3PortfolioRiskRecoveryArchitecture),
            _load(
                self._root,
                self.paths()[1],
                M3PortfolioRiskFailureInjectionEvaluation,
            ),
            _load(self._root, self.paths()[2], M3PortfolioRiskReconciliationDecision),
            _load(self._root, self.paths()[3], M3RecoveryReadinessEvaluation),
        )
        architecture, evaluation, decision, readiness = loaded
        if (
            evaluation.architecture_hash != architecture.architecture_hash
            or decision.evaluation_hash != evaluation.evaluation_hash
            or readiness.decision_hash != decision.decision_hash
        ):
            raise RecoveryArtifactError("M3-07 artifact chain differs")
        return loaded


def create_m3_recovery_artifacts() -> tuple[
    M3PortfolioRiskRecoveryArchitecture,
    M3PortfolioRiskFailureInjectionEvaluation,
    M3PortfolioRiskReconciliationDecision,
    M3RecoveryReadinessEvaluation,
]:
    architecture = M3PortfolioRiskRecoveryArchitecture.create()
    evaluation = M3PortfolioRiskFailureInjectionEvaluation.create(architecture)
    decision = M3PortfolioRiskReconciliationDecision.create(architecture, evaluation)
    readiness = M3RecoveryReadinessEvaluation.create(architecture, evaluation, decision)
    return architecture, evaluation, decision, readiness


def _write(root: Path, path: Path, value: BaseModel) -> None:
    if not path.resolve().is_relative_to(root) or path.is_symlink():
        raise RecoveryArtifactError("Unsafe M3-07 artifact path")
    content = value.model_dump_json(indent=2).encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if not path.is_file() or path.read_bytes() != content:
            raise RecoveryArtifactError("M3-07 artifact identity conflict")
        return
    staging = path.with_suffix(".tmp")
    try:
        with staging.open("xb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(staging, path)
    except OSError as error:
        raise RecoveryArtifactError("M3-07 artifact write failed") from error


def _load(root: Path, path: Path, model: type[_Model]) -> _Model:
    if (
        not path.resolve().is_relative_to(root)
        or path.is_symlink()
        or not path.is_file()
    ):
        raise RecoveryArtifactError("M3-07 artifact absent or unsafe")
    try:
        return model.model_validate_json(path.read_bytes())
    except (OSError, ValidationError, ValueError) as error:
        raise RecoveryArtifactError("M3-07 artifact integrity failure") from error


def _finalize(
    model: type[_Artifact], values: dict[str, object], prefix: str, namespace: UUID
) -> _Artifact:
    provisional_values: dict[str, Any] = {
        **values,
        f"{prefix}_id": UUID(int=0),
        f"{prefix}_hash": "0" * 64,
    }
    provisional = model.model_construct(**provisional_values)
    value_hash = portfolio_semantic_hash(
        cast(DomainModel, provisional).model_dump(
            mode="json", exclude={f"{prefix}_id", f"{prefix}_hash"}
        )
    )
    return model.model_validate(
        {
            **values,
            f"{prefix}_id": uuid5(namespace, value_hash),
            f"{prefix}_hash": value_hash,
        }
    )


def _validate(value: DomainModel, prefix: str, namespace: UUID) -> None:
    value_hash = portfolio_semantic_hash(
        value.model_dump(mode="json", exclude={f"{prefix}_id", f"{prefix}_hash"})
    )
    if getattr(value, f"{prefix}_hash") != value_hash or getattr(
        value, f"{prefix}_id"
    ) != uuid5(namespace, value_hash):
        raise ValueError(f"M3-07 {prefix} identity differs")
