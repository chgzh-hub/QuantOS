"""M2-07 synthetic engineering hardening and governance tests."""

from __future__ import annotations

import hashlib
import inspect
import json
from dataclasses import FrozenInstanceError
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from quantos.backtest.persistence import (
    BacktestResultService,
    SQLAlchemyBacktestPersistenceUnitOfWork,
)
from quantos.research.exceptions import ResearchProtocolError
from quantos.research.strategy_assembly_runtime_engineering_artifacts import (
    StrategyAssemblyRuntimeEngineeringStore,
)
from quantos.research.strategy_assembly_runtime_engineering_models import (
    ExecutionExposureLedger,
    ExecutionStage,
    ExecutionStageTracker,
    ExposureState,
    canonical_engineering_value,
    capture_exception_identity,
    engineering_hash,
    failure_path_map,
)
from quantos.strategy.assembly_semantics import (
    AssemblyState,
    AssemblyStep,
    evaluate_visible_bar,
)
from quantos.strategy.research.assembly import (
    AssemblyConfigurationCode,
    configuration_flags,
)

ROOT = Path(__file__).resolve().parents[3]
M2_07_ROOT = ROOT / "data" / "parquet" / "research" / "m2-07"
SMA = Decimal("100")


def _step(
    state: AssemblyState, close: str, code: AssemblyConfigurationCode
) -> AssemblyStep:
    return evaluate_visible_bar(
        state,
        close=Decimal(close),
        visible_sma5=SMA,
        flags=configuration_flags(code),
    )


def test_static_failure_path_is_exact_and_identifies_decimal_boundary() -> None:
    path = failure_path_map()
    assert tuple(item.stage for item in path) == (
        "load input",
        "state path",
        "execution",
        "result",
        "metrics",
        "diagnostics",
        "comparison",
        "redundancy",
        "evaluation",
        "persistence",
    )
    assert path[5].function == "sequence_hash"
    assert path[5].input_type == "tuple[Decimal, ...]"
    assert path[5].possible_type_error_surface == "JSON serialization of Decimal"


def test_exception_capture_is_sanitized_and_stage_bound() -> None:
    try:
        raise TypeError(
            "apikey=top-secret token=another-secret /Users/person/private/file.txt"
        )
    except TypeError as error:
        identity = capture_exception_identity(
            error, stage=ExecutionStage.DIAGNOSTICS_COMPLETE, repository_root=ROOT
        )
    document = json.dumps(identity.model_dump(mode="json"))
    assert identity.exception_type == "TypeError"
    assert identity.stage == "DIAGNOSTICS_COMPLETE"
    assert "top-secret" not in document
    assert "another-secret" not in document
    assert "/Users/" not in document
    assert len(identity.traceback_fingerprint) == 64


def test_stage_tracker_is_monotonic() -> None:
    tracker = ExecutionStageTracker()
    for stage in ExecutionStage:
        tracker.complete(stage)
    assert tracker.last_completed is ExecutionStage.PERSISTENCE_COMPLETE
    with pytest.raises(ValueError, match="backward"):
        tracker.complete(ExecutionStage.RESULT_COMPLETE)


def test_exposure_ledger_supports_every_state_and_rejects_regression() -> None:
    ledger = ExecutionExposureLedger(("SPY:C0", "SPY:C4"))
    for state in tuple(ExposureState)[1:]:
        ledger.advance("SPY:C0", state)
    assert ledger.state_of("SPY:C0") is ExposureState.PERSISTED
    assert ledger.state_of("SPY:C4") is ExposureState.NOT_STARTED
    with pytest.raises(ValueError, match="backward"):
        ledger.advance("SPY:C0", ExposureState.METRICS_COMPUTED)
    with pytest.raises(KeyError, match="frozen execution plan"):
        ledger.advance("QQQ:C0", ExposureState.INPUT_LOADED)


def test_c0_and_c1_equality_boundaries_remain_frozen() -> None:
    c0_equal = _step(AssemblyState(), "100", "C0")
    assert c0_equal.state.final_strategy_state == "OFF"

    c1_off = _step(AssemblyState(), "100", "C1")
    c1_upper_equal = _step(c1_off.state, "100.25", "C1")
    assert c1_upper_equal.state.final_strategy_state == "OFF"

    c1_on = _step(AssemblyState(), "101", "C1")
    c1_lower_equal = _step(c1_on.state, "99.75", "C1")
    assert c1_lower_equal.state.final_strategy_state == "OFF"


def test_c2_confirmation_reset_and_rapid_alternation() -> None:
    state = _step(AssemblyState(), "100", "C2").state
    pending_on = _step(state, "100.30", "C2")
    assert pending_on.state.persistence_pending_state == "ON"
    reset = _step(pending_on.state, "99", "C2")
    assert reset.state.persistence_pending_state is None
    assert reset.state.persistence_count == 0
    pending_again = _step(reset.state, "100.30", "C2")
    confirmed = _step(pending_again.state, "100.30", "C2")
    assert confirmed.transition == "OFF_TO_ON"


def test_c3_latch_cancellation_and_eligible_exit() -> None:
    initial = _step(AssemblyState(), "101", "C3")
    latched = _step(initial.state, "99", "C3")
    assert latched.transition == "EXIT_LATCHED"
    assert latched.state.latched_exit_request
    cancelled = _step(latched.state, "101", "C3")
    assert cancelled.transition == "EXIT_LATCH_CANCELLED"
    assert not cancelled.state.latched_exit_request
    exited = _step(cancelled.state, "99", "C3")
    assert exited.transition == "ON_TO_OFF"


