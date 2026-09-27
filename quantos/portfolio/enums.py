"""Typed statuses and errors for deterministic portfolio valuation."""

from enum import StrEnum


class PortfolioValuationPolicyStatus(StrEnum):
    DRAFT = "draft"
    TESTING = "testing"
    ACTIVE = "active"
    RETIRED = "retired"


class MarkSelectionRule(StrEnum):
    APPROVED_CONTEXT = "approved_context"


class MarkStalenessStatus(StrEnum):
    CURRENT = "current"
    STALE = "stale"
    STALE_POLICY_UNSPECIFIED = "stale_policy_unspecified"


class MarkConflictStatus(StrEnum):
    MATCH = "match"
    APPROVED_MARK_DIFFERS = "approved_mark_differs"


class UnrealizedPnLConsistency(StrEnum):
    CONSISTENT = "consistent"
    SOURCE_INCONSISTENT = "source_inconsistent"


class EquityStatus(StrEnum):
    POSITIVE = "positive"
    ZERO = "zero"
    NEGATIVE = "negative"


class RatioStatus(StrEnum):
    DEFINED = "defined"
    ZERO_EQUITY_RATIO_UNDEFINED = "zero_equity_ratio_undefined"


class PortfolioValuationErrorCode(StrEnum):
    MISSING_MARK = "MISSING_MARK"
    FUTURE_MARK = "FUTURE_MARK_NOT_ALLOWED"
    STALE_MARK = "STALE_MARK"
    DUPLICATE_POSITION_STATE = "DUPLICATE_POSITION_STATE"
    ZERO_EQUITY_RATIO_UNDEFINED = "ZERO_EQUITY_RATIO_UNDEFINED"
    FX_CONTEXT_REQUIRED = "FX_CONTEXT_REQUIRED"
    MARK_CONFLICT = "MARK_CONFLICT"
    INVALID_POSITION_STATE = "INVALID_POSITION_STATE"
    VALUATION_POLICY_MISMATCH = "VALUATION_POLICY_MISMATCH"
    CASH_STATE_MISMATCH = "CASH_STATE_MISMATCH"
    AMBIGUOUS_INSTRUMENT_IDENTITY = "AMBIGUOUS_INSTRUMENT_IDENTITY"
    VALUATION_TIMESTAMP_BEFORE_SNAPSHOT = "VALUATION_TIMESTAMP_BEFORE_SNAPSHOT"
