"""Freeze M3-07 recovery artifacts without trading or external data effects."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from quantos.recovery.artifacts import (
    M3_06_ARCHITECTURE_HASH,
    M3_06_ELIGIBILITY_HASH,
    M3_06_EVALUATION_HASH,
    M3RecoveryArtifactStore,
    create_m3_recovery_artifacts,
)
from quantos.risk.authorization_artifacts import M3RiskAuthorizationArtifactStore

ROOT = Path(__file__).resolve().parents[1]
GOVERNANCE_ROOT = ROOT / "data" / "parquet" / "governance"
M3_07_ROOT = GOVERNANCE_ROOT / "m3-07"
INITIAL_HEAD = "345d7851623b8389af04199cb32f5a2259809ef7"


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout.strip()


def _assert_authority() -> None:
    if (
        _git("branch", "--show-current") != "main"
        or _git("rev-parse", "HEAD") != INITIAL_HEAD
    ):
        raise RuntimeError("M3-07 Git authority differs; fail closed")
    prior = M3RiskAuthorizationArtifactStore(GOVERNANCE_ROOT / "m3-06")
    architecture = prior.load_architecture()
    evaluation = prior.load_evaluation()
    decision = prior.load_decision()
    if (
        architecture.architecture_hash != M3_06_ARCHITECTURE_HASH
        or evaluation.evaluation_hash != M3_06_EVALUATION_HASH
        or decision.decision_hash != M3_06_ELIGIBILITY_HASH
        or evaluation.state != "M3_RISK_AUTHORIZATION_LEDGER_READY"
    ):
        raise RuntimeError("M3-07 upstream authority differs; fail closed")


def freeze_m3_portfolio_risk_recovery() -> dict[str, object]:
    _assert_authority()
    values = create_m3_recovery_artifacts()
    store = M3RecoveryArtifactStore(M3_07_ROOT)
    store.write_all(values)
    architecture, evaluation, decision, readiness = store.load_all()
    return {
        "status": "succeeded",
        "state": readiness.state,
        "architecture_hash": architecture.architecture_hash,
        "evaluation_hash": evaluation.evaluation_hash,
        "decision_hash": decision.decision_hash,
        "readiness_hash": readiness.readiness_hash,
        "fault_count": len(evaluation.fault_registry),
        "scenario_count": len(evaluation.scenario_registry),
        **evaluation.zero_side_effects.model_dump(),
    }


def main() -> int:
    try:
        result = freeze_m3_portfolio_risk_recovery()
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
