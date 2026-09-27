"""Immutable models for deterministic Portfolio/Risk evaluation."""

from __future__ import annotations

import hashlib
from decimal import Decimal
from typing import Any, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.enums import RiskDecisionType
from quantos.core.models import OrderIntent, PortfolioSnapshot, RiskDecision
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import SemanticVersion, Sha256Hex
from quantos.core.types import (
    NonEmptyStr,
    NonNegativeDecimal,
    PositiveDecimal,
    UnitDecimal,
    UtcDateTime,
)
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.risk.enums import (
    KillSwitch,
    RiskPolicyStatus,
    RiskReasonCode,
    RiskRuleCategory,
    TraceabilitySeverity,
)

POLICY_NAMESPACE = UUID("f34f67e4-16a9-5226-899f-23e2434b25cc")
MARKET_CONTEXT_NAMESPACE = UUID("8886c1d7-a2ce-5fa9-97b4-717f3f263aac")
RISK_CONTEXT_NAMESPACE = UUID("f8944190-b5cb-559b-89b4-eb542e950a6d")
EVALUATION_NAMESPACE = UUID("6a2cc997-dc68-5531-8b0f-23dbd468bce0")
DECISION_NAMESPACE = UUID("ae374116-3781-5abc-a420-8a51b94c367d")
AUDIT_NAMESPACE = UUID("3120df67-c278-50ec-8877-cb2dcb3bbb6e")

_HashedModel = TypeVar("_HashedModel", bound=DomainModel)


def deterministic_hash(value: object) -> str:
    """Hash already JSON-compatible semantic material."""

    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def domain_model_hash(value: DomainModel, *, exclude: set[str] | None = None) -> str:
    return deterministic_hash(value.model_dump(mode="json", exclude=exclude or set()))


class RiskRuleIdentity(DomainModel):
    rule_id: NonEmptyStr
    rule_version: SemanticVersion
    name: NonEmptyStr
    category: RiskRuleCategory


class RiskPolicyConstraints(DomainModel):
    """Explicit current policy switches with no numerical risk thresholds."""

    long_only: bool
    cash_only: bool
    no_leverage: bool
    no_short: bool
    active_kill_switches: tuple[KillSwitch, ...] = ()

    @model_validator(mode="after")
    def validate_switches(self) -> Self:
        if len(set(self.active_kill_switches)) != len(self.active_kill_switches):
            raise ValueError("active kill switches must be unique")
        return self


class RiskPolicy(DomainModel):
    """Versioned policy identity with explicit deterministic rule order."""

    policy_id: UUID
    version: SemanticVersion
    name: NonEmptyStr
    status: RiskPolicyStatus
    rule_registry: tuple[RiskRuleIdentity, ...] = Field(min_length=1)
    constraints: RiskPolicyConstraints
    created_at: UtcDateTime
    policy_hash: Sha256Hex

    @classmethod
    def create_testing(
        cls,
        *,
        version: str,
        name: str,
        rule_registry: tuple[RiskRuleIdentity, ...],
        constraints: RiskPolicyConstraints,
        created_at: UtcDateTime,
    ) -> RiskPolicy:
        values: dict[str, object] = {
            "version": version,
            "name": name,
            "status": RiskPolicyStatus.TESTING,
            "rule_registry": rule_registry,
            "constraints": constraints,
            "created_at": created_at,
        }
        return _finalize_hashed(cls, values, "policy", POLICY_NAMESPACE)

    @model_validator(mode="after")
    def validate_policy(self) -> Self:
        identities = tuple(
            (item.rule_id, item.rule_version) for item in self.rule_registry
        )
        expected_hash = domain_model_hash(self, exclude={"policy_id", "policy_hash"})
        if len(set(identities)) != len(identities):
            raise ValueError("risk policy rule identities must be unique")
        if self.policy_hash != expected_hash:
            raise ValueError("risk policy hash differs")
        if self.policy_id != uuid5(POLICY_NAMESPACE, expected_hash):
            raise ValueError("risk policy identity differs")
        return self


class ApprovedMarketContext(DomainModel):
    """Approved market fact supplied to RiskEngine without Provider access."""

    context_id: UUID
    symbol: NonEmptyStr
    as_of: UtcDateTime
    reference_price: PositiveDecimal
    source_identity: NonEmptyStr
    context_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        symbol: str,
        as_of: UtcDateTime,
        reference_price: PositiveDecimal,
        source_identity: str,
    ) -> ApprovedMarketContext:
        values: dict[str, object] = {
            "symbol": symbol,
            "as_of": as_of,
            "reference_price": reference_price,
            "source_identity": source_identity,
        }
        return _finalize_hashed(cls, values, "context", MARKET_CONTEXT_NAMESPACE)

    @model_validator(mode="after")
    def validate_context(self) -> Self:
        expected_hash = domain_model_hash(self, exclude={"context_id", "context_hash"})
        if self.context_hash != expected_hash:
            raise ValueError("approved market context hash differs")
        if self.context_id != uuid5(MARKET_CONTEXT_NAMESPACE, expected_hash):
            raise ValueError("approved market context identity differs")
        return self


