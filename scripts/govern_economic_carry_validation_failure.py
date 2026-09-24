"""Freeze M1-45R governance without executing any Validation research."""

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
    StrategyVersionORM,
    TradeORM,
)
from quantos.research.economic_carry_validation_artifacts import (
    EconomicCarryValidationProtocolStore,
)
from quantos.research.economic_carry_validation_execution_artifacts import (
    EconomicCarryValidationExecutionStore,
)
from quantos.research.economic_carry_validation_recovery_artifacts import (
    EconomicCarryValidationRecoveryStore,
)
from quantos.research.economic_carry_validation_recovery_models import (
    ORIGINAL_AUTHORIZATION_HASH,
    ORIGINAL_CODE_PROVENANCE_HASH,
    ORIGINAL_CONSUMPTION_HASH,
    ORIGINAL_GIT_HEAD,
    ORIGINAL_PROTOCOL_HASH,
    ORIGINAL_SEAL_HASH,
    ORIGINAL_WORKSPACE_DIFF_IDENTITY,
    ORIGINAL_WORKSPACE_FILES,
    EconomicCarryValidationExposureAudit,
    EconomicCarryValidationFailedAttempt,
    EconomicCarryValidationRecoveryDecision,
)

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M1_44_ROOT = RESEARCH_ROOT / "m1-44"
M1_45_ROOT = RESEARCH_ROOT / "m1-45"
M1_45R_ROOT = RESEARCH_ROOT / "m1-45r"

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
GOVERNANCE_MODELS = (StrategyVersionORM, StrategyApprovalRecordORM)


async def _counts(session_factory: Any, models: Sequence[type[Any]]) -> tuple[int, ...]:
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


def _workspace_diff_identity() -> str:
    digest = hashlib.sha256()
    for identity in ORIGINAL_WORKSPACE_FILES:
        path = ROOT / identity.path
        content = path.read_bytes()
        if hashlib.sha256(content).hexdigest() != identity.sha256:
            raise RuntimeError("Original M1-45 workspace source identity changed.")
        digest.update(identity.path.encode())
        digest.update(b"\0")
        digest.update(content)
        digest.update(b"\0")
    return digest.hexdigest()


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


async def govern_failure() -> dict[str, object]:
    os.environ.pop("QUANTOS_TIINGO_API_TOKEN", None)
    os.environ.pop("QUANTOS_ALPHA_VANTAGE_API_KEY", None)
    if _git_head() != ORIGINAL_GIT_HEAD:
        raise RuntimeError("M1-45R Git baseline changed.")
    if _workspace_diff_identity() != ORIGINAL_WORKSPACE_DIFF_IDENTITY:
        raise RuntimeError("M1-45 failed workspace identity changed.")
    if _year_2027_metadata_count() != 0:
        raise RuntimeError("2027 metadata exists; fail closed.")

    protocol_store = EconomicCarryValidationProtocolStore(M1_44_ROOT)
    protocol = protocol_store.load_protocol()
    seal = protocol_store.load_seal(protocol)
    if (
        protocol.protocol_hash != ORIGINAL_PROTOCOL_HASH
        or seal.seal_hash != ORIGINAL_SEAL_HASH
    ):
        raise RuntimeError("Original Protocol or Seal identity changed.")

    execution_store = EconomicCarryValidationExecutionStore(M1_45_ROOT)
    authorization = execution_store.load_authorization()
    consumption = execution_store.load_consumption()
    if (
        authorization.authorization_hash != ORIGINAL_AUTHORIZATION_HASH
        or authorization.validation_code_provenance_hash
        != ORIGINAL_CODE_PROVENANCE_HASH
        or consumption.consumption_hash != ORIGINAL_CONSUMPTION_HASH
        or consumption.state != "CONSUMED_FOR_FORMAL_VALIDATION"
        or execution_store.evaluation_path.exists()
        or execution_store.observation_path.exists()
        or execution_store.replay_path.exists()
    ):
        raise RuntimeError("Original failed-attempt evidence changed.")
    original_artifact_bytes = {
        execution_store.authorization_path: (
            execution_store.authorization_path.read_bytes()
        ),
        execution_store.consumption_path: execution_store.consumption_path.read_bytes(),
    }

    recovery_store = EconomicCarryValidationRecoveryStore(M1_45R_ROOT)
    if not recovery_store.is_empty() or recovery_store.recovery_amendment_path.exists():
        raise RuntimeError("M1-45R evidence already exists; replacement is prohibited.")

    data_before = _core_data_metadata()
    snapshots_before = _snapshot_count()
    resources = create_database_resources(load_settings())
    try:
        production_before = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_before = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_before = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        async with resources.session_factory() as session:
            latest_backtest = await session.scalar(
                select(func.max(BacktestRunORM.created_at))
            )
        if latest_backtest is None or latest_backtest >= authorization.issued_at:
            raise RuntimeError("DB audit does not prove zero M1-45 persistence.")

        failed_attempt = EconomicCarryValidationFailedAttempt.create()
        recovery_store.write_failed_attempt(failed_attempt)
        exposure_audit = EconomicCarryValidationExposureAudit.create(failed_attempt)
        recovery_store.write_exposure_audit(exposure_audit)
        decision = EconomicCarryValidationRecoveryDecision.create(
            failed_attempt, exposure_audit
        )
        recovery_store.write_recovery_decision(decision)

        production_after = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_after = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_after = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        if (
            production_after != production_before
            or research_after != research_before
            or governance_after != governance_before
        ):
            raise RuntimeError("M1-45R zero-execution database gate failed.")
    finally:
        await resources.engine.dispose()

    if (
        _core_data_metadata() != data_before
        or _snapshot_count() != snapshots_before
        or _year_2027_metadata_count() != 0
        or recovery_store.recovery_amendment_path.exists()
        or any(
            path.read_bytes() != content
            for path, content in original_artifact_bytes.items()
        )
    ):
        raise RuntimeError("M1-45R preservation or zero-side-effect gate failed.")
    final_failed = recovery_store.load_failed_attempt()
    final_audit = recovery_store.load_exposure_audit()
    final_decision = recovery_store.load_recovery_decision()
    return {
        "status": "succeeded",
        "failed_attempt_hash": final_failed.failed_attempt_hash,
        "exposure_audit_hash": final_audit.exposure_audit_hash,
        "recovery_decision_hash": final_decision.recovery_decision_hash,
        "exposure_classification": final_audit.exposure_classification,
        "logical_observation_classification": (
            final_decision.logical_observation_classification
        ),
        "scientific_protocol_integrity": (final_decision.scientific_protocol_integrity),
        "recovery_eligibility": final_decision.recovery_eligibility,
        "recovery_amendment": None,
        "strategy_runs": 0,
        "accounting_runs": 0,
        "backtests": 0,
        "metrics": 0,
        "replay": 0,
        "provider_calls": 0,
        "snapshot_delta": 0,
        "corporate_action_mutation": 0,
        "strategy_version_delta": 0,
        "approval_delta": 0,
        "production_side_effects": 0,
        "year_2027_access": 0,
    }


def main() -> int:
    try:
        result = asyncio.run(govern_failure())
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
