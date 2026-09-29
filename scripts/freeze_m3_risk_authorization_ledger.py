"""Freeze M3-06 authorization-ledger artifacts without execution effects."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from quantos.risk.authorization_artifacts import (
    M3_04_ARCHITECTURE_HASH,
    M3_04_BOUNDARY_HASH,
    M3_04_EVALUATION_HASH,
    M3_05_ARCHITECTURE_HASH,
    M3_05_DECISION_HASH,
    M3_05_EVALUATION_HASH,
    M3ExecutionEligibilityBoundaryDecision,
    M3RiskAuthorizationArtifactStore,
    M3RiskAuthorizationLedgerArchitecture,
    M3RiskAuthorizationPersistenceEvaluation,
)
from quantos.risk.integration_artifacts import M3CoreRiskArtifactStore
from quantos.risk.limit_artifacts import M3RiskLimitArtifactStore

ROOT = Path(__file__).resolve().parents[1]
GOVERNANCE_ROOT = ROOT / "data" / "parquet" / "governance"
M3_06_ROOT = GOVERNANCE_ROOT / "m3-06"
INITIAL_HEAD = "02b7d5faf18c0cb2c287853348f141331a09bc9b"


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout.strip()


def _assert_authority() -> None:
    if (
        _git("branch", "--show-current") != "main"
        or _git("rev-parse", "HEAD") != INITIAL_HEAD
    ):
        raise RuntimeError("M3-06 Git authority differs; fail closed")
    core_store = M3CoreRiskArtifactStore(GOVERNANCE_ROOT / "m3-04")
    core_architecture = core_store.load_architecture()
    core_evaluation = core_store.load_evaluation()
    core_boundary = core_store.load_boundary()
    limit_store = M3RiskLimitArtifactStore(GOVERNANCE_ROOT / "m3-05")
    limit_architecture = limit_store.load_architecture()
    limit_evaluation = limit_store.load_evaluation()
    limit_decision = limit_store.load_decision()
    if (
        core_architecture.architecture_hash != M3_04_ARCHITECTURE_HASH
        or core_evaluation.evaluation_hash != M3_04_EVALUATION_HASH
        or core_boundary.boundary_hash != M3_04_BOUNDARY_HASH
        or limit_architecture.architecture_hash != M3_05_ARCHITECTURE_HASH
        or limit_evaluation.evaluation_hash != M3_05_EVALUATION_HASH
        or limit_decision.decision_hash != M3_05_DECISION_HASH
        or limit_evaluation.state != "M3_VERSIONED_RISK_LIMIT_FRAMEWORK_READY"
    ):
        raise RuntimeError("M3-06 upstream authority differs; fail closed")


def freeze_m3_risk_authorization_ledger() -> dict[str, object]:
    _assert_authority()
    architecture = M3RiskAuthorizationLedgerArchitecture.create()
    evaluation = M3RiskAuthorizationPersistenceEvaluation.create(architecture)
    decision = M3ExecutionEligibilityBoundaryDecision.create(
        architecture, evaluation
    )
    store = M3RiskAuthorizationArtifactStore(M3_06_ROOT)
    if not store.is_empty() and not store.is_complete():
        raise RuntimeError("M3-06 contains a partial artifact set; fail closed")
    store.write_architecture(architecture)
    store.write_evaluation(evaluation)
    store.write_decision(decision)
    final_architecture = store.load_architecture()
    final_evaluation = store.load_evaluation()
    final_decision = store.load_decision()
    return {
        "status": "succeeded",
        "state": final_evaluation.state,
        "architecture_hash": final_architecture.architecture_hash,
        "evaluation_hash": final_evaluation.evaluation_hash,
        "decision_hash": final_decision.decision_hash,
        "migration": final_architecture.database_migration,
        "fixture_count": len(final_evaluation.fixture_registry),
        "execution_engine": final_architecture.execution_engine,
        **final_evaluation.zero_side_effect_audit.model_dump(),
    }


def main() -> int:
    try:
        result = freeze_m3_risk_authorization_ledger()
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
