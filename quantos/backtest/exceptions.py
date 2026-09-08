"""Fail-closed errors for deterministic backtest simulation."""

from quantos.core.exceptions import QuantOSError


class BacktestError(QuantOSError):
    """Base error for the backtest boundary."""


class BacktestConfigurationError(BacktestError):
    """A backtest configuration or input identity is invalid."""


class BacktestSnapshotError(BacktestError):
    """The bound Dataset Snapshot is unavailable or invalid."""


class BacktestStrategyError(BacktestError):
    """The governed strategy version cannot start a backtest."""


class BacktestTimeError(BacktestError):
    """Backtest market time is invalid or moved backwards."""


class BacktestLookaheadError(BacktestError):
    """A strategy attempted to emit a future or otherwise invalid fact."""


class BacktestHistoryError(BacktestError):
    """Point-in-time history is invalid or unavailable in this lifecycle phase."""


class BacktestContextPhaseError(BacktestHistoryError):
    """A strategy used callback-only context data outside ``on_bar``."""


class IndicatorError(BacktestError):
    """A deterministic point-in-time indicator request is invalid."""


class InvalidIndicatorPeriodError(IndicatorError):
    """An indicator period is not a positive integer."""


class BacktestScopeError(BacktestError):
    """A requested instrument or data range escapes the frozen scope."""


class BacktestExecutionError(BacktestError):
    """The deterministic execution loop could not complete."""


class BacktestDataNotAvailableError(BacktestExecutionError):
    """No usable Bar exists for the requested backtest range."""


class BacktestRiskError(BacktestExecutionError):
    """The backtest risk or execution boundary was used incorrectly."""


class UnsupportedBacktestIntentError(BacktestRiskError):
    """An OrderIntent kind has no M0-18 simulation semantics."""


class UnsupportedBacktestOrderTypeError(BacktestRiskError):
    """An Order type has no M0-18 simulation semantics."""


class BacktestAccountingError(BacktestExecutionError):
    """A simulated Trade cannot be applied to cash/position accounting."""


class BacktestInvariantError(BacktestAccountingError):
    """A Decimal accounting conservation invariant failed."""


class CorporateActionAccountingError(BacktestAccountingError):
    """A frozen Corporate Action cannot be applied safely."""


class CorporateActionSnapshotError(BacktestSnapshotError):
    """Frozen Corporate Action provenance is absent or invalid."""


class UnsupportedCorporateActionError(CorporateActionAccountingError):
    """A Corporate Action kind has no supported accounting semantics."""


class BacktestAnalyticsError(BacktestError):
    """Deterministic performance analytics could not be computed safely."""


class BacktestArtifactError(BacktestError):
    """A backtest artifact could not be stored or read safely."""


class BacktestArtifactConflictError(BacktestArtifactError):
    """An immutable artifact path already exists."""


class BacktestArtifactIntegrityError(BacktestArtifactError):
    """A backtest artifact failed its integrity checks."""


class BacktestPersistenceError(BacktestError):
    """Backtest metadata persistence failed safely."""


class BacktestPersistenceConflictError(BacktestPersistenceError):
    """Immutable backtest database metadata already exists."""


class BacktestDeterminismError(BacktestError):
    """Same-input backtests produced different deterministic identities."""
