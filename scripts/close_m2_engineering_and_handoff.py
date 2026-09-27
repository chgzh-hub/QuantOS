"""Close M2 engineering and freeze the M3 Portfolio/Risk handoff."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from quantos.research.m1_engineering_closure_artifacts import (
    M1EngineeringClosureStore,
)
from quantos.research.m2_engineering_closure_artifacts import (
    M2EngineeringClosureStore,
)
from quantos.research.m2_engineering_closure_models import (
    M1_TO_M2_HANDOFF_HASH,
    M2_01_DECISION_HASH,
    M2_01_SEMANTIC_SPECIFICATION_HASH,
    M2_02_ORIGINAL_PROTOCOL_HASH,
    M2_04_AMENDMENT_HASH,
    M2_04_EFFECTIVE_PROTOCOL_HASH,
    M2_05R_EXPOSURE_AUDIT_HASH,
    M2_05R_RECOVERY_DECISION_HASH,
    M2_06_FAILURE_SYNTHESIS_HASH,
    M2_06_NEW_RESEARCH_DESIGN_HASH,
    M2_07_ENGINEERING_PROVENANCE_HASH,
    M2_07_HARDENING_HASH,
    M2_07_REPAIR_HASH,
    M2ToM3PortfolioRiskHandoff,
    StrategyAssemblyEngineeringClosure,
)
from quantos.research.strategy_assembly_architecture_artifacts import (
    StrategyAssemblyArchitectureStore,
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

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M2_08_ROOT = RESEARCH_ROOT / "m2-08"
INITIAL_HEAD = "8cc99e348c3b76051936032bb1d41b016644ca8a"


def _git_head() -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _assert_2027_untouched() -> None:
    """Read only the active market-data manifest, never price Parquet."""

    document = json.loads((DATA_ROOT / "manifest.json").read_text(encoding="utf-8"))
    files = document.get("files")
    if not isinstance(files, list):
        raise RuntimeError("Local market-data manifest is malformed.")
    if any(
        isinstance(item, dict) and item.get("partition_year") == 2027
        for item in files
    ):
        raise RuntimeError("2027 market-data metadata exists; fail closed.")


def _assert_authority() -> tuple[str, str, str]:
    m1_handoff = M1EngineeringClosureStore(
        RESEARCH_ROOT / "m1-48"
    ).load_handoff()
    architecture_store = StrategyAssemblyArchitectureStore(RESEARCH_ROOT / "m2-01")
    decision = architecture_store.load_decision()
    specification = architecture_store.load_specification()
    protocol = StrategyAssemblyDevelopmentProtocolStore(
        RESEARCH_ROOT / "m2-02"
    ).load()
    amendment_store = StrategyAssemblyRedundancyAmendmentStore(
        RESEARCH_ROOT / "m2-04"
    )
    amendment = amendment_store.load_amendment()
    effective = amendment_store.load_effective_protocol()
    failure_store = StrategyAssemblyDevelopmentFailureStore(
        RESEARCH_ROOT / "m2-05r"
    )
    exposure = failure_store.load_exposure_audit()
    recovery = failure_store.load_recovery_decision()
    synthesis_store = StrategyAssemblyFailureSynthesisStore(
        RESEARCH_ROOT / "m2-06"
    )
    synthesis = synthesis_store.load_synthesis()
    design = synthesis_store.load_design()
    engineering_store = StrategyAssemblyRuntimeEngineeringStore(
        RESEARCH_ROOT / "m2-07"
    )
    repair = engineering_store.load_repair()
    hardening = engineering_store.load_hardening()

    actual = (
        m1_handoff.handoff_hash,
        decision.decision_hash,
        specification.specification_hash,
        protocol.protocol_hash,
        amendment.amendment_hash,
        effective.effective_protocol_hash,
        exposure.exposure_audit_hash,
        recovery.recovery_decision_hash,
        synthesis.synthesis_hash,
        design.design_hash,
        repair.repaired_code_provenance,
        repair.repair_hash,
        hardening.hardening_hash,
    )
    expected = (
        M1_TO_M2_HANDOFF_HASH,
        M2_01_DECISION_HASH,
        M2_01_SEMANTIC_SPECIFICATION_HASH,
        M2_02_ORIGINAL_PROTOCOL_HASH,
        M2_04_AMENDMENT_HASH,
        M2_04_EFFECTIVE_PROTOCOL_HASH,
        M2_05R_EXPOSURE_AUDIT_HASH,
        M2_05R_RECOVERY_DECISION_HASH,
        M2_06_FAILURE_SYNTHESIS_HASH,
        M2_06_NEW_RESEARCH_DESIGN_HASH,
        M2_07_ENGINEERING_PROVENANCE_HASH,
        M2_07_REPAIR_HASH,
        M2_07_HARDENING_HASH,
    )
    if actual != expected:
        raise RuntimeError("M2-08 authority chain differs; fail closed.")
    if (
        design.research_cycle_state != "M2_ASSEMBLY_RESEARCH_CYCLE_1_CLOSED"
        or synthesis.empirically_selected_assembly_candidate != "NONE"
        or hardening.c4_state != "ENGINEERING_REFERENCE_ONLY"
        or repair.runtime_engineering_state
        != "ASSEMBLY_RUNTIME_ENGINEERING_HARDENED"
    ):
        raise RuntimeError("M2 research or engineering state differs; fail closed.")
    return (
        repair.repaired_code_provenance,
        repair.repair_hash,
        hardening.hardening_hash,
    )


def close_m2_engineering_and_handoff() -> dict[str, object]:
    if _git_head() != INITIAL_HEAD:
        raise RuntimeError("M2-08 Git baseline changed.")
    _assert_2027_untouched()
    provenance_hash, repair_hash, hardening_hash = _assert_authority()

    closure = StrategyAssemblyEngineeringClosure.create(
        engineering_provenance_hash=provenance_hash,
        repair_hash=repair_hash,
        hardening_hash=hardening_hash,
    )
    handoff = M2ToM3PortfolioRiskHandoff.create(closure)
    store = M2EngineeringClosureStore(M2_08_ROOT)
    if not store.is_empty() and not store.is_complete():
        raise RuntimeError("M2-08 contains a partial artifact set; fail closed.")
    store.write_closure(closure)
    store.write_handoff(handoff)
    final_closure = store.load_closure()
    final_handoff = store.load_handoff()
    _assert_2027_untouched()

    return {
        "status": "succeeded",
        "research_state": final_closure.research_state,
        "engineering_state": final_closure.engineering_state,
        "overall_state": final_closure.overall_state,
        "m3_readiness_state": final_handoff.m3_readiness_state,
        "closure_hash": final_closure.closure_hash,
        "handoff_hash": final_handoff.handoff_hash,
        "empirically_selected_assembly_candidate": None,
        "strategy_runs": 0,
        "backtests": 0,
        "metrics": 0,
        "replay_runs": 0,
        "provider_calls": 0,
        "snapshot_delta": 0,
        "production_domain_objects": 0,
        "future_2027_access": 0,
    }


def main() -> int:
    try:
        result = close_m2_engineering_and_handoff()
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
