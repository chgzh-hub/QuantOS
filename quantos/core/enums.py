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
