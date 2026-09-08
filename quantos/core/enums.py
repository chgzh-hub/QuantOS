"""System-level enumerations without runtime trading behavior."""

from enum import StrEnum


class Environment(StrEnum):
    """Supported application environments."""

    DEVELOPMENT = "development"
    TESTING = "testing"
    PRODUCTION = "production"


class RunMode(StrEnum):
    """Declared operating modes; no mode is implemented at this milestone."""

    BACKTEST = "backtest"
    PAPER = "paper"
    LIVE = "live"


class AssetType(StrEnum):
    """Declared asset classifications; support is not implied."""

    STOCK = "stock"
    ETF = "etf"
    FUTURE = "future"
    OPTION = "option"
    FOREX = "forex"
    CRYPTO = "crypto"
    CASH = "cash"


class Side(StrEnum):
    """Order and trade directions."""

    BUY = "buy"
    SELL = "sell"


class PositionSide(StrEnum):
    """Position quantity interpretations."""

    LONG = "long"
    SHORT = "short"
    NET = "net"


class OrderType(StrEnum):
    """Supported basic order types."""

    MARKET = "market"
    LIMIT = "limit"


class OrderStatus(StrEnum):
    """Possible order facts without implementing a state machine."""

    CREATED = "created"
    SUBMITTED = "submitted"
    ACCEPTED = "accepted"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


class SignalType(StrEnum):
    """Strategy signal meanings."""

    BUY = "buy"
    SELL = "sell"
    TARGET_POSITION = "target_position"
    TARGET_PERCENT = "target_percent"


class OrderIntentType(StrEnum):
    """Mutually exclusive order-intent meanings."""

    QUANTITY = "quantity"
    TARGET_POSITION = "target_position"
    TARGET_PERCENT = "target_percent"


class PositionSizingMode(StrEnum):
    """Explicit backtest position-sizing behavior identities."""

    FIXED_QUANTITY = "fixed_quantity"
    TARGET_PERCENT = "target_percent"


class PositionSizingStatus(StrEnum):
    """Terminal outcomes for one execution-time sizing request."""

    EXECUTE = "execute"
    NO_CHANGE = "no_change"
    INSUFFICIENT_CAPITAL = "insufficient_capital"
    LIQUIDATE = "liquidate"
    REJECT = "reject"


class RiskDecisionType(StrEnum):
    """Auditable outcomes produced by a future RiskEngine."""

    PASS = "pass"
    MODIFY = "modify"
    REJECT = "reject"


class EventType(StrEnum):
    """Stable event categories for future inter-module communication."""

    BAR = "bar"
    TICK = "tick"
    SIGNAL = "signal"
    ORDER_INTENT = "order_intent"
    RISK_DECISION = "risk_decision"
    ORDER_SUBMITTED = "order_submitted"
    ORDER_ACCEPTED = "order_accepted"
    ORDER_REJECTED = "order_rejected"
    ORDER_CANCELLED = "order_cancelled"
    PARTIAL_FILL = "partial_fill"
    FILL = "fill"
    POSITION_CHANGED = "position_changed"
    PORTFOLIO_UPDATED = "portfolio_updated"
    ALERT = "alert"
    SYSTEM_ERROR = "system_error"


class Timeframe(StrEnum):
    """Initial supported market-data intervals."""

    ONE_MINUTE = "1m"
    ONE_HOUR = "1h"
    ONE_DAY = "1d"


class AuditAction(StrEnum):
    """Small set of actions suitable for an append-only audit trail."""

    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"
    STATE_CHANGE = "state_change"
    EXECUTE = "execute"
    ERROR = "error"


class AuditEntityType(StrEnum):
    """Entity categories that can be referenced without serializing payloads."""

    SIGNAL = "signal"
    ORDER_INTENT = "order_intent"
    RISK_DECISION = "risk_decision"
    ORDER = "order"
    TRADE = "trade"
    POSITION = "position"
    PORTFOLIO = "portfolio"
    SYSTEM = "system"
    SERVICE = "service"
    STRATEGY_VERSION = "strategy_version"


