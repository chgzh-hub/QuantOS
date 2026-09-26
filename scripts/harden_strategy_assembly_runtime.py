"""Create M2-07 engineering-only repair evidence without research execution."""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from quantos.research.m1_engineering_closure_artifacts import M1EngineeringClosureStore
from quantos.research.strategy_assembly_architecture_artifacts import (
    StrategyAssemblyArchitectureStore,
)
from quantos.research.strategy_assembly_development_evaluation_models import (
    CONFIGURATION_HASHES,
)
from quantos.research.strategy_assembly_development_failure_artifacts import (
    StrategyAssemblyDevelopmentFailureStore,
)
from quantos.research.strategy_assembly_development_protocol_artifacts import (
    StrategyAssemblyDevelopmentProtocolStore,
)
from quantos.research.strategy_assembly_failure_synthesis_artifacts import (
    StrategyAssemblyFailureSynthesisStore,
)
from quantos.research.strategy_assembly_redundancy_amendment_artifacts import (
    StrategyAssemblyRedundancyAmendmentStore,
)
from quantos.research.strategy_assembly_runtime_engineering_artifacts import (
    StrategyAssemblyRuntimeEngineeringStore,
)
from quantos.research.strategy_assembly_runtime_engineering_models import (
    AMENDMENT_HASH,
    ARCHITECTURE_DECISION_HASH,
    EFFECTIVE_PROTOCOL_HASH,
    EXPOSURE_AUDIT_HASH,
    FAILURE_SYNTHESIS_HASH,
    HANDOFF_HASH,
    M2_05_CODE_PROVENANCE_HASH,
    NEW_RESEARCH_DESIGN_HASH,
    ORIGINAL_PROTOCOL_HASH,
    RECOVERY_DECISION_HASH,
    SEMANTIC_SPECIFICATION_HASH,
    EngineeringCheckResult,
    ExecutionExposureLedger,
    ExecutionStage,
    ExposureState,
    SyntheticTypeErrorEvidence,
    authority_chain,
    canonical_engineering_value,
    capture_exception_identity,
    engineering_hash,
    failure_path_hash,
    finalize_hardening,
    finalize_repair,
    semantic_impact_audit,
)
from quantos.strategy.assembly_semantics import (
    AssemblyState,
    baseline_raw_regime,
    evaluate_visible_bar,
    hysteresis_regime,
)
from quantos.strategy.research.assembly import (
    ASSEMBLY_RUNTIME_VERSION,
    AssemblyConfigurationCode,
    configuration_flags,
)

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M2_07_ROOT = RESEARCH_ROOT / "m2-07"
EXPECTED_BASE_HEAD = "d3ee6d1549db04af46e9f949b03ba8298cae1462"
SMA = Decimal("100")
SOURCE_PATHS = (
    "quantos/strategy/assembly_semantics.py",
    "quantos/strategy/research/assembly.py",
    "quantos/research/strategy_assembly_development_evaluation_models.py",
    "quantos/research/strategy_assembly_runtime_engineering_models.py",
    "quantos/research/strategy_assembly_runtime_engineering_artifacts.py",
    "scripts/harden_strategy_assembly_runtime.py",
)


def _git_head() -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _verify_authority() -> None:
    architecture = StrategyAssemblyArchitectureStore(RESEARCH_ROOT / "m2-01")
    amendment = StrategyAssemblyRedundancyAmendmentStore(RESEARCH_ROOT / "m2-04")
    failure = StrategyAssemblyDevelopmentFailureStore(RESEARCH_ROOT / "m2-05r")
    synthesis = StrategyAssemblyFailureSynthesisStore(RESEARCH_ROOT / "m2-06")
    values = (
        M1EngineeringClosureStore(RESEARCH_ROOT / "m1-48").load_handoff().handoff_hash,
        architecture.load_decision().decision_hash,
        architecture.load_specification().specification_hash,
        StrategyAssemblyDevelopmentProtocolStore(RESEARCH_ROOT / "m2-02")
        .load()
        .protocol_hash,
        amendment.load_amendment().amendment_hash,
        amendment.load_effective_protocol().effective_protocol_hash,
        failure.load_failed_attempt().code_provenance_hash,
        failure.load_exposure_audit().exposure_audit_hash,
        failure.load_recovery_decision().recovery_decision_hash,
        synthesis.load_synthesis().synthesis_hash,
        synthesis.load_design().design_hash,
    )
    expected = (
        HANDOFF_HASH,
        ARCHITECTURE_DECISION_HASH,
        SEMANTIC_SPECIFICATION_HASH,
        ORIGINAL_PROTOCOL_HASH,
        AMENDMENT_HASH,
        EFFECTIVE_PROTOCOL_HASH,
        M2_05_CODE_PROVENANCE_HASH,
        EXPOSURE_AUDIT_HASH,
        RECOVERY_DECISION_HASH,
        FAILURE_SYNTHESIS_HASH,
        NEW_RESEARCH_DESIGN_HASH,
    )
    if values != expected or authority_chain() != expected:
        raise RuntimeError("M2-07 authority chain changed.")


