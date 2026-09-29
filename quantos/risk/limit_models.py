"""Immutable, versioned M3-05 risk-limit and effective-policy models."""

from __future__ import annotations

from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal, Self, TypeVar, cast
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import SemanticVersion, Sha256Hex
from quantos.core.types import NonEmptyStr, NonNegativeDecimal, UtcDateTime
from quantos.risk.enums import RiskPolicyStatus
from quantos.risk.integration import IntegratedRiskPolicy
from quantos.risk.models import deterministic_hash

LIMIT_NAMESPACE = UUID("ca5ed5ca-cd36-54d5-b857-565eb82dd8d1")
LIMIT_SET_NAMESPACE = UUID("98b7bc9d-ce56-5df4-94d5-c330fe08a33d")
DIFF_NAMESPACE = UUID("bce5d970-d2f5-5b08-9849-f0886f3c821e")
AMENDMENT_NAMESPACE = UUID("a1d76cd0-4e1f-5457-944a-8bc4cf83ef7e")
EFFECTIVE_POLICY_NAMESPACE = UUID("35c35036-bd2b-59fb-886b-f483e64726a8")

_Hashed = TypeVar("_Hashed", bound=DomainModel)


class RiskLimitType(StrEnum):
    MAX_TARGET_PERCENT = "max_target_percent"
    MAX_POSITION_WEIGHT = "max_position_weight"
    MAX_GROSS_EXPOSURE = "max_gross_exposure"
    MAX_NET_EXPOSURE = "max_net_exposure"
    MAX_ORDER_NOTIONAL = "max_order_notional"
    MAX_POSITION_NOTIONAL = "max_position_notional"


class RiskLimitScope(StrEnum):
    PORTFOLIO = "portfolio"
    INSTRUMENT = "instrument"
    STRATEGY = "strategy"
    GLOBAL = "global"


class RiskLimitUnit(StrEnum):
    RATIO = "ratio"
    NOTIONAL = "notional"


class RiskLimitAction(StrEnum):
    REJECT = "reject"
    MODIFY = "modify"


class RiskLimitComposition(StrEnum):
    NONE = "none"
    COMPOSABLE_UPPER_BOUND = "composable_upper_bound"


class NetExposureSemantic(StrEnum):
    ABSOLUTE_NET_RATIO = "absolute_net_ratio"
    SIGNED_UPPER_BOUND_RATIO = "signed_upper_bound_ratio"


class RiskLimitReasonCode(StrEnum):
    PASS = "RISK_LIMIT_PASS"
    TARGET_PERCENT_LIMIT_EXCEEDED = "TARGET_PERCENT_LIMIT_EXCEEDED"
    POSITION_WEIGHT_LIMIT_EXCEEDED = "POSITION_WEIGHT_LIMIT_EXCEEDED"
    GROSS_EXPOSURE_LIMIT_EXCEEDED = "GROSS_EXPOSURE_LIMIT_EXCEEDED"
    NET_EXPOSURE_LIMIT_EXCEEDED = "NET_EXPOSURE_LIMIT_EXCEEDED"
    ORDER_NOTIONAL_LIMIT_EXCEEDED = "ORDER_NOTIONAL_LIMIT_EXCEEDED"
    POSITION_NOTIONAL_LIMIT_EXCEEDED = "POSITION_NOTIONAL_LIMIT_EXCEEDED"
    INVALID_EXPOSURE_EQUITY = "INVALID_EXPOSURE_EQUITY"
    IDEMPOTENCY_CONFLICT = "IDEMPOTENCY_CONFLICT"
    LIMIT_POLICY_MISMATCH = "LIMIT_POLICY_MISMATCH"
    LIMIT_RULE_EXCEPTION = "LIMIT_RULE_EXCEPTION"
    MODIFICATION_CONFLICT = "MODIFICATION_CONFLICT"
    MODIFICATION_REVALIDATION_FAILED = "MODIFICATION_REVALIDATION_FAILED"


class RiskLimitStatus(StrEnum):
    DRAFT = "draft"
    TESTING = "testing"
    ACTIVE = "active"
    RETIRED = "retired"


class RiskLimitIdentity(DomainModel):
    limit_id: UUID
    limit_version: SemanticVersion
    name: NonEmptyStr
    limit_hash: Sha256Hex


