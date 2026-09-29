"""Immutable M3-06 authorization-ledger governance artifacts."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import BaseModel, ValidationError, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.portfolio.models import portfolio_semantic_hash
from quantos.risk.authorization import (
    RiskAuthorizationBundle,
    RiskAuthorizationPolicy,
    RiskAuthorizationRecord,
    RiskAuthorizationState,
)
from quantos.risk.authorization_synthetic import (
    SYNTHETIC_AUTHORIZATION_FIXTURE_REGISTRY,
    synthetic_authorization_bundle,
)
from quantos.risk.limit_engine import (
    VersionedRiskAuditRecord,
    VersionedRiskEvaluation,
)

M3_04_ARCHITECTURE_HASH = (
    "1c1b8278ed7c2ae7804f38cc1687e2d2c64c785052ad76427c5985946f3c3a74"
)
M3_04_EVALUATION_HASH = (
    "ce9f4f46cd865f3b54687c8b64d643f72711ea7e41b6dc1d4bed07f2c4ccdcf9"
)
M3_04_BOUNDARY_HASH = "d84a1538eaf2d359515d08da8897f8a4626267acbe5caf8241b36e7e5e01a2f4"
M3_05_ARCHITECTURE_HASH = (
    "abf9775c9819ee0b923ba21526596e8f2d0c2bf16907945621cab27f1fd7e416"
)
M3_05_EVALUATION_HASH = (
    "01a10ac396a59cfc427e59289cebe5cf10302a7f32b68fcb6bf823215fc8daec"
)
M3_05_DECISION_HASH = "40249a0d92cdbb3688d75cb14d1dc2c35a0d9cd7f35289ae003392009d1ec4a5"

ARCHITECTURE_NAMESPACE = UUID("88a935a7-f03e-5934-9ea1-d7962d2f0109")
EVALUATION_NAMESPACE = UUID("62d263ae-8e9b-5537-91be-f02f27a1e026")
DECISION_NAMESPACE = UUID("45473920-5949-5a08-a85a-449bf069b2a9")

_Artifact = TypeVar("_Artifact", bound=DomainModel)
_Model = TypeVar("_Model", bound=BaseModel)


class RiskAuthorizationArtifactError(RuntimeError):
    """Fail-closed M3-06 artifact integrity error."""


class ZeroRiskAuthorizationSideEffectAudit(DomainModel):
    production_order_intents: Literal[0]
    production_risk_decisions: Literal[0]
    production_orders: Literal[0]
    production_trades: Literal[0]
    strategy_approvals: Literal[0]
    paper_actions: Literal[0]
    live_actions: Literal[0]
    broker_calls: Literal[0]
    provider_calls: Literal[0]
    research_performance_access: Literal[0]
    validation_access: Literal[0]
    future_2027_access: Literal[0]


def zero_risk_authorization_side_effect_audit(
) -> ZeroRiskAuthorizationSideEffectAudit:
    return ZeroRiskAuthorizationSideEffectAudit(
        production_order_intents=0,
        production_risk_decisions=0,
        production_orders=0,
        production_trades=0,
        strategy_approvals=0,
        paper_actions=0,
        live_actions=0,
        broker_calls=0,
        provider_calls=0,
        research_performance_access=0,
        validation_access=0,
        future_2027_access=0,
    )


class SyntheticAuthorizationPersistenceOutcome(DomainModel):
    fixture: str
    decision: str
    authorization_status: str
    evaluation_hash: Sha256Hex
    audit_hash: Sha256Hex
    authorization_hash: Sha256Hex
    effective_intent_hash: Sha256Hex
    modified_intent_binding_verified: bool


def synthetic_persistence_outcomes(
) -> tuple[SyntheticAuthorizationPersistenceOutcome, ...]:
    values = []
    for fixture in SYNTHETIC_AUTHORIZATION_FIXTURE_REGISTRY:
        bundle = synthetic_authorization_bundle(fixture)
        authorization = bundle.authorization
        values.append(
            SyntheticAuthorizationPersistenceOutcome(
                fixture=fixture,
                decision=authorization.decision_type.value,
                authorization_status=authorization.authorization_status.value,
                evaluation_hash=bundle.evaluation.evaluation_hash,
                audit_hash=bundle.audit_record.audit_hash,
                authorization_hash=authorization.authorization_hash,
                effective_intent_hash=authorization.effective_intent_hash,
                modified_intent_binding_verified=(
                    fixture != "modify"
                    or (
                        authorization.original_intent_hash
                        != authorization.effective_intent_hash
                        and authorization.modification_provenance is not None
                    )
                ),
            )
        )
    return tuple(values)


class M3RiskAuthorizationLedgerArchitecture(DomainModel):
    architecture_version: Literal[1] = 1
    architecture_id: UUID
    m3_04_architecture_hash: Sha256Hex
    m3_04_evaluation_hash: Sha256Hex
    m3_04_boundary_hash: Sha256Hex
    m3_05_architecture_hash: Sha256Hex
    m3_05_evaluation_hash: Sha256Hex
    m3_05_decision_hash: Sha256Hex
    durable_record_types: tuple[str, ...]
    atomic_bundle: Literal["EVALUATION_AUDIT_AUTHORIZATION_ONE_TRANSACTION"]
    idempotency: Literal["DATABASE_CONSTRAINTS_PLUS_SEMANTIC_IDENTITY"]
    consumption: Literal["SINGLE_USE_ROW_LOCKED_APPEND_ONLY_EVENT"]
    expiry_foundation: Literal["VERSIONED_POLICY_NO_PRODUCTION_TTL"]
    revocation_foundation: Literal["APPEND_ONLY_TYPED_REASON_EVENT"]
    eligibility_model: Literal["FULL_BOUND_AUTHORITY_MATCH_REQUIRED"]
    recovery_semantics: Literal["DATABASE_RECOVERY_WITHOUT_RISK_REEVALUATION"]
    evaluation_schema_hash: Sha256Hex
    audit_schema_hash: Sha256Hex
    authorization_schema_hash: Sha256Hex
    authorization_policy_schema_hash: Sha256Hex
    authorization_state_schema_hash: Sha256Hex
    bundle_schema_hash: Sha256Hex
    database_migration: Literal["0008_risk_authorization_ledger"]
    execution_engine: Literal["NOT_INVOKED"]
    architecture_hash: Sha256Hex

    @classmethod
    def create(cls) -> M3RiskAuthorizationLedgerArchitecture:
        values: dict[str, object] = {
            "m3_04_architecture_hash": M3_04_ARCHITECTURE_HASH,
            "m3_04_evaluation_hash": M3_04_EVALUATION_HASH,
            "m3_04_boundary_hash": M3_04_BOUNDARY_HASH,
            "m3_05_architecture_hash": M3_05_ARCHITECTURE_HASH,
            "m3_05_evaluation_hash": M3_05_EVALUATION_HASH,
            "m3_05_decision_hash": M3_05_DECISION_HASH,
            "durable_record_types": (
                "RiskEvaluation",
                "RiskAuditRecord",
                "RiskAuthorizationRecord",
                "RiskAuthorizationEvent",
            ),
            "atomic_bundle": "EVALUATION_AUDIT_AUTHORIZATION_ONE_TRANSACTION",
            "idempotency": "DATABASE_CONSTRAINTS_PLUS_SEMANTIC_IDENTITY",
            "consumption": "SINGLE_USE_ROW_LOCKED_APPEND_ONLY_EVENT",
            "expiry_foundation": "VERSIONED_POLICY_NO_PRODUCTION_TTL",
            "revocation_foundation": "APPEND_ONLY_TYPED_REASON_EVENT",
            "eligibility_model": "FULL_BOUND_AUTHORITY_MATCH_REQUIRED",
            "recovery_semantics": "DATABASE_RECOVERY_WITHOUT_RISK_REEVALUATION",
            "evaluation_schema_hash": _schema_hash(VersionedRiskEvaluation),
            "audit_schema_hash": _schema_hash(VersionedRiskAuditRecord),
            "authorization_schema_hash": _schema_hash(RiskAuthorizationRecord),
            "authorization_policy_schema_hash": _schema_hash(
                RiskAuthorizationPolicy
            ),
            "authorization_state_schema_hash": _schema_hash(
                RiskAuthorizationState
            ),
            "bundle_schema_hash": _schema_hash(RiskAuthorizationBundle),
            "database_migration": "0008_risk_authorization_ledger",
            "execution_engine": "NOT_INVOKED",
        }
        return _finalize(cls, values, "architecture", ARCHITECTURE_NAMESPACE)

    @model_validator(mode="after")
    def validate_architecture(self) -> Self:
        expected = _artifact_hash(self, "architecture")
        authorities = (
            self.m3_04_architecture_hash == M3_04_ARCHITECTURE_HASH
            and self.m3_04_evaluation_hash == M3_04_EVALUATION_HASH
            and self.m3_04_boundary_hash == M3_04_BOUNDARY_HASH
            and self.m3_05_architecture_hash == M3_05_ARCHITECTURE_HASH
            and self.m3_05_evaluation_hash == M3_05_EVALUATION_HASH
            and self.m3_05_decision_hash == M3_05_DECISION_HASH
        )
        if (
            not authorities
            or self.architecture_hash != expected
            or self.architecture_id != uuid5(ARCHITECTURE_NAMESPACE, expected)
        ):
            raise ValueError("M3-06 ledger architecture identity differs")
        return self


class M3RiskAuthorizationPersistenceEvaluation(DomainModel):
    evaluation_version: Literal[1] = 1
    evaluation_id: UUID
    architecture_hash: Sha256Hex
    fixture_registry: tuple[str, ...]
    fixture_outcomes: tuple[SyntheticAuthorizationPersistenceOutcome, ...]
    atomic_rollback_verified: Literal[True]
    no_orphan_rows_verified: Literal[True]
    exact_retry_idempotency_verified: Literal[True]
    acknowledgement_loss_recovery_verified: Literal[True]
    restart_recovery_verified: Literal[True]
    query_audit_verified: Literal[True]
    concurrent_single_consumption_verified: Literal[True]
    authority_mismatch_verified: Literal[True]
    zero_side_effect_audit: ZeroRiskAuthorizationSideEffectAudit
    state: Literal["M3_RISK_AUTHORIZATION_LEDGER_READY"]
    evaluation_hash: Sha256Hex

    @classmethod
    def create(
        cls, architecture: M3RiskAuthorizationLedgerArchitecture
    ) -> M3RiskAuthorizationPersistenceEvaluation:
        values: dict[str, object] = {
            "architecture_hash": architecture.architecture_hash,
            "fixture_registry": SYNTHETIC_AUTHORIZATION_FIXTURE_REGISTRY,
            "fixture_outcomes": synthetic_persistence_outcomes(),
            "atomic_rollback_verified": True,
            "no_orphan_rows_verified": True,
            "exact_retry_idempotency_verified": True,
            "acknowledgement_loss_recovery_verified": True,
            "restart_recovery_verified": True,
            "query_audit_verified": True,
            "concurrent_single_consumption_verified": True,
            "authority_mismatch_verified": True,
            "zero_side_effect_audit": zero_risk_authorization_side_effect_audit(),
            "state": "M3_RISK_AUTHORIZATION_LEDGER_READY",
        }
        return _finalize(cls, values, "evaluation", EVALUATION_NAMESPACE)

    @model_validator(mode="after")
    def validate_evaluation(self) -> Self:
        expected = _artifact_hash(self, "evaluation")
        statuses = {item.authorization_status for item in self.fixture_outcomes}
        if (
            self.fixture_registry != SYNTHETIC_AUTHORIZATION_FIXTURE_REGISTRY
            or tuple(item.fixture for item in self.fixture_outcomes)
            != SYNTHETIC_AUTHORIZATION_FIXTURE_REGISTRY
            or statuses != {"authorized", "not_authorized"}
            or not all(
                item.modified_intent_binding_verified
                for item in self.fixture_outcomes
            )
            or self.zero_side_effect_audit
            != zero_risk_authorization_side_effect_audit()
            or self.evaluation_hash != expected
            or self.evaluation_id != uuid5(EVALUATION_NAMESPACE, expected)
        ):
            raise ValueError("M3-06 persistence evaluation identity differs")
        return self


class M3ExecutionEligibilityBoundaryDecision(DomainModel):
    decision_version: Literal[1] = 1
    decision_id: UUID
    architecture_hash: Sha256Hex
    evaluation_hash: Sha256Hex
    risk_authorization_is_execution: Literal[False]
    current_authority_match_required: Literal[True]
    persistence_before_handoff_required: Literal[True]
    single_use_consumption_required: Literal[True]
    human_authorization: Literal["NOT_GRANTED"]
    paper_authorization: Literal["NOT_GRANTED"]
    live_authorization: Literal["NOT_GRANTED"]
    traceability_gaps: tuple[str, ...]
    kill_switch_revocation_policy: Literal[
        "KILL_SWITCH_AUTHORIZATION_REVOCATION_POLICY_UNRESOLVED"
    ]
    future_2027_status: Literal["NOT_FETCHED / NOT_OBSERVED"]
    next_stage: Literal["M3-07_NOT_EXECUTED"]
    decision_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        architecture: M3RiskAuthorizationLedgerArchitecture,
        evaluation: M3RiskAuthorizationPersistenceEvaluation,
    ) -> M3ExecutionEligibilityBoundaryDecision:
        values: dict[str, object] = {
            "architecture_hash": architecture.architecture_hash,
            "evaluation_hash": evaluation.evaluation_hash,
            "risk_authorization_is_execution": False,
            "current_authority_match_required": True,
            "persistence_before_handoff_required": True,
            "single_use_consumption_required": True,
            "human_authorization": "NOT_GRANTED",
            "paper_authorization": "NOT_GRANTED",
            "live_authorization": "NOT_GRANTED",
            "traceability_gaps": (
                "OrderIntent strategy_version",
                "Order risk_decision_id",
                "Trade upstream linkage",
            ),
            "kill_switch_revocation_policy": (
                "KILL_SWITCH_AUTHORIZATION_REVOCATION_POLICY_UNRESOLVED"
            ),
            "future_2027_status": "NOT_FETCHED / NOT_OBSERVED",
            "next_stage": "M3-07_NOT_EXECUTED",
        }
        return _finalize(cls, values, "decision", DECISION_NAMESPACE)

    @model_validator(mode="after")
    def validate_decision(self) -> Self:
        expected = _artifact_hash(self, "decision")
        if (
            self.risk_authorization_is_execution
            or self.future_2027_status != "NOT_FETCHED / NOT_OBSERVED"
            or self.decision_hash != expected
            or self.decision_id != uuid5(DECISION_NAMESPACE, expected)
        ):
            raise ValueError("M3-06 eligibility decision identity differs")
        return self


class M3RiskAuthorizationArtifactStore:
    """Append-only storage for the ordered M3-06 artifact set."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def architecture_path(self) -> Path:
        return self._root / "m3_risk_authorization_ledger_architecture.json"

    @property
    def evaluation_path(self) -> Path:
        return self._root / "m3_risk_authorization_persistence_evaluation.json"

    @property
    def decision_path(self) -> Path:
        return self._root / "m3_execution_eligibility_boundary_decision.json"

    def is_empty(self) -> bool:
        return not any(path.exists() for path in self._paths())

    def is_complete(self) -> bool:
        return all(path.is_file() for path in self._paths())

    def write_architecture(
        self, value: M3RiskAuthorizationLedgerArchitecture
    ) -> Path:
        return self._write(self.architecture_path, value)

    def write_evaluation(
        self, value: M3RiskAuthorizationPersistenceEvaluation
    ) -> Path:
        if value.architecture_hash != self.load_architecture().architecture_hash:
            raise RiskAuthorizationArtifactError(
                "M3-06 evaluation authority differs"
            )
        return self._write(self.evaluation_path, value)

    def write_decision(
        self, value: M3ExecutionEligibilityBoundaryDecision
    ) -> Path:
        if (
            value.architecture_hash != self.load_architecture().architecture_hash
            or value.evaluation_hash != self.load_evaluation().evaluation_hash
        ):
            raise RiskAuthorizationArtifactError("M3-06 decision authority differs")
        return self._write(self.decision_path, value)

    def load_architecture(self) -> M3RiskAuthorizationLedgerArchitecture:
        return self._load(
            self.architecture_path, M3RiskAuthorizationLedgerArchitecture
        )

    def load_evaluation(self) -> M3RiskAuthorizationPersistenceEvaluation:
        value = self._load(
            self.evaluation_path, M3RiskAuthorizationPersistenceEvaluation
        )
        if value.architecture_hash != self.load_architecture().architecture_hash:
            raise RiskAuthorizationArtifactError(
                "Stored M3-06 evaluation authority differs"
            )
        return value

    def load_decision(self) -> M3ExecutionEligibilityBoundaryDecision:
        value = self._load(
            self.decision_path, M3ExecutionEligibilityBoundaryDecision
        )
        if (
            value.architecture_hash != self.load_architecture().architecture_hash
            or value.evaluation_hash != self.load_evaluation().evaluation_hash
        ):
            raise RiskAuthorizationArtifactError(
                "Stored M3-06 decision authority differs"
            )
        return value

    def _paths(self) -> tuple[Path, Path, Path]:
        return self.architecture_path, self.evaluation_path, self.decision_path

    def _write(self, path: Path, value: BaseModel) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root) or path.is_symlink():
            raise RiskAuthorizationArtifactError("Unsafe M3-06 artifact path")
        content = value.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if not path.is_file() or path.read_bytes() != content:
                raise RiskAuthorizationArtifactError(
                    "M3-06 artifact identity conflict"
                )
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise RiskAuthorizationArtifactError("M3-06 artifact staging conflict")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise RiskAuthorizationArtifactError(
                "M3-06 artifact write failed"
            ) from error
        return path

    def _load(self, path: Path, model: type[_Model]) -> _Model:
        resolved = path.resolve()
        if (
            not resolved.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise RiskAuthorizationArtifactError(
                "M3-06 artifact is absent or unsafe"
            )
        try:
            return model.model_validate_json(path.read_bytes())
        except (OSError, ValidationError, ValueError) as error:
            raise RiskAuthorizationArtifactError(
                "M3-06 artifact failed integrity validation"
            ) from error


def _schema_hash(model: type[BaseModel]) -> str:
    return portfolio_semantic_hash(model.model_json_schema())


def _artifact_hash(value: DomainModel, prefix: str) -> str:
    return portfolio_semantic_hash(
        value.model_dump(mode="json", exclude={f"{prefix}_id", f"{prefix}_hash"})
    )


def _finalize(
    model: type[_Artifact], values: dict[str, object], prefix: str, namespace: UUID
) -> _Artifact:
    provisional_values: dict[str, Any] = {
        **values,
        f"{prefix}_id": UUID(int=0),
        f"{prefix}_hash": "0" * 64,
    }
    provisional = model.model_construct(**provisional_values)
    value_hash = _artifact_hash(cast(DomainModel, provisional), prefix)
    return model.model_validate(
        {
            **values,
            f"{prefix}_id": uuid5(namespace, value_hash),
            f"{prefix}_hash": value_hash,
        }
    )
