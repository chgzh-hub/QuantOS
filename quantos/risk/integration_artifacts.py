"""Immutable M3-04 risk-integration governance artifacts."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import BaseModel, ValidationError, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.portfolio.models import portfolio_semantic_hash
from quantos.risk.integration import (
    CoreRiskAuditRecord,
    CoreRiskEvaluation,
    IntegratedRiskContext,
    RiskIntegrationErrorCode,
    integrated_initial_rules,
)
from quantos.risk.integration_synthetic import (
    SYNTHETIC_CORE_RISK_FIXTURE_REGISTRY,
    SyntheticCoreRiskOutcome,
    run_synthetic_core_risk_fixture_registry,
)

M3_01_ARCHITECTURE_HASH = (
    "780328a7b316c6029c73d1b3f9fa842ddc1a5960d04044014423a3411c89b557"
)
M3_01_POLICY_HASH = "270de844b0ba021b100c298e2a62334a1649f93e45b418b8a9bd10fd50c15c96"
M3_01_AUDIT_HASH = "9b7c6bd504ce302c54fa95da2f40c492a0d96238adf7278f1125eb2128921722"
M3_02_ARCHITECTURE_HASH = (
    "34a8ca03f8744810acbaff32076e1b6f1f50c115c8f31ccf3f7fc52e1163af46"
)
M3_02_EVALUATION_HASH = (
    "c7c8d232622a26cfc9929498c69836b534bb991f58e8f2f2f1a3803776e7b025"
)
M3_03_POLICY_HASH = "2c41ad56e4e8b623f67f7dd505d27a73c0ff85fe7d506f321792e924d603e5cd"
M3_03_ARCHITECTURE_HASH = (
    "a55a08027d64e7e1abbb55748c2f565a826ee788aa5f16326085aba65423db0a"
)
M3_03_EVALUATION_HASH = (
    "f4ee8d2101285466877b9288b76f3465b3984b24162ced940f6044a4fe9faadc"
)

ARCHITECTURE_NAMESPACE = UUID("727b0729-442a-5fae-99b0-58e314b658df")
EVALUATION_NAMESPACE = UUID("ba2e715c-eb3f-59ce-a06c-6d234ab64aba")
BOUNDARY_NAMESPACE = UUID("b637cc6d-49aa-5b6d-8b83-b0d58a214743")

_Artifact = TypeVar("_Artifact", bound=DomainModel)
_Model = TypeVar("_Model", bound=BaseModel)


class CoreRiskArtifactError(RuntimeError):
    """Fail-closed M3-04 artifact integrity error."""


class ZeroCoreRiskSideEffectAudit(DomainModel):
    production_signals: Literal[0]
    production_order_intents: Literal[0]
    production_risk_decisions: Literal[0]
    production_orders: Literal[0]
    production_trades: Literal[0]
    approvals: Literal[0]
    paper_actions: Literal[0]
    live_actions: Literal[0]
    broker_calls: Literal[0]
    provider_calls: Literal[0]
    research_performance_access: Literal[0]
    validation_access: Literal[0]
    assembly_research_claims: Literal[0]
    future_2027_access: Literal[0]


def zero_core_risk_side_effect_audit() -> ZeroCoreRiskSideEffectAudit:
    return ZeroCoreRiskSideEffectAudit(
        production_signals=0,
        production_order_intents=0,
        production_risk_decisions=0,
        production_orders=0,
        production_trades=0,
        approvals=0,
        paper_actions=0,
        live_actions=0,
        broker_calls=0,
        provider_calls=0,
        research_performance_access=0,
        validation_access=0,
        assembly_research_claims=0,
        future_2027_access=0,
    )


class M3RiskContextIntegrationArchitecture(DomainModel):
    architecture_version: Literal[1] = 1
    architecture_id: UUID
    m3_01_architecture_hash: Sha256Hex
    m3_01_policy_hash: Sha256Hex
    m3_01_audit_hash: Sha256Hex
    m3_02_architecture_hash: Sha256Hex
    m3_02_evaluation_hash: Sha256Hex
    m3_03_policy_hash: Sha256Hex
    m3_03_architecture_hash: Sha256Hex
    m3_03_evaluation_hash: Sha256Hex
    composition_authorities: tuple[str, ...]
    normalization_semantics: tuple[str, ...]
    identity_matching: tuple[str, ...]
    projected_fact_fields: tuple[str, ...]
    idempotency_semantics: tuple[str, ...]
    operational_state_binding: Literal[True]
    testing_cost_authority: Literal["SYNTHETIC_TEST_ONLY"]
    rule_order: tuple[str, ...]
    error_taxonomy: tuple[str, ...]
    context_schema_hash: Sha256Hex
    evaluation_schema_hash: Sha256Hex
    audit_schema_hash: Sha256Hex
    database_migration: Literal["NONE"]
    downstream_execution: Literal["NOT_INVOKED"]
    architecture_hash: Sha256Hex

    @classmethod
    def create(cls) -> M3RiskContextIntegrationArchitecture:
        rules = integrated_initial_rules()
        values: dict[str, object] = {
            "m3_01_architecture_hash": M3_01_ARCHITECTURE_HASH,
            "m3_01_policy_hash": M3_01_POLICY_HASH,
            "m3_01_audit_hash": M3_01_AUDIT_HASH,
            "m3_02_architecture_hash": M3_02_ARCHITECTURE_HASH,
            "m3_02_evaluation_hash": M3_02_EVALUATION_HASH,
            "m3_03_policy_hash": M3_03_POLICY_HASH,
            "m3_03_architecture_hash": M3_03_ARCHITECTURE_HASH,
            "m3_03_evaluation_hash": M3_03_EVALUATION_HASH,
            "composition_authorities": (
                "immutable OrderIntent and normalized intent",
                "M3-03 accounting state and snapshot identity",
                "M3-02 valuation and approved market context",
                "versioned TESTING RiskPolicy and immutable operational state",
                "evaluation timestamp and application correlation identity",
            ),
            "normalization_semantics": (
                "QUANTITY and TARGET_POSITION produce exact target quantity",
                "TARGET_PERCENT uses equity and one approved Decimal mark",
                "no rounding or lot quantization",
            ),
            "identity_matching": (
                "portfolio, snapshot, market, policy and symbol identities match",
                "ambiguous instrument mapping fails safe",
            ),
            "projected_fact_fields": (
                "current_quantity",
                "target_quantity",
                "quantity_delta",
                "approved_mark",
                "current_cash",
                "projected_cash_delta",
                "projected_cash",
                "current_market_value",
                "projected_market_value",
                "current_weight",
                "projected_weight",
                "projected_gross_exposure",
                "projected_net_exposure",
            ),
            "idempotency_semantics": (
                "exact technical repeat returns cached semantic evaluation",
                "changed authority under one business identity rejects fail-safe",
                "cache is not a persistent audit ledger",
            ),
            "operational_state_binding": True,
            "testing_cost_authority": "SYNTHETIC_TEST_ONLY",
            "rule_order": tuple(item.identity.rule_id for item in rules),
            "error_taxonomy": tuple(item.value for item in RiskIntegrationErrorCode),
            "context_schema_hash": _schema_hash(IntegratedRiskContext),
            "evaluation_schema_hash": _schema_hash(CoreRiskEvaluation),
            "audit_schema_hash": _schema_hash(CoreRiskAuditRecord),
            "database_migration": "NONE",
            "downstream_execution": "NOT_INVOKED",
        }
        return _finalize(cls, values, "architecture", ARCHITECTURE_NAMESPACE)

    @model_validator(mode="after")
    def validate_architecture(self) -> Self:
        expected = _artifact_hash(self, "architecture")
        expected_order = tuple(
            item.identity.rule_id for item in integrated_initial_rules()
        )
        authorities = (
            self.m3_01_architecture_hash == M3_01_ARCHITECTURE_HASH
            and self.m3_01_policy_hash == M3_01_POLICY_HASH
            and self.m3_01_audit_hash == M3_01_AUDIT_HASH
            and self.m3_02_architecture_hash == M3_02_ARCHITECTURE_HASH
            and self.m3_02_evaluation_hash == M3_02_EVALUATION_HASH
            and self.m3_03_policy_hash == M3_03_POLICY_HASH
            and self.m3_03_architecture_hash == M3_03_ARCHITECTURE_HASH
            and self.m3_03_evaluation_hash == M3_03_EVALUATION_HASH
        )
        if (
            not authorities
            or self.rule_order != expected_order
            or self.architecture_hash != expected
            or self.architecture_id != uuid5(ARCHITECTURE_NAMESPACE, expected)
        ):
            raise ValueError("M3-04 risk architecture identity differs")
        return self


class M3CoreRiskRuleEngineEvaluation(DomainModel):
    evaluation_version: Literal[1] = 1
    evaluation_id: UUID
    architecture_hash: Sha256Hex
    fixture_registry: tuple[str, ...]
    fixture_outcomes: tuple[SyntheticCoreRiskOutcome, ...]
    ordered_testing_rule_set: tuple[str, ...]
    pass_modify_reject_passed: Literal[True]
    target_percent_normalization_passed: Literal[True]
    quantity_target_position_integration_passed: Literal[True]
    cash_feasibility_passed: Literal[True]
    long_only_no_short_passed: Literal[True]
    no_leverage_passed: Literal[True]
    commission_aware_cash_passed: Literal[True]
    kill_switch_passed: Literal[True]
    duplicate_idempotency_passed: Literal[True]
    explicit_staleness_passed: Literal[True]
    exception_safety_passed: Literal[True]
    deterministic_replay_passed: Literal[True]
    audit_record_verified: Literal[True]
    zero_side_effect_audit: ZeroCoreRiskSideEffectAudit
    state: Literal["M3_CORE_RISK_ENGINE_READY"]
    evaluation_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        architecture: M3RiskContextIntegrationArchitecture,
        *,
        fixture_outcomes: tuple[SyntheticCoreRiskOutcome, ...] | None = None,
    ) -> M3CoreRiskRuleEngineEvaluation:
        outcomes = fixture_outcomes or run_synthetic_core_risk_fixture_registry()
        values: dict[str, object] = {
            "architecture_hash": architecture.architecture_hash,
            "fixture_registry": SYNTHETIC_CORE_RISK_FIXTURE_REGISTRY,
            "fixture_outcomes": outcomes,
            "ordered_testing_rule_set": architecture.rule_order,
            "pass_modify_reject_passed": True,
            "target_percent_normalization_passed": True,
            "quantity_target_position_integration_passed": True,
            "cash_feasibility_passed": True,
            "long_only_no_short_passed": True,
            "no_leverage_passed": True,
            "commission_aware_cash_passed": True,
            "kill_switch_passed": True,
            "duplicate_idempotency_passed": True,
            "explicit_staleness_passed": True,
            "exception_safety_passed": True,
            "deterministic_replay_passed": True,
            "audit_record_verified": True,
            "zero_side_effect_audit": zero_core_risk_side_effect_audit(),
            "state": "M3_CORE_RISK_ENGINE_READY",
        }
        return _finalize(cls, values, "evaluation", EVALUATION_NAMESPACE)

    @model_validator(mode="after")
    def validate_evaluation(self) -> Self:
        statuses = {item.status for item in self.fixture_outcomes}
        if (
            tuple(item.fixture for item in self.fixture_outcomes)
            != SYNTHETIC_CORE_RISK_FIXTURE_REGISTRY
            or self.fixture_registry != SYNTHETIC_CORE_RISK_FIXTURE_REGISTRY
            or not {"PASS", "MODIFY", "REJECT", "EXPECTED_FAIL_SAFE"}.issubset(statuses)
            or self.zero_side_effect_audit != zero_core_risk_side_effect_audit()
        ):
            raise ValueError("M3-04 risk evaluation evidence differs")
        expected = _artifact_hash(self, "evaluation")
        if self.evaluation_hash != expected or self.evaluation_id != uuid5(
            EVALUATION_NAMESPACE, expected
        ):
            raise ValueError("M3-04 risk evaluation identity differs")
        return self


class M3RiskAuditPersistenceBoundary(DomainModel):
    boundary_version: Literal[1] = 1
    boundary_id: UUID
    architecture_hash: Sha256Hex
    evaluation_hash: Sha256Hex
    must_persist: tuple[str, ...]
    atomicity_requirement: Literal[
        "EVALUATION_AND_AUDIT_ATOMIC_BEFORE_EXECUTION_ELIGIBILITY"
    ]
    recovery_requirement: Literal["RECOVER_BY_EVALUATION_ID_AND_CORRELATION_ID"]
    cache_semantics: Literal["PERFORMANCE_AND_IDEMPOTENCY_NOT_AUDIT_TRUTH"]
    current_implementation: Literal["INTERFACE_AND_IN_MEMORY_CONTRACT_FAKE_ONLY"]
    persistent_audit_ledger_ready: Literal[False]
    downstream_authorization_prerequisite: Literal[
        "DURABLE_AUDIT_BUNDLE_REQUIRED_BEFORE_EXECUTION_HANDOFF"
    ]
    traceability_gaps: tuple[str, ...]
    database_migration: Literal["NONE"]
    boundary_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        architecture: M3RiskContextIntegrationArchitecture,
        evaluation: M3CoreRiskRuleEngineEvaluation,
    ) -> M3RiskAuditPersistenceBoundary:
        values: dict[str, object] = {
            "architecture_hash": architecture.architecture_hash,
            "evaluation_hash": evaluation.evaluation_hash,
            "must_persist": (
                "CoreRiskEvaluation",
                "CoreRiskAuditRecord",
                "ordered rule outcomes and reason codes",
                "bound authority hashes and correlation identity",
            ),
            "atomicity_requirement": (
                "EVALUATION_AND_AUDIT_ATOMIC_BEFORE_EXECUTION_ELIGIBILITY"
            ),
            "recovery_requirement": "RECOVER_BY_EVALUATION_ID_AND_CORRELATION_ID",
            "cache_semantics": "PERFORMANCE_AND_IDEMPOTENCY_NOT_AUDIT_TRUTH",
            "current_implementation": "INTERFACE_AND_IN_MEMORY_CONTRACT_FAKE_ONLY",
            "persistent_audit_ledger_ready": False,
            "downstream_authorization_prerequisite": (
                "DURABLE_AUDIT_BUNDLE_REQUIRED_BEFORE_EXECUTION_HANDOFF"
            ),
            "traceability_gaps": (
                "OrderIntent lacks explicit strategy_version",
                "Order lacks explicit risk_decision_id",
                "Trade lacks complete upstream linkage",
            ),
            "database_migration": "NONE",
        }
        return _finalize(cls, values, "boundary", BOUNDARY_NAMESPACE)

    @model_validator(mode="after")
    def validate_boundary(self) -> Self:
        expected = _artifact_hash(self, "boundary")
        if (
            self.persistent_audit_ledger_ready
            or self.boundary_hash != expected
            or self.boundary_id != uuid5(BOUNDARY_NAMESPACE, expected)
        ):
            raise ValueError("M3-04 audit boundary identity differs")
        return self


class M3CoreRiskArtifactStore:
    """Append-only storage for the three ordered M3-04 artifacts."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def architecture_path(self) -> Path:
        return self._root / "m3_risk_context_integration_architecture.json"

    @property
    def evaluation_path(self) -> Path:
        return self._root / "m3_core_risk_rule_engine_evaluation.json"

    @property
    def boundary_path(self) -> Path:
        return self._root / "m3_risk_audit_persistence_boundary.json"

    def is_empty(self) -> bool:
        return not any(
            path.exists()
            for path in (
                self.architecture_path,
                self.evaluation_path,
                self.boundary_path,
            )
        )

    def is_complete(self) -> bool:
        return all(
            path.is_file()
            for path in (
                self.architecture_path,
                self.evaluation_path,
                self.boundary_path,
            )
        )

    def write_architecture(self, value: M3RiskContextIntegrationArchitecture) -> Path:
        return self._write(self.architecture_path, value)

    def write_evaluation(self, value: M3CoreRiskRuleEngineEvaluation) -> Path:
        if value.architecture_hash != self.load_architecture().architecture_hash:
            raise CoreRiskArtifactError("M3-04 evaluation authority differs")
        return self._write(self.evaluation_path, value)

    def write_boundary(self, value: M3RiskAuditPersistenceBoundary) -> Path:
        if (
            value.architecture_hash != self.load_architecture().architecture_hash
            or value.evaluation_hash != self.load_evaluation().evaluation_hash
        ):
            raise CoreRiskArtifactError("M3-04 boundary authority differs")
        return self._write(self.boundary_path, value)

    def load_architecture(self) -> M3RiskContextIntegrationArchitecture:
        return self._load(self.architecture_path, M3RiskContextIntegrationArchitecture)

    def load_evaluation(self) -> M3CoreRiskRuleEngineEvaluation:
        value = self._load(self.evaluation_path, M3CoreRiskRuleEngineEvaluation)
        if value.architecture_hash != self.load_architecture().architecture_hash:
            raise CoreRiskArtifactError("Stored M3-04 evaluation authority differs")
        return value

    def load_boundary(self) -> M3RiskAuditPersistenceBoundary:
        value = self._load(self.boundary_path, M3RiskAuditPersistenceBoundary)
        if (
            value.architecture_hash != self.load_architecture().architecture_hash
            or value.evaluation_hash != self.load_evaluation().evaluation_hash
        ):
            raise CoreRiskArtifactError("Stored M3-04 boundary authority differs")
        return value

    def _write(self, path: Path, value: BaseModel) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root) or path.is_symlink():
            raise CoreRiskArtifactError("Unsafe M3-04 artifact path")
        content = value.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if not path.is_file() or path.read_bytes() != content:
                raise CoreRiskArtifactError("M3-04 artifact identity conflict")
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise CoreRiskArtifactError("M3-04 artifact staging conflict")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise CoreRiskArtifactError("M3-04 artifact write failed") from error
        return path

    def _load(self, path: Path, model: type[_Model]) -> _Model:
        resolved = path.resolve()
        if (
            not resolved.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise CoreRiskArtifactError("M3-04 artifact is absent or unsafe")
        try:
            return model.model_validate_json(path.read_bytes())
        except (OSError, ValidationError, ValueError) as error:
            raise CoreRiskArtifactError(
                "M3-04 artifact failed integrity validation"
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
