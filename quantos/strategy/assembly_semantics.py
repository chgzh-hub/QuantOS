"""Pure reference semantics for M2 strategy assembly architecture."""

from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Literal

ZERO = Decimal("0")
ONE = Decimal("1")
BASIS_POINT_DIVISOR = Decimal("10000")
HYSTERESIS_BAND_BPS = 25
CONFIRMATION_BARS = 2
MINIMUM_HOLDING_BARS = 2

Regime = Literal["ON", "OFF"]
Transition = Literal[
    "WARMUP",
    "INITIALIZED",
    "NONE",
    "OFF_TO_ON",
    "ON_TO_OFF",
    "EXIT_LATCHED",
    "EXIT_LATCH_CANCELLED",
]


@dataclass(frozen=True, slots=True)
class AssemblyFeatureFlags:
    """Enable frozen mechanisms independently without exposing tunable values."""

    h1_signal_persistence: bool = True
    h2_holding_constraint: bool = True
    h4_turnover_hysteresis: bool = True


@dataclass(frozen=True, slots=True)
class AssemblyState:
    """Immutable state owned only by the semantic reference machine."""

    initialized: bool = False
    raw_regime: Regime | None = None
    hysteresis_regime: Regime | None = None
    persistence_pending_state: Regime | None = None
    persistence_count: int = 0
    final_strategy_state: Regime | None = None
    holding_age: int = 0
    latched_exit_request: bool = False

    def __post_init__(self) -> None:
        if self.persistence_count < 0 or self.holding_age < 0:
            raise ValueError("Assembly counters cannot be negative.")
        if self.initialized and (
            self.raw_regime is None
            or self.hysteresis_regime is None
            or self.final_strategy_state is None
        ):
            raise ValueError("Initialized assembly state requires all regime states.")
        if not self.initialized and any(
            item is not None
            for item in (
                self.raw_regime,
                self.hysteresis_regime,
                self.final_strategy_state,
            )
        ):
            raise ValueError("Warmup assembly state cannot contain regime state.")
        if self.final_strategy_state == "OFF" and self.holding_age != 0:
            raise ValueError("OFF state cannot carry holding age.")
        if self.latched_exit_request and self.final_strategy_state != "ON":
            raise ValueError("Only ON state can own a latched exit request.")


@dataclass(frozen=True, slots=True)
class AssemblyStep:
    """One visible-bar semantic result; it is not an order or a backtest run."""

    state: AssemblyState
    target_percent: Decimal | None
    transition: Transition


def baseline_raw_regime(close: Decimal, visible_sma5: Decimal) -> Regime:
    """Preserve baseline equality: close equal to SMA is OFF."""

    return "ON" if close > visible_sma5 else "OFF"


def hysteresis_regime(
    previous: Regime,
    close: Decimal,
    visible_sma5: Decimal,
) -> Regime:
    """Apply the frozen 25 bps symmetric H4 transition band."""

    ratio = Decimal(HYSTERESIS_BAND_BPS) / BASIS_POINT_DIVISOR
    upper = visible_sma5 * (ONE + ratio)
    lower = visible_sma5 * (ONE - ratio)
    if previous == "OFF":
        return "ON" if close > upper else "OFF"
    return "OFF" if close <= lower else "ON"


def target_for_state(state: Regime) -> Decimal:
    """Derive the only permitted target directly from final strategy state."""

    return ONE if state == "ON" else ZERO


def _advance_confirmation(
    pending: Regime | None,
    count: int,
    candidate: Regime,
) -> tuple[Regime, int, bool]:
    next_count = count + 1 if pending == candidate else 1
    return candidate, next_count, next_count >= CONFIRMATION_BARS