class RiskLimit(DomainModel):
    limit_id: UUID
    limit_version: SemanticVersion
    name: NonEmptyStr
    limit_type: RiskLimitType
    scope: RiskLimitScope
    scope_identity: NonEmptyStr | None = None
    threshold: NonNegativeDecimal
    unit: RiskLimitUnit
    action: RiskLimitAction
    composition: RiskLimitComposition
    net_exposure_semantic: NetExposureSemantic | None = None
    enabled: bool
    reason_code: RiskLimitReasonCode
    status: Literal[RiskLimitStatus.TESTING]
    authority: Literal["SYNTHETIC_TEST_ONLY"]
    created_at: UtcDateTime
    limit_hash: Sha256Hex

    @classmethod
    def create_testing(
        cls,
        *,
        name: str,
        version: str,
        limit_type: RiskLimitType,
        scope: RiskLimitScope,
        threshold: Decimal,
        unit: RiskLimitUnit,
        action: RiskLimitAction,
        reason_code: RiskLimitReasonCode,
        created_at: UtcDateTime,
        scope_identity: str | None = None,
        composition: RiskLimitComposition = RiskLimitComposition.NONE,
        net_exposure_semantic: NetExposureSemantic | None = None,
        enabled: bool = True,
    ) -> RiskLimit:
        return _finalize(
            cls,
            {
                "limit_version": version,
                "name": name,
                "limit_type": limit_type,
                "scope": scope,
                "scope_identity": scope_identity,
                "threshold": threshold,
                "unit": unit,
                "action": action,
                "composition": composition,
                "net_exposure_semantic": net_exposure_semantic,
                "enabled": enabled,
                "reason_code": reason_code,
                "status": RiskLimitStatus.TESTING,
                "authority": "SYNTHETIC_TEST_ONLY",
                "created_at": created_at,
            },
            "limit",
            LIMIT_NAMESPACE,
        )

    @property
    def identity(self) -> RiskLimitIdentity:
        return RiskLimitIdentity(
            limit_id=self.limit_id,
            limit_version=self.limit_version,
            name=self.name,
            limit_hash=self.limit_hash,
        )

    @model_validator(mode="after")
    def validate_limit(self) -> Self:
        expected_unit = {
            RiskLimitType.MAX_TARGET_PERCENT: RiskLimitUnit.RATIO,
            RiskLimitType.MAX_POSITION_WEIGHT: RiskLimitUnit.RATIO,
            RiskLimitType.MAX_GROSS_EXPOSURE: RiskLimitUnit.RATIO,
            RiskLimitType.MAX_NET_EXPOSURE: RiskLimitUnit.RATIO,
            RiskLimitType.MAX_ORDER_NOTIONAL: RiskLimitUnit.NOTIONAL,
            RiskLimitType.MAX_POSITION_NOTIONAL: RiskLimitUnit.NOTIONAL,
        }[self.limit_type]
        expected_reason = {
            RiskLimitType.MAX_TARGET_PERCENT: (
                RiskLimitReasonCode.TARGET_PERCENT_LIMIT_EXCEEDED
            ),
            RiskLimitType.MAX_POSITION_WEIGHT: (
                RiskLimitReasonCode.POSITION_WEIGHT_LIMIT_EXCEEDED
            ),
            RiskLimitType.MAX_GROSS_EXPOSURE: (
                RiskLimitReasonCode.GROSS_EXPOSURE_LIMIT_EXCEEDED
            ),
            RiskLimitType.MAX_NET_EXPOSURE: (
                RiskLimitReasonCode.NET_EXPOSURE_LIMIT_EXCEEDED
            ),
            RiskLimitType.MAX_ORDER_NOTIONAL: (
                RiskLimitReasonCode.ORDER_NOTIONAL_LIMIT_EXCEEDED
            ),
            RiskLimitType.MAX_POSITION_NOTIONAL: (
                RiskLimitReasonCode.POSITION_NOTIONAL_LIMIT_EXCEEDED
            ),
        }[self.limit_type]
        if self.unit is not expected_unit or self.reason_code is not expected_reason:
            raise ValueError("risk-limit unit or reason code differs from its type")
        instrument_types = {
            RiskLimitType.MAX_TARGET_PERCENT,
            RiskLimitType.MAX_POSITION_WEIGHT,
            RiskLimitType.MAX_POSITION_NOTIONAL,
        }
        if (
            self.limit_type in instrument_types
            and self.scope is not RiskLimitScope.INSTRUMENT
        ):
            raise ValueError("instrument risk limit requires INSTRUMENT scope")
        if self.limit_type in instrument_types and self.scope_identity is None:
            raise ValueError("instrument risk limit requires scope identity")
        if (
            self.limit_type
            in {RiskLimitType.MAX_GROSS_EXPOSURE, RiskLimitType.MAX_NET_EXPOSURE}
            and self.scope is not RiskLimitScope.PORTFOLIO
        ):
            raise ValueError("portfolio exposure limit requires PORTFOLIO scope")
        if (
            self.scope in {RiskLimitScope.INSTRUMENT, RiskLimitScope.STRATEGY}
            and self.scope_identity is None
        ):
            raise ValueError("scoped risk limit requires scope identity")
        if (
            self.scope in {RiskLimitScope.PORTFOLIO, RiskLimitScope.GLOBAL}
            and self.scope_identity is not None
        ):
            raise ValueError("portfolio/global scope does not accept scope identity")
        if self.limit_type in {
            RiskLimitType.MAX_TARGET_PERCENT,
            RiskLimitType.MAX_POSITION_WEIGHT,
        } and self.threshold > Decimal("1"):
            raise ValueError("target/position ratio cap must be within 0..1")
        if (self.limit_type is RiskLimitType.MAX_NET_EXPOSURE) != (
            self.net_exposure_semantic is not None
        ):
            raise ValueError("net exposure semantic is required only for net limits")
        if (
            self.action is RiskLimitAction.MODIFY
            and self.limit_type is not RiskLimitType.MAX_TARGET_PERCENT
        ):
            raise ValueError("only target-percent cap has unique MODIFY semantics")
        if self.composition is RiskLimitComposition.COMPOSABLE_UPPER_BOUND and not (
            self.action is RiskLimitAction.MODIFY
            and self.limit_type is RiskLimitType.MAX_TARGET_PERCENT
            and self.unit is RiskLimitUnit.RATIO
        ):
            raise ValueError("upper-bound composition requires target-percent MODIFY")
        expected = _hash(self, {"limit_id", "limit_hash"})
        if self.limit_hash != expected or self.limit_id != uuid5(
            LIMIT_NAMESPACE, expected
        ):
            raise ValueError("risk-limit identity differs")
        return self


