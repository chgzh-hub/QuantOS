"""Freeze M3-01 Portfolio/Risk foundation without production side effects."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from quantos.research.m2_engineering_closure_artifacts import (
    M2EngineeringClosureStore,
)
from quantos.risk.foundation_artifacts import (
    M2_ENGINEERING_CLOSURE_HASH,
    M2_TO_M3_HANDOFF_HASH,
    M3PortfolioRiskArchitectureDecision,
    M3PortfolioRiskFoundationStore,
    M3RiskAuditFoundation,
    M3RiskPolicyFoundation,
)

ROOT = Path(__file__).resolve().parents[1]
M2_ROOT = ROOT / "data" / "parquet" / "research" / "m2-08"
M3_ROOT = ROOT / "data" / "parquet" / "governance" / "m3-01"
INITIAL_HEAD = "c80dd65adb4d2dc2be4871d1dcc6b3a87d95ec91"


def _git_head() -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _assert_authority() -> None:
    if _git_head() != INITIAL_HEAD:
        raise RuntimeError("M3-01 Git baseline changed.")
    store = M2EngineeringClosureStore(M2_ROOT)
    closure = store.load_closure()
    handoff = store.load_handoff()
    if (
        closure.closure_hash != M2_ENGINEERING_CLOSURE_HASH
        or handoff.handoff_hash != M2_TO_M3_HANDOFF_HASH
        or handoff.source_m2_closure_hash != closure.closure_hash
        or handoff.m3_readiness_state
        != "READY_FOR_M3_PORTFOLIO_RISK_ENGINEERING"
    ):
        raise RuntimeError("M3-01 authority differs; fail closed.")


def freeze_m3_portfolio_risk_foundation() -> dict[str, object]:
    _assert_authority()
    store = M3PortfolioRiskFoundationStore(M3_ROOT)
    if not store.is_empty() and not store.is_complete():
        raise RuntimeError("M3-01 contains a partial artifact set; fail closed.")

    architecture = M3PortfolioRiskArchitectureDecision.create()
    policy = M3RiskPolicyFoundation.create(architecture)
    audit = M3RiskAuditFoundation.create(architecture, policy)
    store.write_architecture(architecture)
    store.write_policy(policy)
    store.write_audit(audit)

    final_architecture = store.load_architecture()
    final_policy = store.load_policy()
    final_audit = store.load_audit()
    return {
        "status": "succeeded",
        "readiness_state": final_architecture.readiness_state,
        "architecture_hash": final_architecture.architecture_hash,
        "policy_foundation_hash": final_policy.foundation_hash,
        "testing_policy_hash": final_policy.testing_policy.policy_hash,
        "audit_foundation_hash": final_audit.audit_hash,
        "database_migration": "NONE",
        "production_order_intents": 0,
        "production_risk_decisions": 0,
        "production_orders": 0,
        "production_trades": 0,
        "approvals": 0,
        "paper_actions": 0,
        "live_actions": 0,
        "provider_calls": 0,
        "future_2027_access": 0,
    }


def main() -> int:
    try:
        result = freeze_m3_portfolio_risk_foundation()
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