class SystemStateType(StrEnum):
    """Historical component state facts, not an active health checker."""

    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"
    DEGRADED = "degraded"
    FAILED = "failed"


class StrategyStatus(StrEnum):
    """Governed strategy-version lifecycle states without execution behavior."""

    DRAFT = "draft"
    TESTING = "testing"
    BACKTESTED = "backtested"
    PAPER = "paper"
    APPROVED = "approved"
    PAUSED = "paused"
    ARCHIVED = "archived"


class StrategyParameterType(StrEnum):
    """Safe scalar types allowed in governed strategy specifications."""

    INTEGER = "integer"
    DECIMAL = "decimal"
    BOOLEAN = "boolean"
    STRING = "string"


class BacktestRunStatus(StrEnum):
    """Lifecycle facts for one synchronous or future queued backtest run."""

    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class BacktestExecutionMode(StrEnum):
    """Supported event-time semantics for deterministic backtests."""

    NEXT_BAR_CLOSE = "next_bar_close"


class CorporateActionAccountingMode(StrEnum):
    """Explicit corporate-action accounting choices for backtests."""

    NONE = "none"
    EXPLICIT_RAW_ACTIONS = "explicit_raw_actions"


class BacktestRiskRejectCode(StrEnum):
    """Stable reasons emitted by the minimal long-only backtest risk gate."""

    UNSUPPORTED_INTENT_TYPE = "UNSUPPORTED_INTENT_TYPE"
    UNSUPPORTED_ORDER_TYPE = "UNSUPPORTED_ORDER_TYPE"
    INSUFFICIENT_CASH = "INSUFFICIENT_CASH"
    INSUFFICIENT_POSITION = "INSUFFICIENT_POSITION"
    OUT_OF_SCOPE = "OUT_OF_SCOPE"
    INVALID_QUANTITY = "INVALID_QUANTITY"
    SHORT_SELLING_NOT_ALLOWED = "SHORT_SELLING_NOT_ALLOWED"
    LEVERAGE_NOT_ALLOWED = "LEVERAGE_NOT_ALLOWED"


class StrategyApprovalAction(StrEnum):
    """Explicit human governance actions; no automatic approval action exists."""

    APPROVE = "approve"
    REJECT = "reject"
    REVOKE = "revoke"
    PAUSE = "pause"
    RESUME = "resume"
    ARCHIVE = "archive"


class DataSourceType(StrEnum):
    """Provider source categories without naming specific vendors."""

    MEMORY = "memory"
    FILE = "file"
    EXTERNAL = "external"


class AdjustmentType(StrEnum):
    """Declared historical-price adjustment semantics only."""

    NONE = "none"
    FORWARD = "forward"
    BACKWARD = "backward"


class CorporateActionType(StrEnum):
    """Small explicit set of company-action facts supported by M0-15."""

    CASH_DIVIDEND = "cash_dividend"
    STOCK_DIVIDEND = "stock_dividend"
    SPLIT = "split"
    REVERSE_SPLIT = "reverse_split"
    RIGHTS_ISSUE = "rights_issue"


class DataQualitySeverity(StrEnum):
    """Severity assigned to a detected market-data quality issue."""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class DataQualityIssueType(StrEnum):
    """Small stable taxonomy for market-data quality findings."""

    MISSING_DATA = "missing_data"
    DUPLICATE_DATA = "duplicate_data"
    INVALID_TIMESTAMP = "invalid_timestamp"
    INVALID_PRICE = "invalid_price"
    INVALID_VOLUME = "invalid_volume"
    NON_MONOTONIC_TIME = "non_monotonic_time"
    OVERLAPPING_SESSION = "overlapping_session"
    OUT_OF_RANGE = "out_of_range"
    UNKNOWN_INSTRUMENT = "unknown_instrument"