class NormalizedOrderIntent(DomainModel):
    """Risk-facing representation; never a Broker order."""

    order_intent_id: UUID
    symbol: NonEmptyStr
    source_intent_type: NonEmptyStr
    desired_quantity: Decimal | None = None
    desired_target_percent: UnitDecimal | None = None
    current_quantity: Decimal
    current_percent: Decimal | None = None
    delta_quantity: Decimal
    delta_percent: Decimal | None = None
    reference_price: PositiveDecimal


class RiskIdempotencyIdentity(DomainModel):
    order_intent_id: UUID
    policy_id: UUID
    policy_version: SemanticVersion
    policy_hash: Sha256Hex
    portfolio_snapshot_hash: Sha256Hex
    market_context_hash: Sha256Hex
    idempotency_key: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        intent: OrderIntent,
        policy: RiskPolicy,
        portfolio: PortfolioSnapshot,
        market_context: ApprovedMarketContext,
    ) -> RiskIdempotencyIdentity:
        portfolio_hash = domain_model_hash(portfolio)
        values: dict[str, object] = {
            "order_intent_id": intent.order_intent_id,
            "policy_id": policy.policy_id,
            "policy_version": policy.version,
            "policy_hash": policy.policy_hash,
            "portfolio_snapshot_hash": portfolio_hash,
            "market_context_hash": market_context.context_hash,
        }
        key = deterministic_hash(
            {
                "order_intent_id": str(intent.order_intent_id),
                "policy_id": str(policy.policy_id),
                "policy_version": policy.version,
                "policy_hash": policy.policy_hash,
                "portfolio_snapshot_hash": portfolio_hash,
                "market_context_hash": market_context.context_hash,
            }
        )
        return cls.model_validate({**values, "idempotency_key": key})

    @model_validator(mode="after")
    def validate_key(self) -> Self:
        material = self.model_dump(mode="json", exclude={"idempotency_key"})
        if self.idempotency_key != deterministic_hash(material):
            raise ValueError("risk idempotency key differs")
        return self


class RiskTraceability(DomainModel):
    correlation_id: UUID
    strategy_id: NonEmptyStr
    strategy_version: NonEmptyStr | None = None
    signal_id: UUID | None = None


class RiskContext(DomainModel):
    """Immutable inputs used by every ordered RiskRule."""

    context_id: UUID
    order_intent: OrderIntent
    normalized_intent: NormalizedOrderIntent
    portfolio_snapshot: PortfolioSnapshot
    market_context: ApprovedMarketContext
    policy_id: UUID
    policy_version: SemanticVersion
    policy_hash: Sha256Hex
    policy_constraints: RiskPolicyConstraints
    evaluation_timestamp: UtcDateTime
    idempotency: RiskIdempotencyIdentity
    traceability: RiskTraceability
    prior_idempotency_keys: tuple[Sha256Hex, ...] = ()
    intent_stale: bool = False
    symbol_eligible: bool = True
    context_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        order_intent: OrderIntent,
        normalized_intent: NormalizedOrderIntent,
        portfolio_snapshot: PortfolioSnapshot,
        market_context: ApprovedMarketContext,
        policy: RiskPolicy,
        evaluation_timestamp: UtcDateTime,
        traceability: RiskTraceability,
        prior_idempotency_keys: tuple[str, ...] = (),
        intent_stale: bool = False,
        symbol_eligible: bool = True,
    ) -> RiskContext:
        values: dict[str, object] = {
            "order_intent": order_intent,
            "normalized_intent": normalized_intent,
            "portfolio_snapshot": portfolio_snapshot,
            "market_context": market_context,
            "policy_id": policy.policy_id,
            "policy_version": policy.version,
            "policy_hash": policy.policy_hash,
            "policy_constraints": policy.constraints,
            "evaluation_timestamp": evaluation_timestamp,
            "idempotency": RiskIdempotencyIdentity.create(
                intent=order_intent,
                policy=policy,
                portfolio=portfolio_snapshot,
                market_context=market_context,
            ),
            "traceability": traceability,
            "prior_idempotency_keys": prior_idempotency_keys,
            "intent_stale": intent_stale,
            "symbol_eligible": symbol_eligible,
        }
        return _finalize_hashed(cls, values, "context", RISK_CONTEXT_NAMESPACE)

    @model_validator(mode="after")
    def validate_risk_context(self) -> Self:
        expected_hash = domain_model_hash(self, exclude={"context_id", "context_hash"})
        if self.evaluation_timestamp < self.order_intent.created_at:
            raise ValueError("evaluation timestamp cannot precede intent")
        if self.normalized_intent.order_intent_id != self.order_intent.order_intent_id:
            raise ValueError("normalized intent identity differs")
        if self.normalized_intent.symbol != self.order_intent.symbol:
            raise ValueError("normalized intent symbol differs")
        if self.market_context.symbol != self.order_intent.symbol:
            raise ValueError("market context symbol differs")
        if self.traceability.strategy_id != self.order_intent.strategy_id:
            raise ValueError("traceability strategy identity differs")
        if (
            self.idempotency.policy_id != self.policy_id
            or self.idempotency.policy_hash != self.policy_hash
            or self.idempotency.order_intent_id != self.order_intent.order_intent_id
        ):
            raise ValueError("risk context idempotency authority differs")
        if len(set(self.prior_idempotency_keys)) != len(self.prior_idempotency_keys):
            raise ValueError("prior idempotency keys must be unique")
        if self.context_hash != expected_hash:
            raise ValueError("risk context hash differs")
        if self.context_id != uuid5(RISK_CONTEXT_NAMESPACE, expected_hash):
            raise ValueError("risk context identity differs")
        return self