def evaluate_visible_bar(
    state: AssemblyState,
    *,
    close: Decimal,
    visible_sma5: Decimal | None,
    flags: AssemblyFeatureFlags = AssemblyFeatureFlags(),
) -> AssemblyStep:
    """Evaluate one visible bar without prices from the future or portfolio state."""

    if visible_sma5 is None:
        return AssemblyStep(state=state, target_percent=None, transition="WARMUP")

    raw = baseline_raw_regime(close, visible_sma5)
    if not state.initialized:
        initial = AssemblyState(
            initialized=True,
            raw_regime=raw,
            hysteresis_regime=raw,
            final_strategy_state=raw,
            holding_age=1 if raw == "ON" else 0,
        )
        return AssemblyStep(
            state=initial,
            target_percent=target_for_state(raw),
            transition="INITIALIZED",
        )

    assert state.hysteresis_regime is not None
    assert state.final_strategy_state is not None
    filtered = (
        hysteresis_regime(state.hysteresis_regime, close, visible_sma5)
        if flags.h4_turnover_hysteresis
        else raw
    )
    working = replace(
        state,
        raw_regime=raw,
        hysteresis_regime=filtered,
    )

    if working.latched_exit_request:
        working, cancelled = _process_latched_exit(working, filtered, flags)
        if cancelled:
            return _remain_on(working, "EXIT_LATCH_CANCELLED")
        if (
            working.latched_exit_request
            and filtered == "OFF"
            and (
                not flags.h2_holding_constraint
                or working.holding_age >= MINIMUM_HOLDING_BARS
            )
        ):
            return _exit(working)
        return _remain_on(working, "NONE")

    requested, working = _confirmed_request(working, filtered, flags)
    if requested is None:
        return _unchanged(working)
    if requested == "ON":
        return _enter(working)
    if not flags.h2_holding_constraint or working.holding_age >= MINIMUM_HOLDING_BARS:
        return _exit(working)
    latched = replace(
        working,
        persistence_pending_state=None,
        persistence_count=0,
        latched_exit_request=True,
    )
    return _remain_on(latched, "EXIT_LATCHED")


def _confirmed_request(
    state: AssemblyState,
    candidate: Regime,
    flags: AssemblyFeatureFlags,
) -> tuple[Regime | None, AssemblyState]:
    assert state.final_strategy_state is not None
    if candidate == state.final_strategy_state:
        return None, replace(
            state,
            persistence_pending_state=None,
            persistence_count=0,
        )
    if not flags.h1_signal_persistence:
        return candidate, replace(
            state,
            persistence_pending_state=None,
            persistence_count=0,
        )
    pending, count, confirmed = _advance_confirmation(
        state.persistence_pending_state,
        state.persistence_count,
        candidate,
    )
    advanced = replace(
        state,
        persistence_pending_state=pending,
        persistence_count=count,
    )
    if not confirmed:
        return None, advanced
    return candidate, replace(
        advanced,
        persistence_pending_state=None,
        persistence_count=0,
    )


def _process_latched_exit(
    state: AssemblyState,
    candidate: Regime,
    flags: AssemblyFeatureFlags,
) -> tuple[AssemblyState, bool]:
    if candidate == "OFF":
        return (
            replace(
                state,
                persistence_pending_state=None,
                persistence_count=0,
            ),
            False,
        )
    if not flags.h1_signal_persistence:
        return (
            replace(
                state,
                persistence_pending_state=None,
                persistence_count=0,
                latched_exit_request=False,
            ),
            True,
        )
    pending, count, confirmed = _advance_confirmation(
        state.persistence_pending_state,
        state.persistence_count,
        "ON",
    )
    advanced = replace(
        state,
        persistence_pending_state=pending,
        persistence_count=count,
    )
    if not confirmed:
        return advanced, False
    return (
        replace(
            advanced,
            persistence_pending_state=None,
            persistence_count=0,
            latched_exit_request=False,
        ),
        True,
    )


def _unchanged(state: AssemblyState) -> AssemblyStep:
    if state.final_strategy_state == "ON":
        return _remain_on(state, "NONE")
    off = replace(state, holding_age=0)
    return AssemblyStep(off, target_for_state("OFF"), "NONE")


def _remain_on(state: AssemblyState, transition: Transition) -> AssemblyStep:
    on = replace(state, final_strategy_state="ON", holding_age=state.holding_age + 1)
    return AssemblyStep(on, target_for_state("ON"), transition)


def _enter(state: AssemblyState) -> AssemblyStep:
    entered = replace(
        state,
        final_strategy_state="ON",
        holding_age=1,
        latched_exit_request=False,
        persistence_pending_state=None,
        persistence_count=0,
    )
    return AssemblyStep(entered, target_for_state("ON"), "OFF_TO_ON")


def _exit(state: AssemblyState) -> AssemblyStep:
    exited = replace(
        state,
        final_strategy_state="OFF",
        holding_age=0,
        latched_exit_request=False,
        persistence_pending_state=None,
        persistence_count=0,
    )
    return AssemblyStep(exited, target_for_state("OFF"), "ON_TO_OFF")
