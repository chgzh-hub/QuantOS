"""Record M2-05R governance without running Development research."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from quantos.config import load_settings
from quantos.db import create_database_resources
from quantos.persistence.models import (
    BacktestArtifactORM,
    BacktestMetricsORM,
    BacktestRunORM,
    OrderIntentORM,
    OrderORM,
    PortfolioSnapshotORM,
    PositionORM,
    RiskDecisionORM,
    SignalORM,
    StrategyApprovalRecordORM,
    StrategyORM,
    StrategySpecificationORM,
    StrategyVersionORM,
    TradeORM,
)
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
    AMENDMENT_HASH,
    ARCHITECTURE_DECISION_HASH,
    BASE_GIT_HEAD,
    BLOCKED_ATTEMPT_HASH,
    CODE_PROVENANCE_HASH,
    EFFECTIVE_PROTOCOL_HASH,
    FROZEN_WORKSPACE_FILES,
    HANDOFF_HASH,
    ORIGINAL_PROTOCOL_HASH,
    SEMANTIC_SPECIFICATION_HASH,
    STRATEGY_CODE_HASH,
    STRATEGY_ID,
    STRATEGY_SPEC_HASH,
    STRATEGY_VERSION_ID,
    TRACKED_DIFF_SHA256,
    StrategyAssemblyDevelopmentExposureAudit,
    StrategyAssemblyDevelopmentFailedAttempt,
    StrategyAssemblyDevelopmentRecoveryDecision,
)
from quantos.research.strategy_assembly_development_protocol_artifacts import (
    StrategyAssemblyDevelopmentProtocolStore,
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

PRODUCTION_MODELS = (
    SignalORM,
    OrderIntentORM,
    RiskDecisionORM,
    OrderORM,
    TradeORM,
    PositionORM,
    PortfolioSnapshotORM,
)
RESEARCH_MODELS = (BacktestRunORM, BacktestMetricsORM, BacktestArtifactORM)
GOVERNANCE_MODELS = (
    StrategyORM,
    StrategyVersionORM,
    StrategySpecificationORM,
    StrategyApprovalRecordORM,
)


async def _counts(
    session_factory: Any, models: Sequence[type[Any]]
) -> tuple[int, ...]:
    async with session_factory() as session:
        values: list[int] = []
        for model in models:
            count = await session.scalar(select(func.count()).select_from(model))
            values.append(int(count or 0))
        return tuple(values)


def _git_head() -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _verify_frozen_workspace() -> None:
    for identity in FROZEN_WORKSPACE_FILES:
        path = ROOT / identity.path
        if (
            not path.is_file()
            or path.stat().st_size != identity.size
            or hashlib.sha256(path.read_bytes()).hexdigest() != identity.sha256
        ):
            raise RuntimeError("Frozen M2-05 failure-scene file changed.")
    tracked_paths = [
        identity.path
        for identity in FROZEN_WORKSPACE_FILES
        if identity.path
        in {
            "quantos/strategy/research/__init__.py",
            "quantos/strategy/research/registry.py",
            "tests/unit/strategy/test_research.py",
        }
    ]
    tracked_diff = subprocess.run(
        ["git", "diff", "--binary", "HEAD", "--", *tracked_paths],
        cwd=ROOT,
        check=True,
        capture_output=True,
    ).stdout
    if hashlib.sha256(tracked_diff).hexdigest() != TRACKED_DIFF_SHA256:
        raise RuntimeError("Frozen M2-05 tracked diff changed.")


def _code_provenance_hash() -> str:
    paths = (
        ROOT / "quantos/strategy/assembly_semantics.py",
        ROOT / "quantos/strategy/research/assembly.py",
        ROOT / "quantos/strategy/research/assembly_specification.py",
        ROOT / "quantos/strategy/research/registry.py",
        ROOT / "quantos/research/strategy_assembly_redundancy_amendment_models.py",
        ROOT / "quantos/research/strategy_assembly_development_evaluation_models.py",
        ROOT / "quantos/backtest/service.py",
        ROOT / "quantos/backtest/data_feed.py",
        ROOT / "scripts/execute_strategy_assembly_development.py",
    )
    payload = {
        "base_git": BASE_GIT_HEAD,
        "sources": {
            path.relative_to(ROOT).as_posix(): hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
            for path in paths
        },
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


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


def _core_data_metadata() -> tuple[tuple[str, int, int], ...]:
    rows: list[tuple[str, int, int]] = []
    for path in DATA_ROOT.rglob("*"):
        if not path.is_file() or path.is_relative_to(RESEARCH_ROOT):
            continue
        stat = path.stat()
        rows.append(
            (path.relative_to(DATA_ROOT).as_posix(), stat.st_size, stat.st_mtime_ns)
        )
    return tuple(sorted(rows))


def _verify_authorities() -> None:
    handoff = M1EngineeringClosureStore(M1_48_ROOT).load_handoff()
    architecture = StrategyAssemblyArchitectureStore(M2_01_ROOT)
    decision = architecture.load_decision()
    specification = architecture.load_specification()
    protocol = StrategyAssemblyDevelopmentProtocolStore(M2_02_ROOT).load()
    amendments = StrategyAssemblyRedundancyAmendmentStore(M2_04_ROOT)
    blocked = amendments.load_blocked_attempt()
    amendment = amendments.load_amendment()
    effective = amendments.load_effective_protocol()
    if (
        handoff.handoff_hash != HANDOFF_HASH
        or decision.decision_hash != ARCHITECTURE_DECISION_HASH
        or specification.specification_hash != SEMANTIC_SPECIFICATION_HASH
        or protocol.protocol_hash != ORIGINAL_PROTOCOL_HASH
        or blocked.blocked_attempt_hash != BLOCKED_ATTEMPT_HASH
        or amendment.amendment_hash != AMENDMENT_HASH
        or effective.effective_protocol_hash != EFFECTIVE_PROTOCOL_HASH
    ):
        raise RuntimeError("M2-05R authority chain changed.")


async def _verify_database_identity(session_factory: Any) -> None:
    async with session_factory() as session:
        row = (
            await session.execute(
                select(
                    StrategyORM.strategy_id,
                    StrategyVersionORM.strategy_version_id,
                    StrategyVersionORM.version,
                    StrategyVersionORM.status,
                    StrategyVersionORM.code_hash,
                    StrategyVersionORM.spec_hash,
                    StrategyVersionORM.git_commit,
                    StrategySpecificationORM.specification_hash,
                )
                .join(
                    StrategyVersionORM,
                    StrategyVersionORM.strategy_id == StrategyORM.strategy_id,
                )
                .join(
                    StrategySpecificationORM,
                    StrategySpecificationORM.strategy_version_id
                    == StrategyVersionORM.strategy_version_id,
                )
                .where(
                    StrategyORM.strategy_code
                    == "simple_trend_filter_assembled_target_percent"
                )
            )
        ).one()
        expected = (
            STRATEGY_ID,
            STRATEGY_VERSION_ID,
            "1.0.0",
            "testing",
            STRATEGY_CODE_HASH,
            STRATEGY_SPEC_HASH,
            BASE_GIT_HEAD,
            STRATEGY_SPEC_HASH,
        )
        if tuple(row) != expected:
            raise RuntimeError("M2-05 StrategyVersion provenance changed.")
        approvals = int(
            await session.scalar(
                select(func.count())
                .select_from(StrategyApprovalRecordORM)
                .where(
                    StrategyApprovalRecordORM.strategy_version_id
                    == STRATEGY_VERSION_ID
                )
            )
            or 0
        )
        runs = int(
            await session.scalar(
                select(func.count())
                .select_from(BacktestRunORM)
                .where(BacktestRunORM.strategy_version_id == STRATEGY_VERSION_ID)
            )
            or 0
        )
        metrics = int(
            await session.scalar(
                select(func.count())
                .select_from(BacktestMetricsORM)
                .join(
                    BacktestRunORM,
                    BacktestRunORM.run_id == BacktestMetricsORM.run_id,
                )
                .where(BacktestRunORM.strategy_version_id == STRATEGY_VERSION_ID)
            )
            or 0
        )
        artifacts = int(
            await session.scalar(
                select(func.count())
                .select_from(BacktestArtifactORM)
                .join(
                    BacktestRunORM,
                    BacktestRunORM.run_id == BacktestArtifactORM.run_id,
                )
                .where(BacktestRunORM.strategy_version_id == STRATEGY_VERSION_ID)
            )
            or 0
        )
        if (approvals, runs, metrics, artifacts) != (0, 0, 0, 0):
            raise RuntimeError("M2-05 scoped database deltas changed.")


async def record_failure() -> dict[str, object]:
    os.environ.pop("QUANTOS_TIINGO_API_TOKEN", None)
    os.environ.pop("QUANTOS_ALPHA_VANTAGE_API_KEY", None)
    if _git_head() != BASE_GIT_HEAD:
        raise RuntimeError("M2-05R Git baseline changed.")
    _verify_frozen_workspace()
    _verify_authorities()
    if _code_provenance_hash() != CODE_PROVENANCE_HASH:
        raise RuntimeError("M2-05 code provenance changed.")
    if _year_2027_metadata_count() != 0:
        raise RuntimeError("2027 metadata exists; fail closed.")
    if not StrategyAssemblyDevelopmentEvaluationStore(M2_05_ROOT).is_empty():
        raise RuntimeError("M2-05 Evaluation or Replay unexpectedly exists.")

    store = StrategyAssemblyDevelopmentFailureStore(M2_05R_ROOT)
    if not store.is_empty():
        raise RuntimeError("M2-05R evidence already exists; replacement prohibited.")

    core_data_before = _core_data_metadata()
    snapshots_before = _snapshot_count()
    resources = create_database_resources(load_settings())
    try:
        production_before = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_before = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_before = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        await _verify_database_identity(resources.session_factory)

        failed = StrategyAssemblyDevelopmentFailedAttempt.create()
        store.write_failed_attempt(failed)
        audit = StrategyAssemblyDevelopmentExposureAudit.create(failed)
        store.write_exposure_audit(audit)
        decision = StrategyAssemblyDevelopmentRecoveryDecision.create(failed, audit)
        store.write_recovery_decision(decision)

        production_after = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_after = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_after = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        if (
            production_after != production_before
            or research_after != research_before
            or governance_after != governance_before
        ):
            raise RuntimeError("M2-05R zero-execution database gate failed.")
    finally:
        await resources.engine.dispose()

    if (
        _core_data_metadata() != core_data_before
        or _snapshot_count() != snapshots_before
        or _year_2027_metadata_count() != 0
        or store.recovery_eligibility_path.exists()
    ):
        raise RuntimeError("M2-05R preservation or zero-execution gate failed.")
    _verify_frozen_workspace()
    final_failed = store.load_failed_attempt()
    final_audit = store.load_exposure_audit()
    final_decision = store.load_recovery_decision()
    return {
        "status": "succeeded",
        "failed_attempt_hash": final_failed.failed_attempt_hash,
        "exposure_audit_hash": final_audit.exposure_audit_hash,
        "recovery_decision_hash": final_decision.recovery_decision_hash,
        "exposure_classification": final_audit.exposure_classification,
        "logical_observation_state": final_audit.logical_observation_state,
        "recovery_eligibility": final_decision.recovery_eligibility,
        "recovery_eligibility_artifact": None,
        "strategy_runs": 0,
        "backtests": 0,
        "metrics": 0,
        "replay": 0,
        "provider_calls": 0,
        "snapshot_delta": 0,
        "production_side_effects": 0,
        "approval_delta": 0,
        "validation_strategy_runs": 0,
        "year_2027_access": 0,
    }


def main() -> int:
    try:
        result = asyncio.run(record_failure())
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