class RiskModificationProposal(DomainModel):
    modified_quantity: PositiveDecimal | None = None
    modified_target_quantity: NonNegativeDecimal | None = None
    modified_target_percent: UnitDecimal | None = None
    modified_limit_price: PositiveDecimal | None = None

    @model_validator(mode="after")
    def require_change(self) -> Self:
        if not any(value is not None for value in self.model_dump().values()):
            raise ValueError("modification proposal requires a changed field")
        return self


class RiskAuditFact(DomainModel):
    key: NonEmptyStr
    value: NonEmptyStr


class RiskRuleResult(DomainModel):
    rule: RiskRuleIdentity
    outcome: RiskDecisionType
    reason_code: RiskReasonCode
    safe_reason: NonEmptyStr
    modification: RiskModificationProposal | None = None
    audit_metadata: tuple[RiskAuditFact, ...] = ()
    exception_type: NonEmptyStr | None = None

    @model_validator(mode="after")
    def validate_result(self) -> Self:
        if self.outcome is RiskDecisionType.MODIFY and self.modification is None:
            raise ValueError("MODIFY rule result requires a proposal")
        if (
            self.outcome is not RiskDecisionType.MODIFY
            and self.modification is not None
        ):
            raise ValueError("only MODIFY rule result may carry a proposal")
        if self.reason_code is RiskReasonCode.RULE_EXCEPTION:
            if (
                self.outcome is not RiskDecisionType.REJECT
                or self.exception_type is None
            ):
                raise ValueError("rule exception must be a typed REJECT")
        elif self.exception_type is not None:
            raise ValueError("exception type is only valid for rule exception")
        return self


class RiskEvaluation(DomainModel):
    evaluation_id: UUID
    order_intent_id: UUID
    context_id: UUID
    context_hash: Sha256Hex
    idempotency_key: Sha256Hex
    policy_id: UUID
    policy_version: SemanticVersion
    policy_hash: Sha256Hex
    ordered_rule_results: tuple[RiskRuleResult, ...] = Field(min_length=1)
    final_decision: RiskDecision
    evaluation_timestamp: UtcDateTime
    evaluation_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        context: RiskContext,
        ordered_rule_results: tuple[RiskRuleResult, ...],
        final_decision: RiskDecision,
    ) -> RiskEvaluation:
        values: dict[str, object] = {
            "order_intent_id": context.order_intent.order_intent_id,
            "context_id": context.context_id,
            "context_hash": context.context_hash,
            "idempotency_key": context.idempotency.idempotency_key,
            "policy_id": context.policy_id,
            "policy_version": context.policy_version,
            "policy_hash": context.policy_hash,
            "ordered_rule_results": ordered_rule_results,
            "final_decision": final_decision,
            "evaluation_timestamp": context.evaluation_timestamp,
        }
        return _finalize_hashed(cls, values, "evaluation", EVALUATION_NAMESPACE)

    @model_validator(mode="after")
    def validate_evaluation(self) -> Self:
        expected_hash = domain_model_hash(
            self, exclude={"evaluation_id", "evaluation_hash"}
        )
        if self.final_decision.order_intent_id != self.order_intent_id:
            raise ValueError("final decision references another intent")
        if self.final_decision.timestamp != self.evaluation_timestamp:
            raise ValueError("final decision timestamp differs")
        if self.evaluation_hash != expected_hash:
            raise ValueError("risk evaluation hash differs")
        if self.evaluation_id != uuid5(EVALUATION_NAMESPACE, expected_hash):
            raise ValueError("risk evaluation identity differs")
        return self