class RiskLimitSet(DomainModel):
    limit_set_id: UUID
    version: SemanticVersion
    name: NonEmptyStr
    status: Literal[RiskLimitStatus.TESTING]
    authority: Literal["SYNTHETIC_TEST_ONLY"]
    limits: tuple[RiskLimit, ...]
    ordered_limit_identities: tuple[RiskLimitIdentity, ...]
    created_at: UtcDateTime
    limit_set_hash: Sha256Hex

    @classmethod
    def create_testing(
        cls,
        *,
        version: str,
        name: str,
        limits: tuple[RiskLimit, ...],
        created_at: UtcDateTime,
    ) -> RiskLimitSet:
        return _finalize(
            cls,
            {
                "version": version,
                "name": name,
                "status": RiskLimitStatus.TESTING,
                "authority": "SYNTHETIC_TEST_ONLY",
                "limits": limits,
                "ordered_limit_identities": tuple(item.identity for item in limits),
                "created_at": created_at,
            },
            "limit_set",
            LIMIT_SET_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_limit_set(self) -> Self:
        if self.ordered_limit_identities != tuple(
            item.identity for item in self.limits
        ):
            raise ValueError("risk-limit set order differs")
        names = tuple(item.name for item in self.limits)
        identities = tuple((item.limit_id, item.limit_version) for item in self.limits)
        if len(set(names)) != len(names) or len(set(identities)) != len(identities):
            raise ValueError("risk-limit set identities must be unique")
        expected = _hash(self, {"limit_set_id", "limit_set_hash"})
        if self.limit_set_hash != expected or self.limit_set_id != uuid5(
            LIMIT_SET_NAMESPACE, expected
        ):
            raise ValueError("risk-limit set identity differs")
        return self


class RiskLimitChange(DomainModel):
    name: NonEmptyStr
    changed_fields: tuple[NonEmptyStr, ...] = Field(min_length=1)


class RiskPolicyDiff(DomainModel):
    diff_id: UUID
    from_limit_set_hash: Sha256Hex
    to_limit_set_hash: Sha256Hex
    added_limits: tuple[RiskLimitIdentity, ...]
    removed_limits: tuple[RiskLimitIdentity, ...]
    changed_limits: tuple[RiskLimitChange, ...]
    diff_hash: Sha256Hex

    @classmethod
    def compare(cls, before: RiskLimitSet, after: RiskLimitSet) -> RiskPolicyDiff:
        old = {item.name: item for item in before.limits}
        new = {item.name: item for item in after.limits}
        added = tuple(new[name].identity for name in sorted(new.keys() - old.keys()))
        removed = tuple(old[name].identity for name in sorted(old.keys() - new.keys()))
        changes: list[RiskLimitChange] = []
        ignored = {"limit_id", "limit_hash", "limit_version", "created_at"}
        for name in sorted(old.keys() & new.keys()):
            left = old[name].model_dump(mode="json", exclude=ignored)
            right = new[name].model_dump(mode="json", exclude=ignored)
            fields = tuple(sorted(key for key in left if left[key] != right[key]))
            if fields:
                changes.append(RiskLimitChange(name=name, changed_fields=fields))
        return _finalize(
            cls,
            {
                "from_limit_set_hash": before.limit_set_hash,
                "to_limit_set_hash": after.limit_set_hash,
                "added_limits": added,
                "removed_limits": removed,
                "changed_limits": tuple(changes),
            },
            "diff",
            DIFF_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_diff(self) -> Self:
        expected = _hash(self, {"diff_id", "diff_hash"})
        if self.diff_hash != expected or self.diff_id != uuid5(
            DIFF_NAMESPACE, expected
        ):
            raise ValueError("risk-policy diff identity differs")
        return self


class RiskPolicyAmendment(DomainModel):
    amendment_id: UUID
    amendment_version: SemanticVersion
    base_policy_hash: Sha256Hex
    policy_diff: RiskPolicyDiff
    authority: Literal["SYNTHETIC_TEST_ONLY"]
    created_at: UtcDateTime
    amendment_hash: Sha256Hex

    @classmethod
    def create_testing(
        cls,
        *,
        version: str,
        base_policy_hash: str,
        before: RiskLimitSet,
        after: RiskLimitSet,
        created_at: UtcDateTime,
    ) -> RiskPolicyAmendment:
        return _finalize(
            cls,
            {
                "amendment_version": version,
                "base_policy_hash": base_policy_hash,
                "policy_diff": RiskPolicyDiff.compare(before, after),
                "authority": "SYNTHETIC_TEST_ONLY",
                "created_at": created_at,
            },
            "amendment",
            AMENDMENT_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_amendment(self) -> Self:
        expected = _hash(self, {"amendment_id", "amendment_hash"})
        if self.amendment_hash != expected or self.amendment_id != uuid5(
            AMENDMENT_NAMESPACE, expected
        ):
            raise ValueError("risk-policy amendment identity differs")
        return self


class EffectiveRiskPolicy(DomainModel):
    effective_policy_id: UUID
    version: SemanticVersion
    status: Literal[RiskPolicyStatus.TESTING]
    base_policy: IntegratedRiskPolicy
    limit_set: RiskLimitSet
    amendments: tuple[RiskPolicyAmendment, ...]
    authority: Literal["SYNTHETIC_TEST_ONLY"]
    created_at: UtcDateTime
    effective_policy_hash: Sha256Hex

    @classmethod
    def create_testing(
        cls,
        *,
        version: str,
        base_policy: IntegratedRiskPolicy,
        limit_set: RiskLimitSet,
        amendments: tuple[RiskPolicyAmendment, ...],
        created_at: UtcDateTime,
    ) -> EffectiveRiskPolicy:
        return _finalize(
            cls,
            {
                "version": version,
                "status": RiskPolicyStatus.TESTING,
                "base_policy": base_policy,
                "limit_set": limit_set,
                "amendments": amendments,
                "authority": "SYNTHETIC_TEST_ONLY",
                "created_at": created_at,
            },
            "effective_policy",
            EFFECTIVE_POLICY_NAMESPACE,
        )

    @model_validator(mode="after")
    def validate_effective_policy(self) -> Self:
        if self.base_policy.status is not RiskPolicyStatus.TESTING:
            raise ValueError("M3-05 accepts TESTING base policy only")
        if self.amendments:
            if any(
                item.base_policy_hash != self.base_policy.policy_hash
                for item in self.amendments
            ):
                raise ValueError("amendment base policy authority differs")
            if any(
                later.policy_diff.from_limit_set_hash
                != earlier.policy_diff.to_limit_set_hash
                for earlier, later in zip(
                    self.amendments[:-1], self.amendments[1:], strict=True
                )
            ):
                raise ValueError("amendment chain is discontinuous")
            if (
                self.amendments[-1].policy_diff.to_limit_set_hash
                != self.limit_set.limit_set_hash
            ):
                raise ValueError("effective limit set differs from amendment chain")
        expected = _hash(self, {"effective_policy_id", "effective_policy_hash"})
        if self.effective_policy_hash != expected or self.effective_policy_id != uuid5(
            EFFECTIVE_POLICY_NAMESPACE, expected
        ):
            raise ValueError("effective risk-policy identity differs")
        return self


def _hash(value: DomainModel, exclude: set[str]) -> str:
    return deterministic_hash(value.model_dump(mode="json", exclude=exclude))


def _finalize(
    model: type[_Hashed], values: dict[str, object], prefix: str, namespace: UUID
) -> _Hashed:
    provisional_values: dict[str, Any] = {
        **values,
        f"{prefix}_id": UUID(int=0),
        f"{prefix}_hash": "0" * 64,
    }
    provisional = model.model_construct(**provisional_values)
    value_hash = _hash(
        cast(DomainModel, provisional), {f"{prefix}_id", f"{prefix}_hash"}
    )
    return model.model_validate(
        {
            **values,
            f"{prefix}_id": uuid5(namespace, value_hash),
            f"{prefix}_hash": value_hash,
        }
    )
