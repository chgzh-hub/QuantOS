"""Create M2-06 governance artifacts without executing research."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from quantos.research.m1_engineering_closure_artifacts import M1EngineeringClosureStore
from quantos.research.strategy_assembly_architecture_artifacts import (
    StrategyAssemblyArchitectureStore,
)
from quantos.research.strategy_assembly_development_evaluation_artifacts import (
    StrategyAssemblyDevelopmentEvaluationStore,
)
from quantos.research.strategy_assembly_development_failure_artifacts import (
    StrategyAssemblyDevelopmentFailureStore,
)
from quantos.research.strategy_assembly_development_failure_models import (
    StrategyAssemblyDevelopmentExposureAudit,
    StrategyAssemblyDevelopmentFailedAttempt,
    StrategyAssemblyDevelopmentRecoveryDecision,
)
from quantos.research.strategy_assembly_development_protocol_artifacts import (
    StrategyAssemblyDevelopmentProtocolStore,
)
from quantos.research.strategy_assembly_failure_synthesis_artifacts import (
    StrategyAssemblyFailureSynthesisStore,
)
from quantos.research.strategy_assembly_failure_synthesis_models import (
    AMENDMENT_HASH,
    ARCHITECTURE_DECISION_HASH,
    BASE_GIT_HEAD,
    EFFECTIVE_PROTOCOL_HASH,
    EXPOSURE_AUDIT_HASH,
    FAILED_ATTEMPT_HASH,
    HANDOFF_HASH,
    M2_05_CODE_PROVENANCE_HASH,
    ORIGINAL_PROTOCOL_HASH,
    RECOVERY_DECISION_HASH,
    SEMANTIC_SPECIFICATION_HASH,
    StrategyAssemblyDevelopmentFailureSynthesis,
    StrategyAssemblyNewResearchDesign,
)
from quantos.research.strategy_assembly_redundancy_amendment_artifacts import (
    StrategyAssemblyRedundancyAmendmentStore,
)

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M1_48_ROOT = RESEARCH_ROOT / "m1-48"
M2_01_ROOT = RESEARCH_ROOT / "m2-01"
M2_02_ROOT = RESEARCH_ROOT / "m2-02"
M2_04_ROOT = RESEARCH_ROOT / "m2-04"
M2_05_ROOT = RESEARCH_ROOT / "m2-05"
M2_05R_ROOT = RESEARCH_ROOT / "m2-05r"
M2_06_ROOT = RESEARCH_ROOT / "m2-06"


def _git_head() -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _year_2027_metadata_count() -> int:
    manifest = json.loads((DATA_ROOT / "manifest.json").read_text())
    files = manifest.get("files")
    if not isinstance(files, list):
        raise RuntimeError("Local metadata manifest is malformed.")
    return sum(
        1
        for item in files
        if isinstance(item, dict) and item.get("partition_year") == 2027
    )


def _snapshot_count() -> int:
    return len(tuple((DATA_ROOT / "snapshots").glob("*/snapshot.json")))


def _verify_authorities() -> None:
    handoff = M1EngineeringClosureStore(M1_48_ROOT).load_handoff()
    architecture = StrategyAssemblyArchitectureStore(M2_01_ROOT)
    protocol = StrategyAssemblyDevelopmentProtocolStore(M2_02_ROOT).load()
    amendments = StrategyAssemblyRedundancyAmendmentStore(M2_04_ROOT)
    if (
        handoff.handoff_hash != HANDOFF_HASH
        or architecture.load_decision().decision_hash
        != ARCHITECTURE_DECISION_HASH
        or architecture.load_specification().specification_hash
        != SEMANTIC_SPECIFICATION_HASH
        or protocol.protocol_hash != ORIGINAL_PROTOCOL_HASH
        or amendments.load_amendment().amendment_hash != AMENDMENT_HASH
        or amendments.load_effective_protocol().effective_protocol_hash
        != EFFECTIVE_PROTOCOL_HASH
    ):
        raise RuntimeError("M2-06 authority chain changed.")


def _load_failed_authority() -> tuple[
    StrategyAssemblyDevelopmentFailureStore,
    StrategyAssemblyDevelopmentFailedAttempt,
    StrategyAssemblyDevelopmentExposureAudit,
    StrategyAssemblyDevelopmentRecoveryDecision,
]:
    store = StrategyAssemblyDevelopmentFailureStore(M2_05R_ROOT)
    failed = store.load_failed_attempt()
    exposure = store.load_exposure_audit()
    recovery = store.load_recovery_decision()
    if (
        not store.is_complete()
        or failed.failed_attempt_hash != FAILED_ATTEMPT_HASH
        or failed.code_provenance_hash != M2_05_CODE_PROVENANCE_HASH
        or failed.strategy_version_status != "TESTING"
        or exposure.exposure_audit_hash != EXPOSURE_AUDIT_HASH
        or exposure.exposure_classification
        != "ASSEMBLY_DEVELOPMENT_EXPOSURE_UNCERTAIN"
        or recovery.recovery_decision_hash != RECOVERY_DECISION_HASH
        or recovery.recovery_eligibility != "NOT_ELIGIBLE_FOR_CLEAN_RETRY"
        or store.recovery_eligibility_path.exists()
    ):
        raise RuntimeError("M2-05R governance evidence changed.")
    return store, failed, exposure, recovery


def synthesize_failure() -> dict[str, object]:
    os.environ.pop("QUANTOS_TIINGO_API_TOKEN", None)
    os.environ.pop("QUANTOS_ALPHA_VANTAGE_API_KEY", None)
    if _git_head() != BASE_GIT_HEAD:
        raise RuntimeError("M2-06 Git baseline changed.")
    _verify_authorities()
    if _year_2027_metadata_count() != 0:
        raise RuntimeError("2027 metadata exists; fail closed.")
    if not StrategyAssemblyDevelopmentEvaluationStore(M2_05_ROOT).is_empty():
        raise RuntimeError("M2-05 Evaluation or Replay unexpectedly exists.")

    failure_store, failed, exposure, recovery = _load_failed_authority()
    failure_bytes = tuple(
        path.read_bytes()
        for path in (
            failure_store.failed_attempt_path,
            failure_store.exposure_audit_path,
            failure_store.recovery_decision_path,
        )
    )
    snapshots_before = _snapshot_count()
    store = StrategyAssemblyFailureSynthesisStore(M2_06_ROOT)
    if not store.is_empty():
        raise RuntimeError("M2-06 evidence already exists; replacement prohibited.")

    synthesis = StrategyAssemblyDevelopmentFailureSynthesis.create(
        failed, exposure, recovery
    )
    store.write_synthesis(synthesis)
    design = StrategyAssemblyNewResearchDesign.create(synthesis)
    store.write_design(design)

    if (
        _snapshot_count() != snapshots_before
        or _year_2027_metadata_count() != 0
        or failure_bytes
        != tuple(
            path.read_bytes()
            for path in (
                failure_store.failed_attempt_path,
                failure_store.exposure_audit_path,
                failure_store.recovery_decision_path,
            )
        )
    ):
        raise RuntimeError("M2-06 preservation or zero-execution gate failed.")
    final_synthesis = store.load_synthesis()
    final_design = store.load_design()
    return {
        "status": "succeeded",
        "synthesis_hash": final_synthesis.synthesis_hash,
        "design_hash": final_design.design_hash,
        "empirical_evidence_state": final_synthesis.empirical_evidence_state,
        "selected_candidate": None,
        "research_cycle": final_design.research_cycle_state,
        "engineering_cycle": final_design.engineering_cycle_state,
        "c4_state": final_design.structural_reference_state,
        "strategy_runs": 0,
        "backtests": 0,
        "metrics": 0,
        "replay": 0,
        "provider_calls": 0,
        "snapshot_delta": 0,
        "approval_delta": 0,
        "paper_live": 0,
        "validation_performance_access": 0,
        "year_2027_access": 0,
    }


def main() -> int:
    try:
        result = synthesize_failure()
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