class M3TraceabilityGap(DomainModel):
    missing_linkage: NonEmptyStr
    severity: TraceabilitySeverity
    remediation_stage: NonEmptyStr


def traceability_gap_registry() -> tuple[M3TraceabilityGap, ...]:
    return (
        M3TraceabilityGap(
            missing_linkage="OrderIntent has no explicit strategy_version",
            severity=TraceabilitySeverity.HIGH,
            remediation_stage="BEFORE_EXECUTION_INTEGRATION_DOMAIN_REVIEW",
        ),
        M3TraceabilityGap(
            missing_linkage="Order has no explicit risk_decision_id",
            severity=TraceabilitySeverity.HIGH,
            remediation_stage="BEFORE_EXECUTION_INTEGRATION_DOMAIN_REVIEW",
        ),
        M3TraceabilityGap(
            missing_linkage="Trade does not directly carry all upstream identities",
            severity=TraceabilitySeverity.MEDIUM,
            remediation_stage="BEFORE_PERSISTENT_EXECUTION_AUDIT",
        ),
    )


class RiskAuditRecord(DomainModel):
    """Persistence-neutral audit fact; EventBus is not its source of truth."""

    audit_id: UUID
    correlation_id: UUID
    evaluation_id: UUID
    evaluation_hash: Sha256Hex
    order_intent_id: UUID
    context_hash: Sha256Hex
    policy_id: UUID
    policy_version: SemanticVersion
    policy_hash: Sha256Hex
    ordered_rule_identities: tuple[NonEmptyStr, ...]
    ordered_outcomes: tuple[RiskDecisionType, ...]
    reason_codes: tuple[RiskReasonCode, ...]
    final_outcome: RiskDecisionType
    final_risk_decision_id: UUID
    timestamp: UtcDateTime
    audit_hash: Sha256Hex

    @classmethod
    def from_evaluation(
        cls, evaluation: RiskEvaluation, *, correlation_id: UUID
    ) -> RiskAuditRecord:
        values: dict[str, object] = {
            "correlation_id": correlation_id,
            "evaluation_id": evaluation.evaluation_id,
            "evaluation_hash": evaluation.evaluation_hash,
            "order_intent_id": evaluation.order_intent_id,
            "context_hash": evaluation.context_hash,
            "policy_id": evaluation.policy_id,
            "policy_version": evaluation.policy_version,
            "policy_hash": evaluation.policy_hash,
            "ordered_rule_identities": tuple(
                item.rule.rule_id for item in evaluation.ordered_rule_results
            ),
            "ordered_outcomes": tuple(
                item.outcome for item in evaluation.ordered_rule_results
            ),
            "reason_codes": tuple(
                item.reason_code for item in evaluation.ordered_rule_results
            ),
            "final_outcome": evaluation.final_decision.decision,
            "final_risk_decision_id": evaluation.final_decision.risk_decision_id,
            "timestamp": evaluation.evaluation_timestamp,
        }
        return _finalize_hashed(cls, values, "audit", AUDIT_NAMESPACE)

    @model_validator(mode="after")
    def validate_audit(self) -> Self:
        expected_hash = domain_model_hash(self, exclude={"audit_id", "audit_hash"})
        if not (
            len(self.ordered_rule_identities)
            == len(self.ordered_outcomes)
            == len(self.reason_codes)
        ):
            raise ValueError("risk audit ordered facts differ in length")
        if self.audit_hash != expected_hash:
            raise ValueError("risk audit hash differs")
        if self.audit_id != uuid5(AUDIT_NAMESPACE, expected_hash):
            raise ValueError("risk audit identity differs")
        return self


def deterministic_decision_id(material: object) -> UUID:
    return uuid5(DECISION_NAMESPACE, deterministic_hash(material))


def _finalize_hashed(
    model: type[_HashedModel],
    values: dict[str, object],
    prefix: str,
    namespace: UUID,
) -> _HashedModel:
    provisional_values: dict[str, Any] = {
        **values,
        f"{prefix}_id": UUID(int=0),
        f"{prefix}_hash": "0" * 64,
    }
    provisional = model.model_construct(**provisional_values)
    value_hash = domain_model_hash(
        cast(DomainModel, provisional),
        exclude={f"{prefix}_id", f"{prefix}_hash"},
    )
    return model.model_validate(
        {
            **values,
            f"{prefix}_id": uuid5(namespace, value_hash),
            f"{prefix}_hash": value_hash,
        }
    )
