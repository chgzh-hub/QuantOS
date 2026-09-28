"""Typed identities for deterministic portfolio trade accounting."""

from enum import StrEnum


class TradeAccountingPolicyStatus(StrEnum):
    DRAFT = "draft"
    TESTING = "testing"
    ACTIVE = "active"
    RETIRED = "retired"


class CostBasisMethod(StrEnum):
    AVERAGE_COST = "average_cost"


class CommissionTreatment(StrEnum):
    INCLUDED_IN_COST_BASIS_AND_REALIZED_PNL = "included_in_cost_basis_and_realized_pnl"


class AccountingPositionMode(StrEnum):
    DIRECTIONAL = "directional"
    NET = "net"


class PortfolioTransitionType(StrEnum):
    OPEN = "open"
    INCREASE = "increase"
    REDUCE = "reduce"
    CLOSE = "close"
    CROSS_ZERO = "cross_zero"
    NOOP_DUPLICATE = "noop_duplicate"


class TradeApplicationStatus(StrEnum):
    APPLIED = "applied"
    ALREADY_APPLIED = "already_applied"


class PortfolioAccountingErrorCode(StrEnum):
    DUPLICATE_TRADE = "DUPLICATE_TRADE"
    TRADE_IDENTITY_CONFLICT = "TRADE_IDENTITY_CONFLICT"
    OUT_OF_ORDER_TRADE = "OUT_OF_ORDER_TRADE"
    ACCOUNTING_CASH_CONSTRAINT_VIOLATION = "ACCOUNTING_CASH_CONSTRAINT_VIOLATION"
    FX_ACCOUNTING_CONTEXT_REQUIRED = "FX_ACCOUNTING_CONTEXT_REQUIRED"
    INVALID_TRADE_STATE = "INVALID_TRADE_STATE"
    DUPLICATE_POSITION_STATE = "DUPLICATE_POSITION_STATE"
    ACCOUNTING_POLICY_MISMATCH = "ACCOUNTING_POLICY_MISMATCH"
    POSITION_TRANSITION_INVALID = "POSITION_TRANSITION_INVALID"
    INSTRUMENT_IDENTITY_MISMATCH = "INSTRUMENT_IDENTITY_MISMATCH"
