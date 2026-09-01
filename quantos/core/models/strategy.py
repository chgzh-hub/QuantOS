"""Strategy metadata, specification, version, and approval facts only."""

import re
from decimal import Decimal
from typing import Annotated, Self
from uuid import UUID, uuid4

from pydantic import (
    Field,
    StringConstraints,
    field_serializer,
    field_validator,
    model_validator,
)

from quantos.core.correlation import new_correlation_id
from quantos.core.enums import (
    AssetType,
    StrategyApprovalAction,
    StrategyStatus,
    Timeframe,
)
from quantos.core.models.base import DomainModel
from quantos.core.time import utc_now
from quantos.core.types import NonEmptyStr, UtcDateTime

StrategyCode = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=128,
        pattern=r"^[a-z][a-z0-9_]*$",
    ),
]
SemanticVersion = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        pattern=r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$",
    ),
]
Sha256Hex = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9a-f]{64}$")
]
GitCommitHex = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9a-f]{40}$")
]


class Strategy(DomainModel):
    """Stable strategy identity without executable strategy code."""

    strategy_id: UUID = Field(default_factory=uuid4)
    strategy_code: StrategyCode
    name: NonEmptyStr
    description: str | None = None
    created_at: UtcDateTime = Field(default_factory=utc_now)


class UniverseSpec(DomainModel):
    """Small declared universe boundary without symbol discovery logic."""

    asset_types: tuple[AssetType, ...]
    symbols: tuple[NonEmptyStr, ...] = ()


class FrequencySpec(DomainModel):
    """Declared data frequency without scheduling or aggregation behavior."""

    bar: Timeframe


class ParameterSpec(DomainModel):
    """One controlled parameter declaration."""

    name: NonEmptyStr
    value: str | int | bool | Decimal
    description: str | None = None

    @field_validator("value", mode="before")
    @classmethod
    def restore_decimal(cls, value: object) -> object:
        """Restore only the explicit decimal representation used in JSONB."""
        if (
            isinstance(value, dict)
            and value.get("type") == "decimal"
            and isinstance(value.get("value"), str)
        ):
            return Decimal(value["value"])
        return value

    @field_serializer("value", when_used="json")
    def serialize_value(self, value: str | int | bool | Decimal) -> object:
        """Preserve Decimal exactly instead of converting it to float."""
        if isinstance(value, Decimal):
            return {"type": "decimal", "value": str(value)}
        return value


class RuleSpec(DomainModel):
    """Human-readable rule statement, not an executable DSL."""

    rule_id: NonEmptyStr
    description: NonEmptyStr


class PositionSpec(DomainModel):
    """Human-readable position rule without sizing calculations."""

    rule_id: NonEmptyStr
    description: NonEmptyStr


class RiskRequirementSpec(DomainModel):
    """Declared future risk requirement without implementing RiskEngine."""

    requirement_id: NonEmptyStr
    description: NonEmptyStr


class StrategySpecification(DomainModel):
    """Typed strategy description that contains no executable strategy logic."""

    specification_id: UUID = Field(default_factory=uuid4)
    strategy_id: UUID
    version: SemanticVersion
    hypothesis: NonEmptyStr
    universe: UniverseSpec
    frequency: FrequencySpec
    parameters: tuple[ParameterSpec, ...] = ()
    entry_rules: tuple[RuleSpec, ...] = ()
    exit_rules: tuple[RuleSpec, ...] = ()
    position_rules: tuple[PositionSpec, ...] = ()
    risk_requirements: tuple[RiskRequirementSpec, ...] = ()
    created_at: UtcDateTime = Field(default_factory=utc_now)


class StrategyVersion(DomainModel):
    """Immutable strategy-version provenance and lifecycle state."""

    strategy_version_id: UUID = Field(default_factory=uuid4)
    strategy_id: UUID
    version: SemanticVersion
    status: StrategyStatus = StrategyStatus.DRAFT
    spec_hash: Sha256Hex | None = None
    code_hash: Sha256Hex | None = None
    git_commit: GitCommitHex | None = None
    created_at: UtcDateTime = Field(default_factory=utc_now)
    approved_at: UtcDateTime | None = None
    approved_by: NonEmptyStr | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def validate_approval_history(self) -> Self:
        """Require complete approval facts while allowing retained history."""
        if (self.approved_at is None) != (self.approved_by is None):
            raise ValueError("approved_at and approved_by must be set together")
        if self.status is StrategyStatus.APPROVED and self.approved_at is None:
            raise ValueError("approved strategy versions require human approval facts")
        return self


class StrategyApprovalRecord(DomainModel):
    """Append-only record of one explicit strategy-governance action."""

    approval_id: UUID = Field(default_factory=uuid4)
    strategy_version_id: UUID
    action: StrategyApprovalAction
    actor: NonEmptyStr
    timestamp: UtcDateTime = Field(default_factory=utc_now)
    reason: NonEmptyStr
    correlation_id: UUID = Field(default_factory=new_correlation_id)


class LiveEligibilityResult(DomainModel):
    """Explain provenance eligibility without enabling live trading."""

    eligible: bool
    reasons: tuple[str, ...]


def is_valid_sha256(value: str) -> bool:
    """Return whether a string is a lowercase SHA-256 hex digest."""
    return re.fullmatch(r"[0-9a-f]{64}", value) is not None


def is_live_eligible(version: StrategyVersion) -> LiveEligibilityResult:
    """Evaluate minimum governance facts; never enable execution or a broker."""
    reasons: list[str] = []
    if version.status is not StrategyStatus.APPROVED:
        reasons.append("strategy_not_approved")
    if version.approved_by is None:
        reasons.append("missing_approved_by")
    if version.approved_at is None:
        reasons.append("missing_approved_at")
    if version.spec_hash is None:
        reasons.append("missing_spec_hash")
    if version.code_hash is None:
        reasons.append("missing_code_hash")
    if version.git_commit is None:
        reasons.append("missing_git_commit")
    return LiveEligibilityResult(eligible=not reasons, reasons=tuple(reasons))