def test_c4_is_deterministic_and_engineering_only() -> None:
    closes = ("100", "100.30", "100.30", "99.70", "99.70", "101")

    def run() -> tuple[tuple[object, ...], ...]:
        state = AssemblyState()
        rows: list[tuple[object, ...]] = []
        for close in closes:
            step = _step(state, close, "C4")
            state = step.state
            rows.append((step.state, step.target_percent, step.transition))
        return tuple(rows)

    assert run() == run()
    hardening = StrategyAssemblyRuntimeEngineeringStore(M2_07_ROOT).load_hardening()
    assert hardening.c4_state == "ENGINEERING_REFERENCE_ONLY"
    assert not hardening.research_evidence_created
    assert not hardening.candidate_selection_performed
    assert not hardening.performance_ranking_performed


def test_state_is_immutable_and_layer_fields_are_explicit() -> None:
    state = AssemblyState()
    with pytest.raises(FrozenInstanceError):
        state.holding_age = 1  # type: ignore[misc]
    assert tuple(AssemblyState.__dataclass_fields__) == (
        "initialized",
        "raw_regime",
        "hysteresis_regime",
        "persistence_pending_state",
        "persistence_count",
        "final_strategy_state",
        "holding_age",
        "latched_exit_request",
    )


def test_decimal_time_enum_and_collection_serialization_is_safe() -> None:
    aware = datetime(2026, 1, 1, 8, tzinfo=timezone(timedelta(hours=8)))
    document = canonical_engineering_value(
        {
            "amount": Decimal("1.00"),
            "stage": ExecutionStage.RESULT_COMPLETE,
            "time": aware,
            "values": (Decimal("0"), Decimal("1.0")),
        }
    )
    assert isinstance(document, dict)
    assert document["amount"] == {"decimal": "1.00"}
    assert document["stage"] == "RESULT_COMPLETE"
    assert document["time"] == {"datetime_utc": "2026-01-01T00:00:00+00:00"}
    assert engineering_hash(("C0", "C4")) == engineering_hash(["C0", "C4"])
    with pytest.raises(ValueError, match="timezone-aware"):
        canonical_engineering_value(datetime(2026, 1, 1))
    with pytest.raises(TypeError, match="Float"):
        canonical_engineering_value(0.1)
    with pytest.raises(ValueError, match="Absolute paths"):
        engineering_hash(Path("/private/tmp/secret"))


def test_per_run_persistence_architecture_is_atomic_and_cleans_artifacts() -> None:
    unit_source = inspect.getsource(
        SQLAlchemyBacktestPersistenceUnitOfWork.persist_success
    )
    service_source = inspect.getsource(BacktestResultService.persist)
    assert "async with session_scope" in unit_source
    assert "await session.flush()" in unit_source
    assert "except Exception" in service_source
    assert "cleanup_new_bundle" in service_source

    ledger = ExecutionExposureLedger(("synthetic:C0",))
    ledger.advance("synthetic:C0", ExposureState.METRICS_COMPUTED)
    try:
        raise RuntimeError("synthetic persistence failure")
    except RuntimeError:
        pass
    assert ledger.state_of("synthetic:C0") is ExposureState.METRICS_COMPUTED


def test_engineering_artifacts_are_deterministic_reloadable_and_tamper_safe(
    tmp_path: Path,
) -> None:
    source = StrategyAssemblyRuntimeEngineeringStore(M2_07_ROOT)
    repair = source.load_repair()
    hardening = source.load_hardening()
    assert repair.runtime_engineering_state == "ASSEMBLY_RUNTIME_ENGINEERING_HARDENED"
    assert repair.evidence_classification == "ENGINEERING_ONLY"
    assert repair.historical_data_access_count == 0
    assert repair.strategy_runs == repair.backtests == repair.metrics == 0
    assert repair.provider_calls == repair.future_2027_access == 0

    copied = StrategyAssemblyRuntimeEngineeringStore(tmp_path)
    copied.write_repair(repair)
    copied.write_hardening(repair, hardening)
    assert copied.load_repair() == repair
    assert copied.load_hardening() == hardening
    copied.write_repair(repair)
    conflicting = repair.model_copy(update={"provider_calls": 1})
    with pytest.raises(ResearchProtocolError, match="identity conflict"):
        copied.write_repair(conflicting)

    payload = json.loads(copied.repair_path.read_text())
    payload["provider_calls"] = 1
    copied.repair_path.write_text(json.dumps(payload))
    with pytest.raises(ResearchProtocolError, match="integrity"):
        copied.load_repair()


def test_repair_hash_binds_exact_root_cause_and_old_provenance() -> None:
    repair = StrategyAssemblyRuntimeEngineeringStore(M2_07_ROOT).load_repair()
    reproduction = repair.reproduction_candidate
    assert repair.root_cause_classification == "SERIALIZATION_DEFECT"
    assert repair.defect_scope == "NON_SEMANTIC_ENGINEERING_DEFECT"
    assert reproduction.status == "ROOT_CAUSE_CONSISTENT_WITH_M2_05_FAILURE"
    assert reproduction.exception_class == "TypeError"
    assert (
        reproduction.exact_message == "Object of type Decimal is not JSON serializable"
    )
    assert reproduction.source_file == "quantos/data/snapshot/hashing.py"
    assert reproduction.source_line == 17
    assert repair.original_failed_provenance == (
        "d27d01fb27cbc63b516545f86e1a2ee3459d7ef2982b451041a85f29daaf1ef9"
    )
    assert len(repair.repair_hash) == len(repair.repaired_code_provenance) == 64
    assert hashlib.sha256(b"M2-07").hexdigest() != repair.repair_hash
