"""Enumerations for the M3 Portfolio/Risk foundation."""

from enum import StrEnum


class RiskPolicyStatus(StrEnum):
    DRAFT = "draft"
    TESTING = "testing"
    ACTIVE = "active"
    RETIRED = "retired"


class RiskRuleCategory(StrEnum):
    POSITION_EXPOSURE = "position_exposure"
    CAPITAL = "capital"
    ORDER = "order"
    PORTFOLIO = "portfolio"
    OPERATIONAL = "operational"


class RiskReasonCode(StrEnum):
    PASS = "RISK_PASS"
    MODIFY = "RISK_MODIFIED"
    INVALID_INTENT = "INVALID_INTENT"
    INVALID_MARKET_CONTEXT = "INVALID_MARKET_CONTEXT"
    PORTFOLIO_DATA_MISSING = "PORTFOLIO_DATA_MISSING"
    CASH_INSUFFICIENT = "CASH_INSUFFICIENT"
    LEVERAGE_NOT_ALLOWED = "LEVERAGE_NOT_ALLOWED"
    SHORT_NOT_ALLOWED = "SHORT_NOT_ALLOWED"
    POSITION_LIMIT_EXCEEDED = "POSITION_LIMIT_EXCEEDED"
    DUPLICATE_INTENT = "DUPLICATE_INTENT"
    STALE_INTENT = "STALE_INTENT"
    KILL_SWITCH_ACTIVE = "KILL_SWITCH_ACTIVE"
    MODIFICATION_CONFLICT = "MODIFICATION_CONFLICT"
    RULE_EXCEPTION = "RULE_EXCEPTION"
    UNKNOWN_POLICY = "UNKNOWN_POLICY"
    IDEMPOTENCY_CONFLICT = "IDEMPOTENCY_CONFLICT"


class KillSwitch(StrEnum):
    STOP_NEW_ORDERS = "stop_new_orders"
    CANCEL_OPEN_ORDERS = "cancel_open_orders"
    CLOSE_POSITIONS = "close_positions"


class TraceabilitySeverity(StrEnum):
    MEDIUM = "medium"
    HIGH = "high"
