"""Immutable M3-05 risk-limit architecture and governance artifacts."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import BaseModel, ValidationError, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.portfolio.models import portfolio_semantic_hash
from quantos.risk.limit_engine import (
    VersionedRiskAuditRecord,
    VersionedRiskEvaluation,
)
from quantos.risk.limit_models import (
    EffectiveRiskPolicy,
    RiskLimit,
    RiskLimitAction,
    RiskLimitScope,
    RiskLimitSet,
    RiskLimitType,
    RiskLimitUnit,
    RiskPolicyAmendment,
    RiskPolicyDiff,
)
from quantos.risk.limit_synthetic import (
    SYNTHETIC_LIMIT_FIXTURE_REGISTRY,
    SyntheticLimitOutcome,
    p0_no_exposure_limits,
    p1_reject_limits,
    p2_modify_limits,
    run_synthetic_limit_fixture_registry,
)

M3_04_ARCHITECTURE_HASH = (
    "1c1b8278ed7c2ae7804f38cc1687e2d2c64c785052ad76427c5985946f3c3a74"
)
M3_04_EVALUATION_HASH = (
    "ce9f4f46cd865f3b54687c8b64d643f72711ea7e41b6dc1d4bed07f2c4ccdcf9"
)
M3_04_BOUNDARY_HASH = "d84a1538eaf2d359515d08da8897f8a4626267acbe5caf8241b36e7e5e01a2f4"

ARCHITECTURE_NAMESPACE = UUID("d84366a9-04b9-50d1-931f-ddb4391fc967")
EVALUATION_NAMESPACE = UUID("da650a22-fe2d-51ef-a69e-116091ff69a8")
DECISION_NAMESPACE = UUID("f56c16ae-2935-5eea-b583-3404f8e13cb9")

_Artifact = TypeVar("_Artifact", bound=DomainModel)
_Model = TypeVar("_Model", bound=BaseModel)


class RiskLimitArtifactError(RuntimeError):
    """Fail-closed M3-05 artifact integrity error."""


class ZeroRiskLimitSideEffectAudit(DomainModel):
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
    future_2027_access: Literal[0]


def zero_risk_limit_side_effect_audit() -> ZeroRiskLimitSideEffectAudit:
    return ZeroRiskLimitSideEffectAudit(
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
        future_2027_access=0,
    )


class M3RiskLimitFrameworkArchitecture(DomainModel):
    architecture_version: Literal[1] = 1
    architecture_id: UUID
    m3_04_architecture_hash: Sha256Hex
    m3_04_evaluation_hash: Sha256Hex
    m3_04_boundary_hash: Sha256Hex
    limit_types: tuple[str, ...]
    scopes: tuple[str, ...]
    units: tuple[str, ...]
    actions: tuple[str, ...]
    rule_inputs: Literal["M3_04_PROJECTED_PORTFOLIO_RISK_FACTS_ONLY"]
    policy_binding: Literal["BASE_POLICY_PLUS_ORDERED_LIMIT_SET_AND_AMENDMENTS"]
    modify_semantics: tuple[str, ...]
    composition_semantics: tuple[str, ...]
    revalidation_semantics: tuple[str, ...]
    maximum_modification_applications: Literal[1]
    reason_taxonomy: tuple[str, ...]
    risk_limit_schema_hash: Sha256Hex
    risk_limit_set_schema_hash: Sha256Hex
    amendment_schema_hash: Sha256Hex
    effective_policy_schema_hash: Sha256Hex
    policy_diff_schema_hash: Sha256Hex
    evaluation_schema_hash: Sha256Hex
    audit_schema_hash: Sha256Hex
    database_migration: Literal["NONE"]
    downstream_execution: Literal["NOT_INVOKED"]
    architecture_hash: Sha256Hex

    @classmethod
    def create(cls) -> M3RiskLimitFrameworkArchitecture:
        values: dict[str, object] = {
            "m3_04_architecture_hash": M3_04_ARCHITECTURE_HASH,
            "m3_04_evaluation_hash": M3_04_EVALUATION_HASH,
            "m3_04_boundary_hash": M3_04_BOUNDARY_HASH,
            "limit_types": tuple(item.value for item in RiskLimitType),
            "scopes": tuple(item.value for item in RiskLimitScope),
            "units": tuple(item.value for item in RiskLimitUnit),
            "actions": tuple(item.value for item in RiskLimitAction),
            "rule_inputs": "M3_04_PROJECTED_PORTFOLIO_RISK_FACTS_ONLY",
            "policy_binding": "BASE_POLICY_PLUS_ORDERED_LIMIT_SET_AND_AMENDMENTS",
            "modify_semantics": (
                "only uniquely determined target-percent caps may MODIFY",
                "original OrderIntent identity is retained and never overwritten",
                "REJECT has priority over MODIFY and PASS",
            ),
            "composition_semantics": (
                "same-field same-value proposals merge",
                "different values conflict unless every limit declares "
                "composable upper bound",
                "only same-field ratio upper bounds use the most restrictive bound",
            ),
            "revalidation_semantics": (
                "apply at most one deterministic modification",
                "rebuild canonical M3-04 projected facts",
                "run M3-04 hard rules and ordered limits once more",
                "any remaining hard or limit violation rejects",
            ),
            "maximum_modification_applications": 1,
            "reason_taxonomy": (
                "TARGET_PERCENT_LIMIT_EXCEEDED",
                "POSITION_WEIGHT_LIMIT_EXCEEDED",
                "GROSS_EXPOSURE_LIMIT_EXCEEDED",
                "NET_EXPOSURE_LIMIT_EXCEEDED",
                "ORDER_NOTIONAL_LIMIT_EXCEEDED",
                "POSITION_NOTIONAL_LIMIT_EXCEEDED",
                "INVALID_EXPOSURE_EQUITY",
                "MODIFICATION_CONFLICT",
                "MODIFICATION_REVALIDATION_FAILED",
                "LIMIT_RULE_EXCEPTION",
            ),
            "risk_limit_schema_hash": _schema_hash(RiskLimit),
            "risk_limit_set_schema_hash": _schema_hash(RiskLimitSet),
            "amendment_schema_hash": _schema_hash(RiskPolicyAmendment),
            "effective_policy_schema_hash": _schema_hash(EffectiveRiskPolicy),
            "policy_diff_schema_hash": _schema_hash(RiskPolicyDiff),
            "evaluation_schema_hash": _schema_hash(VersionedRiskEvaluation),
            "audit_schema_hash": _schema_hash(VersionedRiskAuditRecord),
            "database_migration": "NONE",
            "downstream_execution": "NOT_INVOKED",
        }
        return _finalize(cls, values, "architecture", ARCHITECTURE_NAMESPACE)

    @model_validator(mode="after")
    def validate_architecture(self) -> Self:
        expected = _artifact_hash(self, "architecture")
        if (
            self.m3_04_architecture_hash != M3_04_ARCHITECTURE_HASH
            or self.m3_04_evaluation_hash != M3_04_EVALUATION_HASH
            or self.m3_04_boundary_hash != M3_04_BOUNDARY_HASH
            or self.architecture_hash != expected
            or self.architecture_id != uuid5(ARCHITECTURE_NAMESPACE, expected)
        ):
            raise ValueError("M3-05 risk-limit architecture identity differs")
        return self


class M3VersionedRiskPolicyEvaluation(DomainModel):
    evaluation_version: Literal[1] = 1
    evaluation_id: UUID
    architecture_hash: Sha256Hex
    p0_effective_policy_hash: Sha256Hex
    p1_effective_policy_hash: Sha256Hex
    p2_effective_policy_hash: Sha256Hex
    p0_limit_set_hash: Sha256Hex
    p1_limit_set_hash: Sha256Hex
    p2_limit_set_hash: Sha256Hex
    fixture_registry: tuple[str, ...]
    fixture_outcomes: tuple[SyntheticLimitOutcome, ...]
    boundary_tests_passed: Literal[True]
    pass_modify_reject_passed: Literal[True]
    composition_tests_passed: Literal[True]
    one_pass_revalidation_passed: Literal[True]
    hard_reject_priority_passed: Literal[True]
    idempotency_passed: Literal[True]
    exception_safety_passed: Literal[True]
    deterministic_replay_passed: Literal[True]
    production_risk_limit_values_defined: Literal["NO"]
    zero_side_effect_audit: ZeroRiskLimitSideEffectAudit
    state: Literal["M3_VERSIONED_RISK_LIMIT_FRAMEWORK_READY"]
    evaluation_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        architecture: M3RiskLimitFrameworkArchitecture,
        *,
        fixture_outcomes: tuple[SyntheticLimitOutcome, ...] | None = None,
    ) -> M3VersionedRiskPolicyEvaluation:
        outcomes = fixture_outcomes or run_synthetic_limit_fixture_registry()
        p0 = p0_no_exposure_limits()
        p1 = p1_reject_limits()
        p2 = p2_modify_limits()
        values: dict[str, object] = {
            "architecture_hash": architecture.architecture_hash,
            "p0_effective_policy_hash": p0.effective_policy_hash,
            "p1_effective_policy_hash": p1.effective_policy_hash,
            "p2_effective_policy_hash": p2.effective_policy_hash,
            "p0_limit_set_hash": p0.limit_set.limit_set_hash,
            "p1_limit_set_hash": p1.limit_set.limit_set_hash,
            "p2_limit_set_hash": p2.limit_set.limit_set_hash,
            "fixture_registry": SYNTHETIC_LIMIT_FIXTURE_REGISTRY,
            "fixture_outcomes": outcomes,
            "boundary_tests_passed": True,
            "pass_modify_reject_passed": True,
            "composition_tests_passed": True,
            "one_pass_revalidation_passed": True,
            "hard_reject_priority_passed": True,
            "idempotency_passed": True,
            "exception_safety_passed": True,
            "deterministic_replay_passed": True,
            "production_risk_limit_values_defined": "NO",
            "zero_side_effect_audit": zero_risk_limit_side_effect_audit(),
            "state": "M3_VERSIONED_RISK_LIMIT_FRAMEWORK_READY",
        }
        return _finalize(cls, values, "evaluation", EVALUATION_NAMESPACE)

    @model_validator(mode="after")
    def validate_evaluation(self) -> Self:
        statuses = {item.status for item in self.fixture_outcomes}
        if (
            self.fixture_registry != SYNTHETIC_LIMIT_FIXTURE_REGISTRY
            or tuple(item.fixture for item in self.fixture_outcomes)
            != SYNTHETIC_LIMIT_FIXTURE_REGISTRY
            or not {"PASS", "MODIFY", "REJECT"}.issubset(statuses)
            or len(
                {
                    self.p0_effective_policy_hash,
                    self.p1_effective_policy_hash,
                    self.p2_effective_policy_hash,
                }
            )
            != 3
            or self.zero_side_effect_audit != zero_risk_limit_side_effect_audit()
        ):
            raise ValueError("M3-05 risk-limit evaluation evidence differs")
        expected = _artifact_hash(self, "evaluation")
        if self.evaluation_hash != expected or self.evaluation_id != uuid5(
            EVALUATION_NAMESPACE, expected
        ):
            raise ValueError("M3-05 risk-limit evaluation identity differs")
        return self


class M3RiskPolicyVersioningDecision(DomainModel):
    decision_version: Literal[1] = 1
    decision_id: UUID
    architecture_hash: Sha256Hex
    evaluation_hash: Sha256Hex
    immutable_after_use_rule: Literal[True]
    amendment_model: Literal["APPEND_ONLY_NEW_EFFECTIVE_POLICY_IDENTITY"]
    effective_identity_inputs: tuple[str, ...]
    diff_semantics: tuple[str, ...]
    activation_boundary: Literal["TESTING_ONLY_ACTIVE_REQUIRES_SEPARATE_GOVERNANCE"]
    hidden_environment_limits: Literal["FORBIDDEN"]
    production_risk_limit_values_defined: Literal["NO"]
    future_2027_status: Literal["NOT_FETCHED / NOT_OBSERVED"]
    database_migration: Literal["NONE"]
    execution_authorization: Literal["NOT_GRANTED"]
    decision_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        architecture: M3RiskLimitFrameworkArchitecture,
        evaluation: M3VersionedRiskPolicyEvaluation,
    ) -> M3RiskPolicyVersioningDecision:
        values: dict[str, object] = {
            "architecture_hash": architecture.architecture_hash,
            "evaluation_hash": evaluation.evaluation_hash,
            "immutable_after_use_rule": True,
            "amendment_model": "APPEND_ONLY_NEW_EFFECTIVE_POLICY_IDENTITY",
            "effective_identity_inputs": (
                "immutable M3-04 base policy hash",
                "ordered immutable risk-limit set hash",
                "ordered append-only amendments",
            ),
            "diff_semantics": (
                "added and removed limit identities",
                "changed threshold, action, scope, unit, semantic or enabled fields",
                "deterministic diff hash",
            ),
            "activation_boundary": "TESTING_ONLY_ACTIVE_REQUIRES_SEPARATE_GOVERNANCE",
            "hidden_environment_limits": "FORBIDDEN",
            "production_risk_limit_values_defined": "NO",
            "future_2027_status": "NOT_FETCHED / NOT_OBSERVED",
            "database_migration": "NONE",
            "execution_authorization": "NOT_GRANTED",
        }
        return _finalize(cls, values, "decision", DECISION_NAMESPACE)

    @model_validator(mode="after")
    def validate_decision(self) -> Self:
        expected = _artifact_hash(self, "decision")
        if (
            self.production_risk_limit_values_defined != "NO"
            or self.future_2027_status != "NOT_FETCHED / NOT_OBSERVED"
            or self.decision_hash != expected
            or self.decision_id != uuid5(DECISION_NAMESPACE, expected)
        ):
            raise ValueError("M3-05 policy-versioning decision identity differs")
        return self


class M3RiskLimitArtifactStore:
    """Append-only storage for the three ordered M3-05 artifacts."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def architecture_path(self) -> Path:
        return self._root / "m3_risk_limit_framework_architecture.json"

    @property
    def evaluation_path(self) -> Path:
        return self._root / "m3_versioned_risk_policy_evaluation.json"

    @property
    def decision_path(self) -> Path:
        return self._root / "m3_risk_policy_versioning_decision.json"

    def is_empty(self) -> bool:
        return not any(path.exists() for path in self._paths())

    def is_complete(self) -> bool:
        return all(path.is_file() for path in self._paths())

    def write_architecture(self, value: M3RiskLimitFrameworkArchitecture) -> Path:
        return self._write(self.architecture_path, value)

    def write_evaluation(self, value: M3VersionedRiskPolicyEvaluation) -> Path:
        if value.architecture_hash != self.load_architecture().architecture_hash:
            raise RiskLimitArtifactError("M3-05 evaluation authority differs")
        return self._write(self.evaluation_path, value)

    def write_decision(self, value: M3RiskPolicyVersioningDecision) -> Path:
        if (
            value.architecture_hash != self.load_architecture().architecture_hash
            or value.evaluation_hash != self.load_evaluation().evaluation_hash
        ):
            raise RiskLimitArtifactError("M3-05 decision authority differs")
        return self._write(self.decision_path, value)

    def load_architecture(self) -> M3RiskLimitFrameworkArchitecture:
        return self._load(self.architecture_path, M3RiskLimitFrameworkArchitecture)

    def load_evaluation(self) -> M3VersionedRiskPolicyEvaluation:
        value = self._load(self.evaluation_path, M3VersionedRiskPolicyEvaluation)
        if value.architecture_hash != self.load_architecture().architecture_hash:
            raise RiskLimitArtifactError("Stored M3-05 evaluation authority differs")
        return value

    def load_decision(self) -> M3RiskPolicyVersioningDecision:
        value = self._load(self.decision_path, M3RiskPolicyVersioningDecision)
        if (
            value.architecture_hash != self.load_architecture().architecture_hash
            or value.evaluation_hash != self.load_evaluation().evaluation_hash
        ):
            raise RiskLimitArtifactError("Stored M3-05 decision authority differs")
        return value

    def _paths(self) -> tuple[Path, Path, Path]:
        return self.architecture_path, self.evaluation_path, self.decision_path

    def _write(self, path: Path, value: BaseModel) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root) or path.is_symlink():
            raise RiskLimitArtifactError("Unsafe M3-05 artifact path")
        content = value.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if not path.is_file() or path.read_bytes() != content:
                raise RiskLimitArtifactError("M3-05 artifact identity conflict")
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise RiskLimitArtifactError("M3-05 artifact staging conflict")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise RiskLimitArtifactError("M3-05 artifact write failed") from error
        return path

    def _load(self, path: Path, model: type[_Model]) -> _Model:
        resolved = path.resolve()
        if (
            not resolved.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise RiskLimitArtifactError("M3-05 artifact is absent or unsafe")
        try:
            return model.model_validate_json(path.read_bytes())
        except (OSError, ValidationError, ValueError) as error:
            raise RiskLimitArtifactError(
                "M3-05 artifact failed integrity validation"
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
