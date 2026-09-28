"""Freeze M3-04 risk-integration artifacts without trading side effects."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from quantos.portfolio import (
    M3PortfolioTradeAccountingStore,
    M3PortfolioValuationStore,
)
from quantos.risk import M3PortfolioRiskFoundationStore
from quantos.risk.integration_artifacts import (
    M3_01_ARCHITECTURE_HASH,
    M3_01_AUDIT_HASH,
    M3_01_POLICY_HASH,
    M3_02_ARCHITECTURE_HASH,
    M3_02_EVALUATION_HASH,
    M3_03_ARCHITECTURE_HASH,
    M3_03_EVALUATION_HASH,
    M3_03_POLICY_HASH,
    M3CoreRiskArtifactStore,
    M3CoreRiskRuleEngineEvaluation,
    M3RiskAuditPersistenceBoundary,
    M3RiskContextIntegrationArchitecture,
)
from quantos.risk.integration_synthetic import (
    run_synthetic_core_risk_fixture_registry,
)

ROOT = Path(__file__).resolve().parents[1]
GOVERNANCE_ROOT = ROOT / "data" / "parquet" / "governance"
M3_04_ROOT = GOVERNANCE_ROOT / "m3-04"
INITIAL_HEAD = "81f214207a7ee45eaad21667caa6578143e4f3f7"


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout.strip()


def _assert_authority() -> None:
    if (
        _git("branch", "--show-current") != "main"
        or _git("rev-parse", "HEAD") != INITIAL_HEAD
    ):
        raise RuntimeError("M3-04 Git authority differs; fail closed")

    foundation = M3PortfolioRiskFoundationStore(GOVERNANCE_ROOT / "m3-01")
    foundation_architecture = foundation.load_architecture()
    foundation_policy = foundation.load_policy()
    foundation_audit = foundation.load_audit()
    if (
        foundation_architecture.architecture_hash != M3_01_ARCHITECTURE_HASH
        or foundation_policy.foundation_hash != M3_01_POLICY_HASH
        or foundation_audit.audit_hash != M3_01_AUDIT_HASH
    ):
        raise RuntimeError("M3-04 M3-01 authority differs; fail closed")

    valuation = M3PortfolioValuationStore(GOVERNANCE_ROOT / "m3-02")
    valuation_architecture = valuation.load_architecture()
    valuation_evaluation = valuation.load_evaluation()
    if (
        valuation_architecture.architecture_hash != M3_02_ARCHITECTURE_HASH
        or valuation_evaluation.evaluation_hash != M3_02_EVALUATION_HASH
        or valuation_evaluation.state != "M3_PORTFOLIO_VALUATION_ENGINE_READY"
    ):
        raise RuntimeError("M3-04 M3-02 authority differs; fail closed")

    accounting = M3PortfolioTradeAccountingStore(GOVERNANCE_ROOT / "m3-03")
    accounting_architecture = accounting.load_architecture()
    accounting_evaluation = accounting.load_evaluation()
    if (
        accounting_architecture.policy.policy_hash != M3_03_POLICY_HASH
        or accounting_architecture.architecture_hash != M3_03_ARCHITECTURE_HASH
        or accounting_evaluation.evaluation_hash != M3_03_EVALUATION_HASH
        or accounting_evaluation.state != "M3_PORTFOLIO_TRADE_ACCOUNTING_READY"
    ):
        raise RuntimeError("M3-04 M3-03 authority differs; fail closed")


def freeze_m3_core_risk_engine() -> dict[str, object]:
    _assert_authority()
    outcomes = run_synthetic_core_risk_fixture_registry()
    architecture = M3RiskContextIntegrationArchitecture.create()
    evaluation = M3CoreRiskRuleEngineEvaluation.create(
        architecture, fixture_outcomes=outcomes
    )
    boundary = M3RiskAuditPersistenceBoundary.create(architecture, evaluation)
    store = M3CoreRiskArtifactStore(M3_04_ROOT)
    if not store.is_empty() and not store.is_complete():
        raise RuntimeError("M3-04 contains a partial artifact set; fail closed")
    store.write_architecture(architecture)
    store.write_evaluation(evaluation)
    store.write_boundary(boundary)
    final_architecture = store.load_architecture()
    final_evaluation = store.load_evaluation()
    final_boundary = store.load_boundary()
    return {
        "status": "succeeded",
        "state": final_evaluation.state,
        "architecture_hash": final_architecture.architecture_hash,
        "evaluation_hash": final_evaluation.evaluation_hash,
        "boundary_hash": final_boundary.boundary_hash,
        "fixture_count": len(final_evaluation.fixture_registry),
        "database_migration": final_boundary.database_migration,
        **final_evaluation.zero_side_effect_audit.model_dump(),
    }


def main() -> int:
    try:
        result = freeze_m3_core_risk_engine()
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
