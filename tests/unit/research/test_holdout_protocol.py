"""Strict 2025 holdout protocol, reservation, and integrity tests."""

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from quantos.backtest import (
    CommissionModelType,
    CommissionSpec,
    ExecutionCostConfig,
    SlippageModelType,
    SlippageSpec,
)
from quantos.core.enums import PositionSizingMode
from quantos.research import (
    HOLDOUT_END,
    HOLDOUT_START,
    STRICT_HOLDOUT_HYPOTHESIS,
    HoldoutObservation,
    HoldoutObservationState,
    HoldoutProtocolArtifactStore,
    HoldoutReservationState,
    HoldoutRuntimeLock,
    StrictHoldoutResearchProtocol,
)
from quantos.research.exceptions import ResearchProtocolError

UTC = timezone.utc
GIT_COMMIT = "4f6ebb7a399000ad501e30b4374a32f0e6bcc5bb"
STRATEGY_VERSION_ID = UUID("00000000-0000-0000-0000-000000001801")
BENCHMARK_VERSION_ID = UUID("00000000-0000-0000-0000-000000001802")


def runtime_lock(
    runtime_id: str,
    *,
    version_id: UUID | None = None,
    parameters: tuple[tuple[str, str | int], ...] = (),
) -> HoldoutRuntimeLock:
    return HoldoutRuntimeLock(
        strategy_version_id=(
            version_id
            or (
                STRATEGY_VERSION_ID
                if runtime_id == "simple_trend_filter_target_percent"
                else BENCHMARK_VERSION_ID
            )
        ),
        strategy_specification_hash="a" * 64,
        strategy_code_hash="b" * 64,
        git_commit=GIT_COMMIT,
        runtime_id=runtime_id,
        runtime_version="1.0.0",
        runtime_parameter_hash="c" * 64,
        parameters=parameters,
    )


def protocol(
    *,
    strategy_version_id: UUID | None = None,
) -> StrictHoldoutResearchProtocol:
    costs = ExecutionCostConfig(
        commission=CommissionSpec(
            model_type=CommissionModelType.PROPORTIONAL,
            rate=Decimal("0.001"),
        ),
        slippage=SlippageSpec(
            model_type=SlippageModelType.BPS,
            bps=Decimal("5"),
        ),
    )
    return StrictHoldoutResearchProtocol.create(
        name="2025 SPY strict holdout",
        created_by="human:m1-12-preregistration",
        strategy=runtime_lock(
            "simple_trend_filter_target_percent",
            version_id=strategy_version_id,
            parameters=(("sma_period", 5), ("target_percent", "1")),
        ),
        benchmark=runtime_lock("fully_invested_buy_and_hold"),
        execution_costs=costs,
    )


def test_protocol_is_immutable_and_freezes_exact_2025_design() -> None:
    value = protocol()

    assert value.hypothesis == STRICT_HOLDOUT_HYPOTHESIS
    assert value.evaluation_start == HOLDOUT_START
    assert value.evaluation_end == HOLDOUT_END
    assert value.instrument.symbol == "SPY"
    assert value.instrument.exchange == "ARCX"
    assert value.strategy.runtime_id == "simple_trend_filter_target_percent"
    assert value.strategy.parameters == (
        ("sma_period", 5),
        ("target_percent", "1"),
    )
    assert value.benchmark.runtime_id == "fully_invested_buy_and_hold"
    assert value.position_sizing_mode is PositionSizingMode.TARGET_PERCENT
    assert value.position_sizing_version == 1
    assert value.execution_costs.commission.rate == Decimal("0.001")
    assert value.execution_costs.slippage.bps == Decimal("5")
    assert value.minimum_history_bars == 5
    with pytest.raises(ValidationError):
        setattr(value, "evaluation_start", datetime(2024, 1, 1, tzinfo=UTC))


def test_protocol_hash_ignores_only_descriptive_identity_and_is_deterministic() -> None:
    strategy_id = uuid4()
    first = protocol(strategy_version_id=strategy_id)
    second = protocol(strategy_version_id=strategy_id)

    assert first.protocol_id != second.protocol_id
    assert first.protocol_hash == second.protocol_hash


def test_protocol_rejects_behavioral_tampering() -> None:
    value = protocol()
    document = value.model_dump()
    document["position_sizing_version"] = 2

    with pytest.raises(ValidationError):
        StrictHoldoutResearchProtocol.model_validate(document)


def test_2025_reservation_is_idempotent_and_unobserved(tmp_path: Path) -> None:
    store = HoldoutProtocolArtifactStore(tmp_path)
    value = protocol()
    observed_2024 = HoldoutObservation(
        start=datetime(2024, 1, 1, tzinfo=UTC),
        end=HOLDOUT_START,
        state=HoldoutObservationState.EVALUATED,
    )

    first = store.reserve(value, observed_intervals=(observed_2024,))
    second = store.reserve(
        protocol(strategy_version_id=value.strategy.strategy_version_id)
    )

    assert first == second
    assert first.reservation.state is HoldoutReservationState.RESERVED_UNOBSERVED
    assert first.reservation.observation_state is HoldoutObservationState.NOT_FETCHED
    assert store.load() == first


def test_observed_2024_cannot_be_reserved_as_strictly_unseen(tmp_path: Path) -> None:
    store = HoldoutProtocolArtifactStore(tmp_path)
    value = protocol()
    observed_2024 = HoldoutObservation(
        start=datetime(2024, 1, 1, tzinfo=UTC),
        end=HOLDOUT_START,
        state=HoldoutObservationState.EVALUATED,
    )
    forced_2024 = value.model_copy(
        update={
            "evaluation_start": observed_2024.start,
            "evaluation_end": observed_2024.end,
        }
    )

    with pytest.raises(ResearchProtocolError, match="evaluated interval"):
        store.reserve(forced_2024, observed_intervals=(observed_2024,))


def test_conflicting_overlapping_reservation_fails_closed(tmp_path: Path) -> None:
    store = HoldoutProtocolArtifactStore(tmp_path)
    store.reserve(protocol())

    with pytest.raises(ResearchProtocolError, match="conflicting"):
        store.reserve(protocol(strategy_version_id=uuid4()))


def test_protocol_artifact_tampering_fails_integrity(tmp_path: Path) -> None:
    store = HoldoutProtocolArtifactStore(tmp_path)
    store.reserve(protocol())
    original = store.lock_path.read_text(encoding="utf-8")
    store.lock_path.write_text(
        original.replace("2025 SPY strict holdout", "tampered display name"),
        encoding="utf-8",
    )

    with pytest.raises(ResearchProtocolError, match="integrity"):
        store.load()