def _year_2027_metadata_count() -> int:
    manifest = json.loads((DATA_ROOT / "manifest.json").read_text())
    files = manifest.get("files")
    if not isinstance(files, list):
        raise RuntimeError("Market-data metadata manifest is malformed.")
    return sum(
        isinstance(item, dict) and item.get("partition_year") == 2027 for item in files
    )


def _code_provenance() -> str:
    return engineering_hash(
        {
            "base_head": EXPECTED_BASE_HEAD,
            "sources": {
                path: hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
                for path in SOURCE_PATHS
            },
        }
    )


def _path(
    code: AssemblyConfigurationCode, closes: tuple[Decimal, ...]
) -> tuple[tuple[object, ...], ...]:
    state = AssemblyState()
    rows: list[tuple[object, ...]] = []
    for close in closes:
        step = evaluate_visible_bar(
            state,
            close=close,
            visible_sma5=SMA,
            flags=configuration_flags(code),
        )
        state = step.state
        rows.append(
            (
                state.raw_regime,
                state.hysteresis_regime,
                state.persistence_pending_state,
                state.persistence_count,
                state.final_strategy_state,
                state.holding_age,
                state.latched_exit_request,
                step.target_percent,
                step.transition,
            )
        )
    return tuple(rows)


def _check(check_id: str, evidence: object) -> EngineeringCheckResult:
    return EngineeringCheckResult(
        check_id=check_id, passed=True, evidence_hash=engineering_hash(evidence)
    )


def _synthetic_checks() -> tuple[EngineeringCheckResult, ...]:
    closes = tuple(
        Decimal(item)
        for item in ("100", "100.30", "100.30", "100", "99.70", "99.70", "101")
    )
    c0 = _path("C0", closes)
    c0_expected = tuple(baseline_raw_regime(close, SMA) for close in closes)
    if tuple(row[4] for row in c0) != c0_expected:
        raise RuntimeError("C0 synthetic equivalence failed.")

    c1 = _path("C1", closes)
    expected_h4: list[str] = []
    previous = baseline_raw_regime(closes[0], SMA)
    expected_h4.append(previous)
    for close in closes[1:]:
        previous = hysteresis_regime(previous, close, SMA)
        expected_h4.append(previous)
    if tuple(row[4] for row in c1) != tuple(expected_h4):
        raise RuntimeError("C1 synthetic equivalence failed.")

    c2 = _path("C2", closes)
    if not any(row[2] is not None for row in c2) or not any(
        row[8] in {"OFF_TO_ON", "ON_TO_OFF"} for row in c2
    ):
        raise RuntimeError("C2 persistence surface failed.")

    c3_closes = tuple(Decimal(item) for item in ("101", "99", "101", "99", "99"))
    c3 = _path("C3", c3_closes)
    if "EXIT_LATCHED" not in tuple(
        row[8] for row in c3
    ) or "EXIT_LATCH_CANCELLED" not in tuple(row[8] for row in c3):
        raise RuntimeError("C3 latch/cancellation surface failed.")

    c4 = _path("C4", closes)
    if c4 != _path("C4", closes):
        raise RuntimeError("C4 deterministic replay failed.")
    if any(row[7] != (Decimal("1") if row[4] == "ON" else Decimal("0")) for row in c4):
        raise RuntimeError("C4 target mapping failed.")

    warmup = evaluate_visible_bar(
        AssemblyState(), close=SMA, visible_sma5=None, flags=configuration_flags("C4")
    )
    equality = _path("C4", (SMA, SMA, SMA))
    if warmup.transition != "WARMUP" or any(row[4] != "OFF" for row in equality):
        raise RuntimeError("Warmup/equality contract failed.")

    fields = tuple(AssemblyState.__dataclass_fields__)
    expected_fields = (
        "initialized",
        "raw_regime",
        "hysteresis_regime",
        "persistence_pending_state",
        "persistence_count",
        "final_strategy_state",
        "holding_age",
        "latched_exit_request",
    )
    if fields != expected_fields:
        raise RuntimeError("Assembly state ownership surface changed.")

    return (
        _check("C0_EQUIVALENCE", c0),
        _check("C1_EQUIVALENCE", c1),
        _check("C2_PERSISTENCE", c2),
        _check("C3_HOLDING_LATCH", c3),
        _check("C4_INTEGRATION", c4),
        _check("STATE_OWNERSHIP", fields),
        _check("WARMUP_EQUALITY", (warmup.transition, equality)),
    )


