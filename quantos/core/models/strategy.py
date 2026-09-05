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
    StrategyParameterType,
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
ParameterName = Annotated[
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
    """One controlled, non-executable strategy parameter declaration."""

    name: ParameterName
    parameter_type: StrategyParameterType | None = None
    value: str | int | bool | Decimal
    minimum: Decimal | None = None
    maximum: Decimal | None = None
    description: str | None = None

    @field_validator("value", mode="before")
    @classmethod
    def restore_decimal(cls, value: object) -> object:
        """Restore exact Decimal JSONB values and reject float provenance."""
        if isinstance(value, float):
            raise ValueError("Strategy parameter values must never use float")
        if (
            isinstance(value, dict)
            and value.get("type") == "decimal"
            and isinstance(value.get("value"), str)
        ):
            return Decimal(value["value"])
        return value

    @model_validator(mode="after")
    def validate_declared_type_and_constraints(self) -> Self:
        """Validate the declared scalar type and specification constraints."""
        if self.minimum is not None and self.maximum is not None:
            if self.minimum > self.maximum:
                raise ValueError("parameter minimum must not exceed maximum")
        if self.parameter_type is None:
            if self.minimum is not None or self.maximum is not None:
                raise ValueError("parameter constraints require an explicit type")
            return self
        numeric: Decimal | None
        if self.parameter_type is StrategyParameterType.INTEGER:
            if type(self.value) is not int:
                raise ValueError("INTEGER parameter value must be an integer")
            numeric = Decimal(self.value)
        elif self.parameter_type is StrategyParameterType.DECIMAL:
            if not isinstance(self.value, (str, Decimal)) or isinstance(
                self.value, bool
            ):
                raise ValueError("DECIMAL parameter value must be Decimal or string")
            try:
                numeric = Decimal(self.value)
            except Exception as error:
                raise ValueError("DECIMAL parameter value is invalid") from error
            if not numeric.is_finite():
                raise ValueError("DECIMAL parameter value must be finite")
        elif self.parameter_type is StrategyParameterType.BOOLEAN:
            if type(self.value) is not bool:
                raise ValueError("BOOLEAN parameter value must be boolean")
            numeric = None
        else:
            if type(self.value) is not str:
                raise ValueError("STRING parameter value must be a string")
            numeric = None
        if numeric is None:
            if self.minimum is not None or self.maximum is not None:
                raise ValueError("Only numeric parameters support minimum/maximum")
            return self
        if self.minimum is not None and numeric < self.minimum:
            raise ValueError("parameter value is below its declared minimum")
        if self.maximum is not None and numeric > self.maximum:
            raise ValueError("parameter value exceeds its declared maximum")
        return self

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


class StrategyRuntimeSpec(DomainModel):
    """Non-executable binding to one explicitly registered trusted runtime."""

    runtime_id: StrategyCode
    runtime_version: SemanticVersion
    parameter_schema_version: int = Field(ge=1)


class StrategySpecification(DomainModel):
    """Typed strategy description that contains no executable strategy logic."""

    specification_id: UUID = Field(default_factory=uuid4)
    strategy_id: UUID
    version: SemanticVersion
    hypothesis: NonEmptyStr
    universe: UniverseSpec
    frequency: FrequencySpec
    runtime: StrategyRuntimeSpec | None = None
    parameters: tuple[ParameterSpec, ...] = ()
    entry_rules: tuple[RuleSpec, ...] = ()
    exit_rules: tuple[RuleSpec, ...] = ()
    position_rules: tuple[PositionSpec, ...] = ()
    risk_requirements: tuple[RiskRequirementSpec, ...] = ()
    created_at: UtcDateTime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def validate_parameter_names(self) -> Self:
        names = tuple(parameter.name for parameter in self.parameters)
        if len(set(names)) != len(names):
            raise ValueError("Strategy parameter names must be unique")
        return self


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
