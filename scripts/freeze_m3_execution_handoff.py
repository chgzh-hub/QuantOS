"""Freeze M3 engineering closure and M4 handoff artifacts without execution."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from quantos.recovery.artifacts import M3RecoveryArtifactStore
from quantos.risk.authorization_artifacts import M3RiskAuthorizationArtifactStore
from quantos.risk.execution_handoff_artifacts import (
    M3_06_ARCHITECTURE_HASH,
    M3_06_ELIGIBILITY_HASH,
    M3_06_EVALUATION_HASH,
    M3_07_ARCHITECTURE_HASH,
    M3_07_DECISION_HASH,
    M3_07_EVALUATION_HASH,
    M3_07_READINESS_HASH,
    M3ExecutionHandoffArtifactStore,
    create_m3_execution_handoff_artifacts,
)

ROOT = Path(__file__).resolve().parents[1]
GOVERNANCE_ROOT = ROOT / "data" / "parquet" / "governance"
M3_08_ROOT = GOVERNANCE_ROOT / "m3-08"
INITIAL_HEAD = "4adb01a726682817b7976e9e6bb2c56fa0457ccb"


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout.strip()


def _assert_authority() -> None:
    if (
        _git("branch", "--show-current") != "main"
        or _git("rev-parse", "HEAD") != INITIAL_HEAD
    ):
        raise RuntimeError("M3-08 Git authority differs; fail closed")
    m3_06 = M3RiskAuthorizationArtifactStore(GOVERNANCE_ROOT / "m3-06")
    if (
        m3_06.load_architecture().architecture_hash != M3_06_ARCHITECTURE_HASH
        or m3_06.load_evaluation().evaluation_hash != M3_06_EVALUATION_HASH
        or m3_06.load_decision().decision_hash != M3_06_ELIGIBILITY_HASH
    ):
        raise RuntimeError("M3-08 M3-06 authority differs; fail closed")
    architecture, evaluation, decision, readiness = M3RecoveryArtifactStore(
        GOVERNANCE_ROOT / "m3-07"
    ).load_all()
    if (
        architecture.architecture_hash != M3_07_ARCHITECTURE_HASH
        or evaluation.evaluation_hash != M3_07_EVALUATION_HASH
        or decision.decision_hash != M3_07_DECISION_HASH
        or readiness.readiness_hash != M3_07_READINESS_HASH
        or readiness.state != "M3_PORTFOLIO_RISK_RECOVERY_READY"
    ):
        raise RuntimeError("M3-08 M3-07 authority differs; fail closed")


def freeze_m3_execution_handoff() -> dict[str, object]:
    _assert_authority()
    values = create_m3_execution_handoff_artifacts()
    store = M3ExecutionHandoffArtifactStore(M3_08_ROOT)
    store.write_all(values)
    closure, handoff, decision, gaps = store.load_all()
    return {
        "status": "succeeded",
        "m3_state": closure.m3_final_state,
        "overall_state": closure.overall_state,
        "m4_readiness": handoff.m4_readiness,
        "closure_hash": closure.closure_hash,
        "handoff_hash": handoff.handoff_hash,
        "decision_hash": decision.decision_hash,
        "gap_registry_hash": gaps.gap_registry_hash,
        "gap_count": len(gaps.gaps),
        "migration": closure.migration,
        **closure.zero_execution_audit.model_dump(),
    }


def main() -> int:
    try:
        result = freeze_m3_execution_handoff()
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
