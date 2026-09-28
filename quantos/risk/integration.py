"""M3-04 accounting/valuation integration and deterministic core risk engine."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal, Protocol, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.enums import RiskDecisionType
from quantos.core.models import OrderIntent, PortfolioSnapshot, RiskDecision
from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import SemanticVersion, Sha256Hex
from quantos.core.types import NonEmptyStr, NonNegativeDecimal, UtcDateTime
from quantos.portfolio import (
    PortfolioAccountingState,
    PortfolioMarketContext,
    PortfolioValuation,
)
from quantos.portfolio.models import portfolio_semantic_hash
from quantos.risk.enums import KillSwitch, RiskPolicyStatus, RiskReasonCode
from quantos.risk.foundation_artifacts import m3_testing_policy
from quantos.risk.models import (
    ApprovedMarketContext,
    NormalizedOrderIntent,
    RiskContext,
    RiskModificationProposal,
    RiskPolicy,
    RiskPolicyConstraints,
    RiskRuleIdentity,
    RiskTraceability,
    deterministic_decision_id,
    deterministic_hash,
    domain_model_hash,
)
from quantos.risk.normalization import IntentNormalizationService

ZERO = Decimal("0")
POLICY_NAMESPACE = UUID("c14c3a8b-b273-50a0-adc6-425117ea63fc")
OPERATIONAL_NAMESPACE = UUID("93b26d1d-7563-50bb-abba-4b6228659b10")
CONTEXT_NAMESPACE = UUID("28a25908-6bc0-5fe6-882c-3537b2efb014")
EVALUATION_NAMESPACE = UUID("f0d62ba1-0b59-5844-af23-e5a29fb9d530")
AUDIT_NAMESPACE = UUID("65a747c2-738f-5ac4-83b7-33e840140671")

_HashedModel = TypeVar("_HashedModel", bound=DomainModel)


class RiskIntegrationErrorCode(StrEnum):
    MISSING_MARK = "MISSING_MARK"
    INVALID_EQUITY_FOR_TARGET_PERCENT = "INVALID_EQUITY_FOR_TARGET_PERCENT"
    RISK_CONTEXT_IDENTITY_MISMATCH = "RISK_CONTEXT_IDENTITY_MISMATCH"
    POLICY_AUTHORITY_MISMATCH = "POLICY_AUTHORITY_MISMATCH"
    AMBIGUOUS_INSTRUMENT_IDENTITY = "AMBIGUOUS_INSTRUMENT_IDENTITY"
    EVALUATION_TIME_BEFORE_INTENT = "EVALUATION_TIME_BEFORE_INTENT"
    STALE_POLICY_UNSPECIFIED = "STALE_POLICY_UNSPECIFIED"


RiskReason = RiskReasonCode | RiskIntegrationErrorCode


class RiskContextBuildError(ValueError):
    def __init__(self, code: RiskIntegrationErrorCode, safe_message: str) -> None:
        self.code = code
        self.safe_message = safe_message
        super().__init__(f"{code.value}: {safe_message}")


class IntentStalenessStatus(StrEnum):
    FRESH = "fresh"
    STALE = "stale"
    POLICY_UNSPECIFIED = "policy_unspecified"


class IntegratedRiskPolicy(DomainModel):
    policy_id: UUID
    version: SemanticVersion
    name: NonEmptyStr
    status: RiskPolicyStatus
    foundation_policy: RiskPolicy
    rule_registry: tuple[RiskRuleIdentity, ...] = Field(min_length=1)
    max_intent_age_seconds: NonNegativeDecimal | None
    estimated_commission: NonNegativeDecimal
    cost_assumption_authority: Literal["SYNTHETIC_TEST_ONLY"]
    created_at: UtcDateTime
    policy_hash: Sha256Hex

    @classmethod
    def create_testing(
        cls,
        *,
        version: str,
        name: str,
        rule_registry: tuple[RiskRuleIdentity, ...],
        created_at: datetime,
        estimated_commission: Decimal = ZERO,
        max_intent_age_seconds: Decimal | None = None,
    ) -> IntegratedRiskPolicy:
        return _finalize_hashed(
            cls,
            {
                "version": version,
                "name": name,
                "status": RiskPolicyStatus.TESTING,
                "foundation_policy": m3_testing_policy(),
                "rule_registry": rule_registry,
                "max_intent_age_seconds": max_intent_age_seconds,
                "estimated_commission": estimated_commission,
                "cost_assumption_authority": "SYNTHETIC_TEST_ONLY",
                "created_at": created_at,
            },
            "policy",
            POLICY_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_policy(self) -> Self:
        identities = tuple(
            (item.rule_id, item.rule_version) for item in self.rule_registry
        )
        expected = _model_hash(self, {"policy_id", "policy_hash"})
        if len(set(identities)) != len(identities):
            raise ValueError("integrated risk rule identities must be unique")
        if self.foundation_policy != m3_testing_policy():
            raise ValueError("M3-01 foundation policy authority differs")
        if self.policy_hash != expected or self.policy_id != uuid5(
            POLICY_NAMESPACE, expected
        ):
            raise ValueError("integrated risk policy identity differs")
        return self


class RiskOperationalState(DomainModel):
    operational_state_id: UUID
    active_kill_switches: tuple[KillSwitch, ...]
    duplicate_business_intent_ids: tuple[UUID, ...]
    operational_state_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        active_kill_switches: tuple[KillSwitch, ...] = (),
        duplicate_business_intent_ids: tuple[UUID, ...] = (),
    ) -> RiskOperationalState:
        return _finalize_hashed(
            cls,
            {
                "active_kill_switches": tuple(
                    sorted(set(active_kill_switches), key=lambda item: item.value)
                ),
                "duplicate_business_intent_ids": tuple(
                    sorted(set(duplicate_business_intent_ids), key=str)
                ),
            },
            "operational_state",
            OPERATIONAL_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_operational_state(self) -> Self:
        expected = _model_hash(self, {"operational_state_id", "operational_state_hash"})
        if self.operational_state_hash != expected or self.operational_state_id != (
            uuid5(OPERATIONAL_NAMESPACE, expected)
        ):
            raise ValueError("risk operational state identity differs")
        return self


class ProjectedPortfolioRiskFacts(DomainModel):
    symbol: NonEmptyStr
    current_quantity: Decimal
    target_quantity: Decimal
    quantity_delta: Decimal
    approved_mark: Decimal
    estimated_commission: NonNegativeDecimal
    current_cash: Decimal
    projected_cash_delta: Decimal
    projected_cash: Decimal
    current_market_value: Decimal
    projected_market_value: Decimal
    current_weight: Decimal | None
    projected_weight: Decimal | None
    projected_equity: Decimal
    projected_gross_exposure: Decimal
    projected_net_exposure: Decimal


class IntegratedRiskIdentity(DomainModel):
    order_intent_id: UUID
    correlation_id: UUID
    accounting_state_hash: Sha256Hex
    accounting_snapshot_hash: Sha256Hex
    portfolio_snapshot_hash: Sha256Hex
    portfolio_valuation_hash: Sha256Hex
    market_context_hash: Sha256Hex
    risk_policy_hash: Sha256Hex
    operational_state_hash: Sha256Hex
    normalized_intent_hash: Sha256Hex
    evaluation_timestamp: UtcDateTime
    idempotency_key: Sha256Hex
    business_identity_key: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        intent: OrderIntent,
        traceability: RiskTraceability,
        accounting_state_hash: str,
        accounting_snapshot_hash: str,
        portfolio_snapshot_hash: str,
        portfolio_valuation_hash: str,
        market_context_hash: str,
        risk_policy_hash: str,
        operational_state_hash: str,
        normalized_intent_hash: str,
        evaluation_timestamp: datetime,
    ) -> IntegratedRiskIdentity:
        material: dict[str, object] = {
            "order_intent_id": intent.order_intent_id,
            "correlation_id": traceability.correlation_id,
            "accounting_state_hash": accounting_state_hash,
            "accounting_snapshot_hash": accounting_snapshot_hash,
            "portfolio_snapshot_hash": portfolio_snapshot_hash,
            "portfolio_valuation_hash": portfolio_valuation_hash,
            "market_context_hash": market_context_hash,
            "risk_policy_hash": risk_policy_hash,
            "operational_state_hash": operational_state_hash,
            "normalized_intent_hash": normalized_intent_hash,
            "evaluation_timestamp": evaluation_timestamp,
        }
        business_key = deterministic_hash(
            {
                "order_intent_id": str(intent.order_intent_id),
                "correlation_id": str(traceability.correlation_id),
            }
        )
        provisional = cls.model_construct(
            **cast(dict[str, Any], material),
            idempotency_key="0" * 64,
            business_identity_key=business_key,
        )
        json_material = provisional.model_dump(
            mode="json", exclude={"idempotency_key", "business_identity_key"}
        )
        return cls.model_validate(
            {
                **material,
                "idempotency_key": deterministic_hash(json_material),
                "business_identity_key": business_key,
            }
        )

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        material = self.model_dump(
            mode="json", exclude={"idempotency_key", "business_identity_key"}
        )
        business = {
            "order_intent_id": str(self.order_intent_id),
            "correlation_id": str(self.correlation_id),
        }
        if self.idempotency_key != deterministic_hash(
            material
        ) or self.business_identity_key != deterministic_hash(business):
            raise ValueError("integrated risk idempotency identity differs")
        return self


class IntegratedRiskContext(DomainModel):
    context_id: UUID
    foundation_context: RiskContext
    accounting_state_hash: Sha256Hex
    accounting_snapshot_hash: Sha256Hex
    portfolio_snapshot_hash: Sha256Hex
    portfolio_valuation_hash: Sha256Hex
    market_context_hash: Sha256Hex
    normalized_intent_hash: Sha256Hex
    policy: IntegratedRiskPolicy
    operational_state: RiskOperationalState
    projected_facts: ProjectedPortfolioRiskFacts
    staleness_status: IntentStalenessStatus
    evaluation_timestamp: UtcDateTime
    traceability: RiskTraceability
    identity: IntegratedRiskIdentity
    context_hash: Sha256Hex

    @property
    def order_intent(self) -> OrderIntent:
        return self.foundation_context.order_intent

    @property
    def normalized_intent(self) -> NormalizedOrderIntent:
        return self.foundation_context.normalized_intent

    @property
    def policy_constraints(self) -> RiskPolicyConstraints:
        return self.policy.foundation_policy.constraints

    @model_validator(mode="after")
    def validate_context(self) -> Self:
        expected = _model_hash(self, {"context_id", "context_hash"})
        identity = self.identity
        if (
            identity.accounting_state_hash != self.accounting_state_hash
            or identity.accounting_snapshot_hash != self.accounting_snapshot_hash
            or identity.portfolio_snapshot_hash != self.portfolio_snapshot_hash
            or identity.portfolio_valuation_hash != self.portfolio_valuation_hash
            or identity.market_context_hash != self.market_context_hash
            or identity.risk_policy_hash != self.policy.policy_hash
            or identity.operational_state_hash
            != self.operational_state.operational_state_hash
            or identity.normalized_intent_hash != self.normalized_intent_hash
            or identity.evaluation_timestamp != self.evaluation_timestamp
            or identity.correlation_id != self.traceability.correlation_id
        ):
            raise ValueError("integrated risk context authority differs")
        if self.context_hash != expected or self.context_id != uuid5(
            CONTEXT_NAMESPACE, expected
        ):
            raise ValueError("integrated risk context identity differs")
        return self


class RiskContextBuilder:
    """Compose supplied accounting, valuation, market, policy, and ops facts."""

    def build(
        self,
        *,
        intent: OrderIntent,
        accounting_state: PortfolioAccountingState,
        valuation: PortfolioValuation,
        market_context: PortfolioMarketContext,
        policy: IntegratedRiskPolicy,
        operational_state: RiskOperationalState,
        evaluation_timestamp: datetime,
        traceability: RiskTraceability,
    ) -> IntegratedRiskContext:
        self._validate_policy(policy)
        if evaluation_timestamp < intent.created_at:
            self._fail(
                RiskIntegrationErrorCode.EVALUATION_TIME_BEFORE_INTENT,
                "Evaluation timestamp precedes the OrderIntent timestamp.",
            )
        if accounting_state.portfolio_id != valuation.portfolio_id:
            self._mismatch("Accounting and valuation portfolio identities differ.")
        source_snapshot = accounting_state.to_portfolio_snapshot()
        accounting_snapshot_hash = _source_snapshot_hash(source_snapshot)
        if valuation.source_snapshot_hash != accounting_snapshot_hash:
            self._mismatch(
                "Valuation does not reference the supplied accounting state."
            )
        if valuation.market_context_hash != market_context.context_hash:
            self._mismatch("Valuation and supplied market-context identities differ.")
        if valuation.cash.total_cash != accounting_state.cash:
            self._mismatch("Valuation and accounting cash facts differ.")

        marks = tuple(
            item for item in market_context.marks if item.symbol == intent.symbol
        )
        if not marks:
            self._fail(
                RiskIntegrationErrorCode.MISSING_MARK,
                "No approved mark exists for the OrderIntent symbol.",
            )
        if len(marks) != 1:
            self._fail(
                RiskIntegrationErrorCode.AMBIGUOUS_INSTRUMENT_IDENTITY,
                "OrderIntent symbol maps to multiple instrument identities.",
            )
        mark = marks[0]
        if mark.timestamp > evaluation_timestamp:
            self._mismatch("Approved mark timestamp is in the future.")
        approved = ApprovedMarketContext.create(
            symbol=mark.symbol,
            as_of=mark.timestamp,
            reference_price=mark.price,
            source_identity=f"m3-02:{mark.mark_hash}",
        )
        risk_snapshot = valuation.to_portfolio_snapshot()
        try:
            normalized = IntentNormalizationService().normalize(
                intent=intent,
                portfolio=risk_snapshot,
                market_context=approved,
            )
        except ValueError as error:
            if intent.target_percent is not None and valuation.equity <= ZERO:
                self._fail(
                    RiskIntegrationErrorCode.INVALID_EQUITY_FOR_TARGET_PERCENT,
                    "TARGET_PERCENT requires strictly positive portfolio equity.",
                )
            raise RiskContextBuildError(
                RiskIntegrationErrorCode.RISK_CONTEXT_IDENTITY_MISMATCH,
                "Intent normalization failed against supplied authority.",
            ) from error
        if intent.target_percent is not None and valuation.equity <= ZERO:
            self._fail(
                RiskIntegrationErrorCode.INVALID_EQUITY_FOR_TARGET_PERCENT,
                "TARGET_PERCENT requires strictly positive portfolio equity.",
            )
        accounting_quantity = _accounting_quantity(accounting_state, intent.symbol)
        if normalized.current_quantity != accounting_quantity:
            self._mismatch("Normalized current quantity differs from accounting state.")

        projected = _projected_facts(
            normalized=normalized,
            valuation=valuation,
            accounting_state=accounting_state,
            estimated_commission=policy.estimated_commission,
        )
        staleness = _staleness_status(
            intent=intent,
            evaluation_timestamp=evaluation_timestamp,
            max_age=policy.max_intent_age_seconds,
        )
        foundation = RiskContext.create(
            order_intent=intent,
            normalized_intent=normalized,
            portfolio_snapshot=risk_snapshot,
            market_context=approved,
            policy=policy.foundation_policy,
            evaluation_timestamp=evaluation_timestamp,
            traceability=traceability,
        )
        normalized_hash = domain_model_hash(normalized)
        snapshot_hash = domain_model_hash(risk_snapshot)
        identity = IntegratedRiskIdentity.create(
            intent=intent,
            traceability=traceability,
            accounting_state_hash=accounting_state.state_hash,
            accounting_snapshot_hash=accounting_snapshot_hash,
            portfolio_snapshot_hash=snapshot_hash,
            portfolio_valuation_hash=valuation.valuation_hash,
            market_context_hash=market_context.context_hash,
            risk_policy_hash=policy.policy_hash,
            operational_state_hash=operational_state.operational_state_hash,
            normalized_intent_hash=normalized_hash,
            evaluation_timestamp=evaluation_timestamp,
        )
        return _finalize_hashed(
            IntegratedRiskContext,
            {
                "foundation_context": foundation,
                "accounting_state_hash": accounting_state.state_hash,
                "accounting_snapshot_hash": accounting_snapshot_hash,
                "portfolio_snapshot_hash": snapshot_hash,
                "portfolio_valuation_hash": valuation.valuation_hash,
                "market_context_hash": market_context.context_hash,
                "normalized_intent_hash": normalized_hash,
                "policy": policy,
                "operational_state": operational_state,
                "projected_facts": projected,
                "staleness_status": staleness,
                "evaluation_timestamp": evaluation_timestamp,
                "traceability": traceability,
                "identity": identity,
            },
            "context",
            CONTEXT_NAMESPACE,
        )

    @staticmethod
    def _validate_policy(policy: IntegratedRiskPolicy) -> None:
        try:
            IntegratedRiskPolicy.model_validate(policy.model_dump())
        except ValueError as error:
            raise RiskContextBuildError(
                RiskIntegrationErrorCode.POLICY_AUTHORITY_MISMATCH,
                "Integrated RiskPolicy failed authority validation.",
            ) from error

    @staticmethod
    def _fail(code: RiskIntegrationErrorCode, message: str) -> None:
        raise RiskContextBuildError(code, message)

    def _mismatch(self, message: str) -> None:
        self._fail(RiskIntegrationErrorCode.RISK_CONTEXT_IDENTITY_MISMATCH, message)


class CoreRiskRuleResult(DomainModel):
    rule: RiskRuleIdentity
    outcome: RiskDecisionType
    reason_code: RiskReason
    safe_reason: NonEmptyStr
    modification: RiskModificationProposal | None = None
    exception_type: NonEmptyStr | None = None
    sanitized_error_fingerprint: Sha256Hex | None = None

    @model_validator(mode="after")
    def validate_result(self) -> Self:
        if (self.outcome is RiskDecisionType.MODIFY) != (self.modification is not None):
            raise ValueError("only MODIFY results may contain a modification")
        exception = self.reason_code is RiskReasonCode.RULE_EXCEPTION
        if exception != (
            self.exception_type is not None
            and self.sanitized_error_fingerprint is not None
        ):
            raise ValueError("rule exception requires sanitized typed evidence")
        return self


class CoreRiskRule(ABC):
    @property
    @abstractmethod
    def identity(self) -> RiskRuleIdentity: ...

    @abstractmethod
    def evaluate(self, context: IntegratedRiskContext) -> CoreRiskRuleResult: ...

    def _pass(
        self,
        reason: str,
        code: RiskReason = RiskReasonCode.PASS,
    ) -> CoreRiskRuleResult:
        return CoreRiskRuleResult(
            rule=self.identity,
            outcome=RiskDecisionType.PASS,
            reason_code=code,
            safe_reason=reason,
        )

    def _reject(self, code: RiskReason, reason: str) -> CoreRiskRuleResult:
        return CoreRiskRuleResult(
            rule=self.identity,
            outcome=RiskDecisionType.REJECT,
            reason_code=code,
            safe_reason=reason,
        )


def _rule_identity(rule_id: str, name: str, category: str) -> RiskRuleIdentity:
    from quantos.risk.enums import RiskRuleCategory

    return RiskRuleIdentity(
        rule_id=rule_id,
        rule_version="2.0.0",
        name=name,
        category=RiskRuleCategory(category),
    )


class IntegratedIntentStructuralValidityRule(CoreRiskRule):
    _identity = _rule_identity(
        "intent_structural_validity", "Intent Structural Validity", "order"
    )

    @property
    def identity(self) -> RiskRuleIdentity:
        return self._identity

    def evaluate(self, context: IntegratedRiskContext) -> CoreRiskRuleResult:
        if (
            context.normalized_intent_hash
            != domain_model_hash(context.normalized_intent)
            or context.projected_facts.symbol != context.order_intent.symbol
        ):
            return self._reject(
                RiskReasonCode.INVALID_INTENT,
                "Normalized or projected intent authority differs.",
            )
        return self._pass("Intent and projected facts are structurally valid.")


class IntegratedCurrentPolicyLongOnlyRule(CoreRiskRule):
    _identity = _rule_identity(
        "current_policy_long_only",
        "Current Policy Long Only",
        "position_exposure",
    )

    @property
    def identity(self) -> RiskRuleIdentity:
        return self._identity

    def evaluate(self, context: IntegratedRiskContext) -> CoreRiskRuleResult:
        constraints = context.policy_constraints
        if (
            constraints.long_only or constraints.no_short
        ) and context.projected_facts.target_quantity < ZERO:
            return self._reject(
                RiskReasonCode.SHORT_NOT_ALLOWED,
                "Current policy does not permit a negative target position.",
            )
        return self._pass("Target position satisfies current long-only policy.")


class IntegratedCurrentPolicyNoLeverageRule(CoreRiskRule):
    _identity = _rule_identity(
        "current_policy_no_leverage",
        "Current Policy No Leverage",
        "capital",
    )

    @property
    def identity(self) -> RiskRuleIdentity:
        return self._identity

    def evaluate(self, context: IntegratedRiskContext) -> CoreRiskRuleResult:
        facts = context.projected_facts
        constraints = context.policy_constraints
        if not (constraints.cash_only or constraints.no_leverage):
            return self._pass("Current policy does not request a cash-only check.")
        if facts.quantity_delta > ZERO and facts.projected_cash < ZERO:
            return self._reject(
                RiskReasonCode.CASH_INSUFFICIENT,
                "Projected cash including explicit estimated commission is negative.",
            )
        return self._pass("Projected cash satisfies current cash-only policy.")


class IntegratedKillSwitchRule(CoreRiskRule):
    _identity = _rule_identity("kill_switch", "Kill Switch", "operational")

    @property
    def identity(self) -> RiskRuleIdentity:
        return self._identity

    def evaluate(self, context: IntegratedRiskContext) -> CoreRiskRuleResult:
        if KillSwitch.STOP_NEW_ORDERS in (
            context.operational_state.active_kill_switches
        ):
            return self._reject(
                RiskReasonCode.KILL_SWITCH_ACTIVE,
                "STOP_NEW_ORDERS makes every new OrderIntent non-executable.",
            )
        return self._pass("STOP_NEW_ORDERS is not active.")


class IntegratedDuplicateIntentRule(CoreRiskRule):
    _identity = _rule_identity("duplicate_intent", "Duplicate Intent", "order")

    @property
    def identity(self) -> RiskRuleIdentity:
        return self._identity

    def evaluate(self, context: IntegratedRiskContext) -> CoreRiskRuleResult:
        if context.order_intent.order_intent_id in (
            context.operational_state.duplicate_business_intent_ids
        ):
            return self._reject(
                RiskReasonCode.DUPLICATE_INTENT,
                "Operational authority marks this as a duplicate business intent.",
            )
        return self._pass(
            "No duplicate business intent exists; technical repeats use cache."
        )


class IntegratedStaleIntentRule(CoreRiskRule):
    _identity = _rule_identity("stale_intent", "Stale Intent", "order")

    @property
    def identity(self) -> RiskRuleIdentity:
        return self._identity

    def evaluate(self, context: IntegratedRiskContext) -> CoreRiskRuleResult:
        if context.staleness_status is IntentStalenessStatus.STALE:
            return self._reject(
                RiskReasonCode.STALE_INTENT,
                "Intent exceeds the explicit TESTING policy age threshold.",
            )
        if context.staleness_status is IntentStalenessStatus.POLICY_UNSPECIFIED:
            return self._pass(
                "No staleness threshold is configured; no hidden default is used.",
                RiskIntegrationErrorCode.STALE_POLICY_UNSPECIFIED,
            )
        return self._pass("Intent is fresh under the explicit TESTING policy.")


def integrated_initial_rules() -> tuple[CoreRiskRule, ...]:
    return (
        IntegratedIntentStructuralValidityRule(),
        IntegratedCurrentPolicyLongOnlyRule(),
        IntegratedCurrentPolicyNoLeverageRule(),
        IntegratedKillSwitchRule(),
        IntegratedDuplicateIntentRule(),
        IntegratedStaleIntentRule(),
    )


class CoreRiskEvaluation(DomainModel):
    evaluation_id: UUID
    order_intent_id: UUID
    context_id: UUID
    context_hash: Sha256Hex
    idempotency_key: Sha256Hex
    accounting_state_hash: Sha256Hex
    portfolio_snapshot_hash: Sha256Hex
    portfolio_valuation_hash: Sha256Hex
    market_context_hash: Sha256Hex
    policy_id: UUID
    policy_version: SemanticVersion
    policy_hash: Sha256Hex
    operational_state_hash: Sha256Hex
    ordered_rule_results: tuple[CoreRiskRuleResult, ...] = Field(min_length=1)
    final_decision: RiskDecision
    evaluation_timestamp: UtcDateTime
    evaluation_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        context: IntegratedRiskContext,
        ordered_rule_results: tuple[CoreRiskRuleResult, ...],
        final_decision: RiskDecision,
    ) -> CoreRiskEvaluation:
        return _finalize_hashed(
            cls,
            {
                "order_intent_id": context.order_intent.order_intent_id,
                "context_id": context.context_id,
                "context_hash": context.context_hash,
                "idempotency_key": context.identity.idempotency_key,
                "accounting_state_hash": context.accounting_state_hash,
                "portfolio_snapshot_hash": context.portfolio_snapshot_hash,
                "portfolio_valuation_hash": context.portfolio_valuation_hash,
                "market_context_hash": context.market_context_hash,
                "policy_id": context.policy.policy_id,
                "policy_version": context.policy.version,
                "policy_hash": context.policy.policy_hash,
                "operational_state_hash": (
                    context.operational_state.operational_state_hash
                ),
                "ordered_rule_results": ordered_rule_results,
                "final_decision": final_decision,
                "evaluation_timestamp": context.evaluation_timestamp,
            },
            "evaluation",
            EVALUATION_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_evaluation(self) -> Self:
        expected = _model_hash(self, {"evaluation_id", "evaluation_hash"})
        if (
            self.final_decision.order_intent_id != self.order_intent_id
            or self.final_decision.timestamp != self.evaluation_timestamp
            or self.evaluation_hash != expected
            or self.evaluation_id != uuid5(EVALUATION_NAMESPACE, expected)
        ):
            raise ValueError("core risk evaluation identity differs")
        return self


class CoreRiskAuditRecord(DomainModel):
    audit_id: UUID
    correlation_id: UUID
    evaluation_id: UUID
    evaluation_hash: Sha256Hex
    order_intent_id: UUID
    normalized_intent_hash: Sha256Hex
    accounting_state_hash: Sha256Hex
    portfolio_snapshot_hash: Sha256Hex
    portfolio_valuation_hash: Sha256Hex
    market_context_hash: Sha256Hex
    policy_id: UUID
    policy_version: SemanticVersion
    policy_hash: Sha256Hex
    operational_state_hash: Sha256Hex
    ordered_rule_identities: tuple[NonEmptyStr, ...]
    ordered_outcomes: tuple[RiskDecisionType, ...]
    reason_codes: tuple[str, ...]
    final_outcome: RiskDecisionType
    final_risk_decision_id: UUID
    evaluation_timestamp: UtcDateTime
    audit_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        context: IntegratedRiskContext,
        evaluation: CoreRiskEvaluation,
    ) -> CoreRiskAuditRecord:
        if evaluation.context_hash != context.context_hash:
            raise ValueError("audit context and evaluation identities differ")
        return _finalize_hashed(
            cls,
            {
                "correlation_id": context.traceability.correlation_id,
                "evaluation_id": evaluation.evaluation_id,
                "evaluation_hash": evaluation.evaluation_hash,
                "order_intent_id": evaluation.order_intent_id,
                "normalized_intent_hash": context.normalized_intent_hash,
                "accounting_state_hash": context.accounting_state_hash,
                "portfolio_snapshot_hash": context.portfolio_snapshot_hash,
                "portfolio_valuation_hash": context.portfolio_valuation_hash,
                "market_context_hash": context.market_context_hash,
                "policy_id": evaluation.policy_id,
                "policy_version": evaluation.policy_version,
                "policy_hash": evaluation.policy_hash,
                "operational_state_hash": evaluation.operational_state_hash,
                "ordered_rule_identities": tuple(
                    item.rule.rule_id for item in evaluation.ordered_rule_results
                ),
                "ordered_outcomes": tuple(
                    item.outcome for item in evaluation.ordered_rule_results
                ),
                "reason_codes": tuple(
                    item.reason_code.value for item in evaluation.ordered_rule_results
                ),
                "final_outcome": evaluation.final_decision.decision,
                "final_risk_decision_id": (evaluation.final_decision.risk_decision_id),
                "evaluation_timestamp": evaluation.evaluation_timestamp,
            },
            "audit",
            AUDIT_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_audit(self) -> Self:
        expected = _model_hash(self, {"audit_id", "audit_hash"})
        if not (
            len(self.ordered_rule_identities)
            == len(self.ordered_outcomes)
            == len(self.reason_codes)
        ):
            raise ValueError("core risk audit ordered facts differ")
        if self.audit_hash != expected or self.audit_id != uuid5(
            AUDIT_NAMESPACE, expected
        ):
            raise ValueError("core risk audit identity differs")
        return self


class CoreRiskEngine:
    """Deterministic pre-trade evaluation; never hands off to execution."""

    def __init__(self, rules: tuple[CoreRiskRule, ...]) -> None:
        identities = tuple(
            (item.identity.rule_id, item.identity.rule_version) for item in rules
        )
        if len(set(identities)) != len(identities):
            raise ValueError("core risk rules must have unique identities")
        self._rules = {
            (item.identity.rule_id, item.identity.rule_version): item for item in rules
        }
        self._evaluations: dict[str, CoreRiskEvaluation] = {}
        self._business_contexts: dict[str, str] = {}

    @property
    def evaluation_count(self) -> int:
        return len(self._evaluations)

    def evaluate(self, context: IntegratedRiskContext) -> CoreRiskEvaluation:
        cached = self._evaluations.get(context.identity.idempotency_key)
        if cached is not None:
            if cached.context_hash == context.context_hash:
                return cached
            return self._authority_reject(
                context,
                RiskReasonCode.IDEMPOTENCY_CONFLICT,
                "Idempotency identity was reused with a different context.",
            )
        prior_context = self._business_contexts.get(
            context.identity.business_identity_key
        )
        if prior_context is not None and prior_context != context.context_hash:
            result = self._authority_reject(
                context,
                RiskReasonCode.IDEMPOTENCY_CONFLICT,
                "Business intent identity was reused with changed authority.",
            )
            self._evaluations[context.identity.idempotency_key] = result
            return result
        authority = self._authority_error(context)
        if authority is not None:
            result = self._authority_reject(
                context,
                RiskIntegrationErrorCode.POLICY_AUTHORITY_MISMATCH,
                authority,
            )
        else:
            results = tuple(
                self._evaluate_rule(
                    self._rules[(item.rule_id, item.rule_version)], context
                )
                for item in context.policy.rule_registry
            )
            outcome, reason, proposal = aggregate_core_rule_results(results)
            decision = _decision(context, outcome, reason, proposal)
            result = CoreRiskEvaluation.create(
                context=context,
                ordered_rule_results=results,
                final_decision=decision,
            )
        self._evaluations[context.identity.idempotency_key] = result
        self._business_contexts[context.identity.business_identity_key] = (
            context.context_hash
        )
        return result

    def _authority_error(self, context: IntegratedRiskContext) -> str | None:
        policy = context.policy
        if policy.status is not RiskPolicyStatus.TESTING:
            return "M3-04 accepts TESTING integrated policy only."
        expected = tuple(
            (item.rule_id, item.rule_version) for item in policy.rule_registry
        )
        if any(identity not in self._rules for identity in expected):
            return "Integrated RiskPolicy references an unavailable rule."
        if any(
            self._rules[identity].identity != item
            for identity, item in zip(expected, policy.rule_registry, strict=True)
        ):
            return "Integrated RiskPolicy rule metadata differs."
        return None

    @staticmethod
    def _evaluate_rule(
        rule: CoreRiskRule, context: IntegratedRiskContext
    ) -> CoreRiskRuleResult:
        try:
            result = rule.evaluate(context)
        except Exception as error:
            return CoreRiskRuleResult(
                rule=rule.identity,
                outcome=RiskDecisionType.REJECT,
                reason_code=RiskReasonCode.RULE_EXCEPTION,
                safe_reason="Risk rule raised an exception; evaluation failed safe.",
                exception_type=type(error).__name__,
                sanitized_error_fingerprint=deterministic_hash(
                    {
                        "rule_id": rule.identity.rule_id,
                        "rule_version": rule.identity.rule_version,
                        "exception_type": type(error).__name__,
                    }
                ),
            )
        if result.rule != rule.identity:
            return CoreRiskRuleResult(
                rule=rule.identity,
                outcome=RiskDecisionType.REJECT,
                reason_code=RiskReasonCode.RULE_EXCEPTION,
                safe_reason="Risk rule identity mismatch; evaluation failed safe.",
                exception_type="RuleIdentityMismatch",
                sanitized_error_fingerprint=deterministic_hash(
                    {
                        "rule_id": rule.identity.rule_id,
                        "exception_type": "RuleIdentityMismatch",
                    }
                ),
            )
        return result

    @staticmethod
    def _authority_reject(
        context: IntegratedRiskContext, code: RiskReason, reason: str
    ) -> CoreRiskEvaluation:
        identity = _rule_identity(
            "risk_engine_authority_gate", "Risk Engine Authority Gate", "operational"
        )
        result = CoreRiskRuleResult(
            rule=identity,
            outcome=RiskDecisionType.REJECT,
            reason_code=code,
            safe_reason=reason,
        )
        return CoreRiskEvaluation.create(
            context=context,
            ordered_rule_results=(result,),
            final_decision=_decision(context, RiskDecisionType.REJECT, code, None),
        )


def aggregate_core_rule_results(
    results: tuple[CoreRiskRuleResult, ...],
) -> tuple[RiskDecisionType, RiskReason, RiskModificationProposal | None]:
    if not results:
        raise ValueError("core risk aggregation requires rule results")
    rejects = tuple(item for item in results if item.outcome is RiskDecisionType.REJECT)
    if rejects:
        return RiskDecisionType.REJECT, rejects[0].reason_code, None
    modifications = tuple(
        cast(RiskModificationProposal, item.modification)
        for item in results
        if item.outcome is RiskDecisionType.MODIFY
    )
    if not modifications:
        return RiskDecisionType.PASS, RiskReasonCode.PASS, None
    merged: dict[str, object] = {}
    for proposal in modifications:
        for field, value in proposal.model_dump().items():
            if value is None:
                continue
            if field in merged and merged[field] != value:
                return (
                    RiskDecisionType.REJECT,
                    RiskReasonCode.MODIFICATION_CONFLICT,
                    None,
                )
            merged[field] = value
    return (
        RiskDecisionType.MODIFY,
        RiskReasonCode.MODIFY,
        RiskModificationProposal.model_validate(merged),
    )


class RiskAuditBundle(DomainModel):
    evaluation: CoreRiskEvaluation
    audit_record: CoreRiskAuditRecord

    @model_validator(mode="after")
    def validate_bundle(self) -> Self:
        if (
            self.audit_record.evaluation_id != self.evaluation.evaluation_id
            or self.audit_record.evaluation_hash != self.evaluation.evaluation_hash
        ):
            raise ValueError("risk audit persistence bundle identities differ")
        return self


class RiskAuditBundleRepository(Protocol):
    def persist(self, bundle: RiskAuditBundle) -> RiskAuditBundle: ...


class InMemoryRiskAuditBundleRepository:
    """Contract fake only; this is not a persistent audit ledger."""

    def __init__(self) -> None:
        self._bundles: dict[UUID, RiskAuditBundle] = {}

    def persist(self, bundle: RiskAuditBundle) -> RiskAuditBundle:
        existing = self._bundles.get(bundle.evaluation.evaluation_id)
        if existing is not None and existing != bundle:
            raise ValueError("risk audit bundle identity conflict")
        self._bundles[bundle.evaluation.evaluation_id] = bundle
        return bundle

    def get(self, evaluation_id: UUID) -> RiskAuditBundle | None:
        return self._bundles.get(evaluation_id)


def _decision(
    context: IntegratedRiskContext,
    outcome: RiskDecisionType,
    reason: RiskReason,
    proposal: RiskModificationProposal | None,
) -> RiskDecision:
    material = {
        "idempotency_key": context.identity.idempotency_key,
        "outcome": outcome.value,
        "reason_code": reason.value,
        "modification": None if proposal is None else proposal.model_dump(mode="json"),
    }
    return RiskDecision(
        risk_decision_id=deterministic_decision_id(material),
        order_intent_id=context.order_intent.order_intent_id,
        decision=outcome,
        timestamp=context.evaluation_timestamp,
        reason=reason.value,
        **({} if proposal is None else proposal.model_dump()),
    )


def _accounting_quantity(state: PortfolioAccountingState, symbol: str) -> Decimal:
    matches = tuple(
        item.position.quantity
        for item in state.positions
        if item.instrument.symbol == symbol
    )
    if len(matches) > 1:
        raise RiskContextBuildError(
            RiskIntegrationErrorCode.AMBIGUOUS_INSTRUMENT_IDENTITY,
            "Accounting state contains multiple instrument identities for symbol.",
        )
    return matches[0] if matches else ZERO


def _projected_facts(
    *,
    normalized: NormalizedOrderIntent,
    valuation: PortfolioValuation,
    accounting_state: PortfolioAccountingState,
    estimated_commission: Decimal,
) -> ProjectedPortfolioRiskFacts:
    if normalized.desired_quantity is None:
        raise RiskContextBuildError(
            RiskIntegrationErrorCode.RISK_CONTEXT_IDENTITY_MISMATCH,
            "Normalized intent lacks a deterministic target quantity.",
        )
    delta = normalized.delta_quantity
    commission = estimated_commission if delta != ZERO else ZERO
    notional = abs(delta) * normalized.reference_price
    cash_delta = -notional - commission if delta > ZERO else notional - commission
    if delta == ZERO:
        cash_delta = ZERO
    projected_cash = accounting_state.cash + cash_delta
    matching = tuple(
        item for item in valuation.positions if item.symbol == normalized.symbol
    )
    if len(matching) > 1:
        raise RiskContextBuildError(
            RiskIntegrationErrorCode.AMBIGUOUS_INSTRUMENT_IDENTITY,
            "Valuation contains multiple identities for OrderIntent symbol.",
        )
    current_market = (
        matching[0].market_value
        if matching
        else normalized.current_quantity * normalized.reference_price
    )
    current_weight = matching[0].signed_weight if matching else ZERO
    projected_market = normalized.desired_quantity * normalized.reference_price
    projected_net = valuation.net_exposure - current_market + projected_market
    projected_gross = (
        valuation.gross_exposure - abs(current_market) + abs(projected_market)
    )
    projected_equity = projected_cash + projected_net
    projected_weight = (
        None if projected_equity == ZERO else projected_market / projected_equity
    )
    return ProjectedPortfolioRiskFacts(
        symbol=normalized.symbol,
        current_quantity=normalized.current_quantity,
        target_quantity=normalized.desired_quantity,
        quantity_delta=delta,
        approved_mark=normalized.reference_price,
        estimated_commission=commission,
        current_cash=accounting_state.cash,
        projected_cash_delta=cash_delta,
        projected_cash=projected_cash,
        current_market_value=current_market,
        projected_market_value=projected_market,
        current_weight=current_weight,
        projected_weight=projected_weight,
        projected_equity=projected_equity,
        projected_gross_exposure=projected_gross,
        projected_net_exposure=projected_net,
    )


def _staleness_status(
    *, intent: OrderIntent, evaluation_timestamp: datetime, max_age: Decimal | None
) -> IntentStalenessStatus:
    if max_age is None:
        return IntentStalenessStatus.POLICY_UNSPECIFIED
    age = Decimal(str((evaluation_timestamp - intent.created_at).total_seconds()))
    return IntentStalenessStatus.STALE if age > max_age else IntentStalenessStatus.FRESH


def _source_snapshot_hash(snapshot: PortfolioSnapshot) -> str:
    ordered = tuple(
        sorted(
            snapshot.positions, key=lambda item: (item.symbol, item.position_side.value)
        )
    )
    return portfolio_semantic_hash(
        {
            **snapshot.model_dump(mode="json", exclude={"positions"}),
            "positions": [item.model_dump(mode="json") for item in ordered],
        }
    )


def _model_hash(value: DomainModel, exclude: set[str]) -> str:
    return portfolio_semantic_hash(value.model_dump(mode="json", exclude=exclude))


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
    value_hash = _model_hash(
        cast(DomainModel, provisional), {f"{prefix}_id", f"{prefix}_hash"}
    )
    return model.model_validate(
        {
            **values,
            f"{prefix}_id": uuid5(namespace, value_hash),
            f"{prefix}_hash": value_hash,
        }
    )