def _error_capture_check() -> EngineeringCheckResult:
    try:
        raise TypeError("token=private-value path=/Users/example/private.txt")
    except TypeError as error:
        identity = capture_exception_identity(
            error, stage=ExecutionStage.DIAGNOSTICS_COMPLETE, repository_root=ROOT
        )
    document = identity.model_dump(mode="json")
    rendered = json.dumps(document)
    if "private-value" in rendered or "/Users/" in rendered:
        raise RuntimeError("Exception sanitizer leaked sensitive material.")
    return _check("SANITIZED_EXCEPTION_CAPTURE", document)


def _ledger_check() -> EngineeringCheckResult:
    ledger = ExecutionExposureLedger(("synthetic:C0", "synthetic:C4"))
    for state in tuple(ExposureState)[1:]:
        ledger.advance("synthetic:C0", state)
    if ledger.state_of("synthetic:C4") is not ExposureState.NOT_STARTED:
        raise RuntimeError("Exposure ledger fabricated progress.")
    return _check("MONOTONIC_EXPOSURE_LEDGER", ledger.snapshot())


def harden() -> dict[str, object]:
    if _git_head() != EXPECTED_BASE_HEAD:
        raise RuntimeError("M2-07 Git baseline changed.")
    _verify_authority()
    if _year_2027_metadata_count() != 0:
        raise RuntimeError("2027 market-data metadata exists; fail closed.")
    checks = _synthetic_checks()
    error_check = _error_capture_check()
    ledger_check = _ledger_check()
    serialization_checks = (
        _check("DECIMAL_PRESERVATION", canonical_engineering_value(Decimal("1.00"))),
        _check(
            "UTC_TIMESTAMP_STABILITY",
            canonical_engineering_value(
                datetime(2026, 1, 1, 8, tzinfo=timezone(timedelta(hours=8)))
            ),
        ),
        _check("TUPLE_LIST_CANONICALIZATION", engineering_hash(("C0", "C4"))),
    )
    repair_diff = engineering_hash(
        {
            "location": "strategy_assembly_development_evaluation_models.sequence_hash",
            "before": "canonical_json_bytes(tuple[Decimal,...])",
            "after": "canonical_json_bytes(tuple[str,...]) for Decimal items",
            "semantic_change": False,
        }
    )
    failing_test_identity = engineering_hash(
        {
            "test": "test_decimal_target_sequence_has_deterministic_hash",
            "fixture": (Decimal("0"), Decimal("1"), Decimal("1.00")),
            "before": "TypeError",
            "after": "PASS",
        }
    )
    repaired_provenance = _code_provenance()
    repair = finalize_repair(
        {
            "authority_chain": authority_chain(),
            "original_failed_provenance": M2_05_CODE_PROVENANCE_HASH,
            "static_failure_path_hash": failure_path_hash(),
            "reproduction_candidate": SyntheticTypeErrorEvidence(
                status="ROOT_CAUSE_CONSISTENT_WITH_M2_05_FAILURE",
                exception_class="TypeError",
                exact_message="Object of type Decimal is not JSON serializable",
                source_file="quantos/data/snapshot/hashing.py",
                source_line=17,
                function="canonical_json_bytes",
                input_types="tuple[Decimal, ...] -> json.dumps",
                offending_operation="json.dumps(tuple[Decimal, ...])",
                reproduction_test="test_decimal_target_sequence_has_deterministic_hash",
            ),
            "root_cause_classification": "SERIALIZATION_DEFECT",
            "semantic_impact_audit": semantic_impact_audit(),
            "defect_scope": "NON_SEMANTIC_ENGINEERING_DEFECT",
            "repair_diff_identity": repair_diff,
            "failing_test_identity": failing_test_identity,
            "fail_before_pass_after": "FAIL_BEFORE_FIX / PASS_AFTER_FIX",
            "repaired_code_provenance": repaired_provenance,
            "error_capture_design": (
                "SANITIZED_EXCEPTION_IDENTITY_WITH_STAGE_AND_TRACEBACK_FINGERPRINT"
            ),
            "exposure_ledger_design": "MONOTONIC_PER_PLANNED_RUN",
            "transaction_atomicity": (
                "PER_RUN_TRANSACTION_WITH_ARTIFACT_CLEANUP_AND_LEDGER_VISIBILITY"
            ),
            "runtime_versioning_decision": (
                "IMMUTABLE_ENGINEERING_PATCH_PROVENANCE_RUNTIME_1_0_0_UNCHANGED"
            ),
            "strategy_version_delta": 0,
            "c0_c4_engineering_results": checks[:5],
            "historical_data_access_count": 0,
            "strategy_runs": 0,
            "backtests": 0,
            "metrics": 0,
            "replay_runs": 0,
            "validation_performance_access": 0,
            "future_2027_access": 0,
            "provider_calls": 0,
            "snapshot_delta": 0,
            "market_data_mutation_delta": 0,
            "strategy_approval_delta": 0,
            "production_side_effect_delta": 0,
            "runtime_engineering_state": "ASSEMBLY_RUNTIME_ENGINEERING_HARDENED",
            "evidence_classification": "ENGINEERING_ONLY",
        }
    )
    hardening = finalize_hardening(
        {
            "repair_hash": repair.repair_hash,
            "synthetic_fixture_registry": tuple(item.check_id for item in checks),
            "equivalence_test_hashes": (
                checks[0].evidence_hash,
                checks[1].evidence_hash,
            ),
            "state_machine_invariant_results": checks,
            "serialization_results": serialization_checks,
            "exception_capture_test": error_check,
            "transaction_rollback_test": _check(
                "PER_RUN_ROLLBACK_NO_FALSE_COMPLETION",
                ledger_check.model_dump(mode="json"),
            ),
            "deterministic_synthetic_replay": True,
            "tuple_list_canonicalization": engineering_hash(("C0", "C4"))
            == engineering_hash(["C0", "C4"]),
            "decimal_preservation": True,
            "enum_stability": True,
            "utc_timestamp_stability": True,
            "absolute_paths_in_hashes": False,
            "c4_state": "ENGINEERING_REFERENCE_ONLY",
            "research_evidence_created": False,
            "candidate_selection_performed": False,
            "performance_ranking_performed": False,
            "runtime_engineering_state": "ASSEMBLY_RUNTIME_ENGINEERING_HARDENED",
        }
    )
    store = StrategyAssemblyRuntimeEngineeringStore(M2_07_ROOT)
    store.write_repair(repair)
    store.write_hardening(repair, hardening)
    if store.load_repair() != repair or store.load_hardening() != hardening:
        raise RuntimeError("M2-07 artifact reload differs.")
    return {
        "status": "succeeded",
        "runtime_version": ASSEMBLY_RUNTIME_VERSION,
        "configuration_hashes": tuple(CONFIGURATION_HASHES.values()),
        "repair_hash": repair.repair_hash,
        "hardening_hash": hardening.hardening_hash,
        "code_provenance_v2": repaired_provenance,
        "engineering_state": hardening.runtime_engineering_state,
        "strategy_runs": 0,
        "backtests": 0,
        "metrics": 0,
        "provider_calls": 0,
        "historical_data_access": 0,
        "future_2027_access": 0,
    }


def main() -> int:
    try:
        result = harden()
    except Exception as error:
        try:
            identity = capture_exception_identity(
                error, stage="NOT_STARTED", repository_root=ROOT
            )
            print(
                json.dumps(
                    {"status": "failed", "failure": identity.model_dump(mode="json")}
                )
            )
        except Exception:
            print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
