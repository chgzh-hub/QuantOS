"""Freeze M1-47 program synthesis and closure without research execution."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

from quantos.research.economic_carry_failed_validation_closure_artifacts import (
    EconomicCarryFailedValidationClosureStore,
)
from quantos.research.exposure_control_readiness_artifacts import (
    ExposureControlClosureReadinessStore,
)
from quantos.research.holding_constraint_evidence_synthesis_artifacts import (
    HoldingConstraintEvidenceSynthesisStore,
)
from quantos.research.holding_constraint_readiness_artifacts import (
    HypothesisClosureReadinessStore,
)
from quantos.research.hypothesis3_closure_hypothesis4_readiness_artifacts import (
    Hypothesis3ClosureHypothesis4ReadinessStore,
)
from quantos.research.m1_program_closure_artifacts import (
    M1ResearchProgramClosureStore,
)
from quantos.research.m1_program_closure_models import (
    LEDGER_HASH,
    M1ResearchProgramClosure,
    M1ResearchProgramSynthesis,
    authority_records,
)
from quantos.research.post_holdout_hypotheses_artifacts import (
    ResearchHypothesisArtifactStore,
)
from quantos.research.signal_persistence_evidence_synthesis_artifacts import (
    SignalPersistenceEvidenceSynthesisStore,
)
from quantos.research.turnover_control_closure_hypothesis5_readiness_artifacts import (
    TurnoverControlClosureHypothesis5ReadinessStore,
)
from quantos.research.turnover_control_evidence_synthesis_artifacts import (
    TurnoverControlEvidenceSynthesisStore,
)

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_ROOT = ROOT / "data" / "parquet" / "research"
M1_16_ROOT = RESEARCH_ROOT / "m1-16"
M1_22_ROOT = RESEARCH_ROOT / "m1-22"
M1_23_ROOT = RESEARCH_ROOT / "m1-23"
M1_28_ROOT = RESEARCH_ROOT / "m1-28"
M1_29_ROOT = RESEARCH_ROOT / "m1-29"
M1_33_ROOT = RESEARCH_ROOT / "m1-33"
M1_39_ROOT = RESEARCH_ROOT / "m1-39"
M1_40_ROOT = RESEARCH_ROOT / "m1-40"
M1_46_ROOT = RESEARCH_ROOT / "m1-46"
M1_47_ROOT = RESEARCH_ROOT / "m1-47"
INITIAL_HEAD = "9733338130f3e9dfc08fb512a103659b0453a05a"


def _git_head() -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _research_metadata() -> tuple[tuple[str, int, int, str], ...]:
    rows: list[tuple[str, int, int, str]] = []
    for path in RESEARCH_ROOT.rglob("*"):
        if not path.is_file() or path.is_relative_to(M1_47_ROOT):
            continue
        stat = path.stat()
        rows.append(
            (
                path.relative_to(RESEARCH_ROOT).as_posix(),
                stat.st_size,
                stat.st_mtime_ns,
                hashlib.sha256(path.read_bytes()).hexdigest(),
            )
        )
    return tuple(sorted(rows))


def _assert_authorities() -> None:
    expected = {item.hypothesis: item for item in authority_records()}
    ledger = ResearchHypothesisArtifactStore(M1_16_ROOT).load()
    h1_synthesis = SignalPersistenceEvidenceSynthesisStore(M1_22_ROOT).load()
    h1_closure = HypothesisClosureReadinessStore(M1_23_ROOT).load_closure()
    h2_synthesis = HoldingConstraintEvidenceSynthesisStore(M1_28_ROOT).load()
    h2_closure = ExposureControlClosureReadinessStore(M1_29_ROOT).load_closure()
    h3_closure = Hypothesis3ClosureHypothesis4ReadinessStore(M1_33_ROOT).load_closure()
    h4_synthesis = TurnoverControlEvidenceSynthesisStore(M1_39_ROOT).load()
    h4_closure = TurnoverControlClosureHypothesis5ReadinessStore(
        M1_40_ROOT
    ).load_closure()
    h5_store = EconomicCarryFailedValidationClosureStore(M1_46_ROOT)
    h5_synthesis = h5_store.load_synthesis()
    h5_closure = h5_store.load_closure()

    if ledger.ledger_hash != LEDGER_HASH:
        raise RuntimeError("M1-47 Research Ledger identity changed.")
    if tuple(item.hypothesis_hash for item in ledger.hypotheses) != tuple(
        item.hypothesis_hash for item in authority_records()
    ):
        raise RuntimeError("M1-47 hypothesis identities changed.")

    if (
        h1_synthesis.hypothesis_hash != expected["H1"].hypothesis_hash
        or h1_synthesis.development_protocol_hash
        != expected["H1"].development_protocol_hash
        or h1_synthesis.development_evaluation_hash
        != expected["H1"].development_evaluation_hash
        or h1_synthesis.validation_protocol_hash
        != expected["H1"].validation_protocol_hash
        or h1_synthesis.validation_evaluation_hash
        != expected["H1"].validation_evaluation_hash
        or h1_synthesis.synthesis_hash != expected["H1"].synthesis_hash
        or h1_synthesis.selected_candidate != 2
        or h1_synthesis.mechanism_replication.development_supported_count != 3
        or h1_synthesis.mechanism_replication.validation_supported_count != 3
        or h1_synthesis.mechanism_replication.state != "REPLICATED"
        or h1_closure.closure_hash != expected["H1"].closure_hash
        or h1_closure.closure_state != expected["H1"].final_research_state
        or h1_closure.candidate_2_confirmation_bars != 2
    ):
        raise RuntimeError("M1-47 H1 authority changed.")

    if (
        h2_synthesis.hypothesis_hash != expected["H2"].hypothesis_hash
        or h2_synthesis.development_protocol_hash
        != expected["H2"].development_protocol_hash
        or h2_synthesis.development_evaluation_hash
        != expected["H2"].development_evaluation_hash
        or h2_synthesis.validation_protocol_hash
        != expected["H2"].validation_protocol_hash
        or h2_synthesis.validation_evaluation_hash
        != expected["H2"].validation_evaluation_hash
        or h2_synthesis.synthesis_hash != expected["H2"].synthesis_hash
        or h2_synthesis.selected_candidate != 2
        or h2_synthesis.mechanism_replication.development_supported_count != 3
        or h2_synthesis.mechanism_replication.validation_supported_count != 3
        or h2_synthesis.mechanism_replication.state != "REPLICATED"
        or h2_closure.closure_hash != expected["H2"].closure_hash
        or h2_closure.closure_state != expected["H2"].final_research_state
        or h2_closure.candidate_2_minimum_holding_bars != 2
    ):
        raise RuntimeError("M1-47 H2 authority changed.")

    if (
        h3_closure.hypothesis_hash != expected["H3"].hypothesis_hash
        or h3_closure.semantic_specification_hash
        != expected["H3"].semantic_specification_hash
        or h3_closure.development_protocol_hash
        != expected["H3"].development_protocol_hash
        or h3_closure.development_evaluation_hash
        != expected["H3"].development_evaluation_hash
        or h3_closure.closure_hash != expected["H3"].closure_hash
        or h3_closure.closure_state != expected["H3"].final_research_state
        or h3_closure.selected_candidate != "NONE"
        or h3_closure.validation_strategy_runs != 0
    ):
        raise RuntimeError("M1-47 H3 authority changed.")

    if (
        h4_synthesis.hypothesis_hash != expected["H4"].hypothesis_hash
        or h4_synthesis.semantic_specification_hash
        != expected["H4"].semantic_specification_hash
        or h4_synthesis.development_protocol_hash
        != expected["H4"].development_protocol_hash
        or h4_synthesis.development_evaluation_hash
        != expected["H4"].development_evaluation_hash
        or h4_synthesis.validation_protocol_hash
        != expected["H4"].validation_protocol_hash
        or h4_synthesis.validation_evaluation_hash
        != expected["H4"].validation_evaluation_hash
        or h4_synthesis.synthesis_hash != expected["H4"].synthesis_hash
        or h4_synthesis.selected_candidate_bps != 25
        or h4_synthesis.development_supported_count != 3
        or h4_synthesis.validation_supported_count != 3
        or h4_synthesis.mechanism_replication_state != "MECHANISM_REPLICATED"
        or h4_closure.closure_hash != expected["H4"].closure_hash
        or h4_closure.closure_state != expected["H4"].final_research_state
        or h4_closure.validation_classification != "HYPOTHESIS_SPECIFIC_VALIDATION"
    ):
        raise RuntimeError("M1-47 H4 authority changed.")

    if (
        h5_synthesis.hypothesis_hash != expected["H5"].hypothesis_hash
        or h5_synthesis.semantic_specification_hash
        != expected["H5"].semantic_specification_hash
        or h5_synthesis.development_protocol_hash
        != expected["H5"].development_protocol_hash
        or h5_synthesis.development_evaluation_hash
        != expected["H5"].development_evaluation_hash
        or h5_synthesis.validation_protocol_hash
        != expected["H5"].validation_protocol_hash
        or h5_synthesis.synthesis_hash != expected["H5"].synthesis_hash
        or h5_synthesis.development_selected_candidate != 1
        or h5_synthesis.validation_research_conclusion != "NONE"
        or h5_synthesis.mechanism_evidence_state
        != "DEVELOPMENT_SUPPORTED_VALIDATION_INVALIDATED"
        or h5_closure.closure_hash != expected["H5"].closure_hash
        or h5_closure.current_cycle_closure_state != expected["H5"].final_research_state
        or h5_closure.clean_retry_allowed
        or h5_closure.grace_2_rescue_allowed
    ):
        raise RuntimeError("M1-47 H5 authority changed.")

    if any(
        state != "NOT_FETCHED / NOT_OBSERVED"
        for state in (
            h1_closure.year_2027_state,
            h2_closure.year_2027_state,
            h3_closure.year_2027_state,
            h4_closure.year_2027_state,
            h5_closure.year_2027_state,
        )
    ):
        raise RuntimeError("M1-47 future holdout authority changed.")

    year_states = {
        item.year: f"{item.data_state.value} / {item.observation_state.value}"
        for item in ledger.contamination_map.years
    }
    if year_states != {
        2022: "OBSERVED / DEVELOPMENT",
        2023: "OBSERVED / VALIDATION",
        2024: "OBSERVED / OOS",
        2025: "EVALUATED / STRICT_HOLDOUT_CONSUMED",
        2026: "CONTAMINATED / PARTIALLY_EVALUATED",
        2027: "NOT_FETCHED / NOT_OBSERVED",
    }:
        raise RuntimeError("M1-47 contamination authority changed.")


def close_m1_research_program() -> dict[str, object]:
    if _git_head() != INITIAL_HEAD:
        raise RuntimeError("M1-47 Git baseline changed.")
    store = M1ResearchProgramClosureStore(M1_47_ROOT)
    if not store.is_empty():
        raise RuntimeError("M1-47 artifacts exist; replacement is prohibited.")
    prior_artifacts = _research_metadata()
    _assert_authorities()

    synthesis = M1ResearchProgramSynthesis.create()
    store.write_synthesis(synthesis)
    closure = M1ResearchProgramClosure.create(synthesis)
    store.write_closure(closure)

    if _research_metadata() != prior_artifacts:
        raise RuntimeError("M1-47 changed an upstream research artifact.")
    final_synthesis = store.load_synthesis()
    final_closure = store.load_closure()
    return {
        "status": "succeeded",
        "program_synthesis_hash": final_synthesis.synthesis_hash,
        "program_closure_hash": final_closure.closure_hash,
        "m1_program_state": final_closure.m1_program_state,
        "active_m1_hypotheses": 0,
        "assembly_eligible": list(final_closure.assembly_eligible_mechanisms),
        "ineligible": list(final_closure.ineligible_mechanisms),
        "research_only": list(final_closure.research_only_mechanisms),
        "strategy_runs": 0,
        "benchmark_runs": 0,
        "backtests": 0,
        "replay": 0,
        "accounting_runs": 0,
        "metrics": 0,
        "provider_calls": 0,
        "snapshot_delta": 0,
        "strategy_version_delta": 0,
        "approval_delta": 0,
        "production_side_effects": 0,
        "year_2027_access": 0,
        "year_2027_state": final_closure.year_2027_state,
    }


def main() -> int:
    try:
        result = close_m1_research_program()
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
