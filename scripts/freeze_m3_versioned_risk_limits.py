"""Freeze M3-05 versioned risk-limit artifacts without production effects."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from quantos.risk.integration_artifacts import M3CoreRiskArtifactStore
from quantos.risk.limit_artifacts import (
    M3_04_ARCHITECTURE_HASH,
    M3_04_BOUNDARY_HASH,
    M3_04_EVALUATION_HASH,
    M3RiskLimitArtifactStore,
    M3RiskLimitFrameworkArchitecture,
    M3RiskPolicyVersioningDecision,
    M3VersionedRiskPolicyEvaluation,
)
from quantos.risk.limit_synthetic import run_synthetic_limit_fixture_registry

ROOT = Path(__file__).resolve().parents[1]
GOVERNANCE_ROOT = ROOT / "data" / "parquet" / "governance"
M3_05_ROOT = GOVERNANCE_ROOT / "m3-05"
INITIAL_HEAD = "d5560ba700e802c9d8fe83b04d74f51eedcd7a9d"


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout.strip()


def _assert_authority() -> None:
    if (
        _git("branch", "--show-current") != "main"
        or _git("rev-parse", "HEAD") != INITIAL_HEAD
    ):
        raise RuntimeError("M3-05 Git authority differs; fail closed")
    store = M3CoreRiskArtifactStore(GOVERNANCE_ROOT / "m3-04")
    architecture = store.load_architecture()
    evaluation = store.load_evaluation()
    boundary = store.load_boundary()
    if (
        architecture.architecture_hash != M3_04_ARCHITECTURE_HASH
        or evaluation.evaluation_hash != M3_04_EVALUATION_HASH
        or boundary.boundary_hash != M3_04_BOUNDARY_HASH
        or evaluation.state != "M3_CORE_RISK_ENGINE_READY"
    ):
        raise RuntimeError("M3-05 M3-04 authority differs; fail closed")


def freeze_m3_versioned_risk_limits() -> dict[str, object]:
    _assert_authority()
    outcomes = run_synthetic_limit_fixture_registry()
    architecture = M3RiskLimitFrameworkArchitecture.create()
    evaluation = M3VersionedRiskPolicyEvaluation.create(
        architecture, fixture_outcomes=outcomes
    )
    decision = M3RiskPolicyVersioningDecision.create(architecture, evaluation)
    store = M3RiskLimitArtifactStore(M3_05_ROOT)
    if not store.is_empty() and not store.is_complete():
        raise RuntimeError("M3-05 contains a partial artifact set; fail closed")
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
        "fixture_count": len(final_evaluation.fixture_registry),
        "production_risk_limit_values_defined": (
            final_evaluation.production_risk_limit_values_defined
        ),
        "database_migration": final_decision.database_migration,
        **final_evaluation.zero_side_effect_audit.model_dump(),
    }


def main() -> int:
    try:
        result = freeze_m3_versioned_risk_limits()
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
