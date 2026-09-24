"""Freeze M1-46 synthesis and closure without research execution."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any, cast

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
from quantos.research.economic_carry_development_artifacts import (
    EconomicCarryDevelopmentProtocolStore,
)
from quantos.research.economic_carry_development_evaluation_artifacts import (
    EconomicCarryDevelopmentEvaluationStore,
)
from quantos.research.economic_carry_failed_validation_closure_artifacts import (
    EconomicCarryFailedValidationClosureStore,
)
from quantos.research.economic_carry_failed_validation_closure_models import (
    AUTHORIZATION_HASH,
    CONSUMPTION_HASH,
    DEVELOPMENT_EVALUATION_HASH,
    DEVELOPMENT_PROTOCOL_HASH,
    EXPOSURE_AUDIT_HASH,
    FAILED_ATTEMPT_HASH,
    HYPOTHESIS_HASH,
    LEDGER_HASH,
    READINESS_AMENDMENT_HASH,
    RECOVERY_DECISION_HASH,
    SEMANTIC_SPECIFICATION_HASH,
    VALIDATION_PROTOCOL_HASH,
    VALIDATION_SEAL_HASH,
    DevelopmentInstrumentEvidence,
    EconomicCarryFailedValidationEvidenceSynthesis,
    EconomicCarryResearchClosure,
    Instrument,
)
from quantos.research.economic_carry_semantic_artifacts import (
    EconomicCarrySemanticArtifactStore,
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
from quantos.research.post_holdout_hypotheses_artifacts import (
    ResearchHypothesisArtifactStore,
)

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M1_16_ROOT = RESEARCH_ROOT / "m1-16"
M1_41_ROOT = RESEARCH_ROOT / "m1-41"
M1_42_ROOT = RESEARCH_ROOT / "m1-42"
M1_43_ROOT = RESEARCH_ROOT / "m1-43"
M1_44_ROOT = RESEARCH_ROOT / "m1-44"
M1_45_ROOT = RESEARCH_ROOT / "m1-45"
M1_45R_ROOT = RESEARCH_ROOT / "m1-45r"
M1_46_ROOT = RESEARCH_ROOT / "m1-46"
INITIAL_HEAD = "8a37081c8d5eaefaa079e5edbe1bacbb1244e74f"
INSTRUMENTS: tuple[Instrument, Instrument, Instrument] = ("SPY", "QQQ", "IWM")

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


async def close_h5() -> dict[str, object]:
    os.environ.pop("QUANTOS_TIINGO_API_TOKEN", None)
    os.environ.pop("QUANTOS_ALPHA_VANTAGE_API_KEY", None)
    if _git_head() != INITIAL_HEAD:
        raise RuntimeError("M1-46 Git baseline changed.")
    if _year_2027_metadata_count() != 0:
        raise RuntimeError("2027 metadata exists; fail closed.")

    ledger = ResearchHypothesisArtifactStore(M1_16_ROOT).load()
    semantic_store = EconomicCarrySemanticArtifactStore(M1_41_ROOT)
    specification = semantic_store.load_specification()
    amendment = semantic_store.load_amendment()
    development_protocol = EconomicCarryDevelopmentProtocolStore(M1_42_ROOT).load()
    development_store = EconomicCarryDevelopmentEvaluationStore(M1_43_ROOT)
    development = development_store.load_evaluation()
    development_replay = development_store.load_replay(development)
    validation_store = EconomicCarryValidationProtocolStore(M1_44_ROOT)
    validation_protocol = validation_store.load_protocol()
    validation_seal = validation_store.load_seal(validation_protocol)
    execution_store = EconomicCarryValidationExecutionStore(M1_45_ROOT)
    authorization = execution_store.load_authorization()
    consumption = execution_store.load_consumption()
    recovery_store = EconomicCarryValidationRecoveryStore(M1_45R_ROOT)
    failed_attempt = recovery_store.load_failed_attempt()
    exposure_audit = recovery_store.load_exposure_audit()
    recovery_decision = recovery_store.load_recovery_decision()
    if (
        ledger.ledger_hash != LEDGER_HASH
        or ledger.hypotheses[4].hypothesis_hash != HYPOTHESIS_HASH
        or specification.specification_hash != SEMANTIC_SPECIFICATION_HASH
        or amendment.amendment_hash != READINESS_AMENDMENT_HASH
        or development_protocol.protocol_hash != DEVELOPMENT_PROTOCOL_HASH
        or development.evaluation_hash != DEVELOPMENT_EVALUATION_HASH
        or development_replay.replayed_evaluation_hash != development.evaluation_hash
        or validation_protocol.protocol_hash != VALIDATION_PROTOCOL_HASH
        or validation_seal.seal_hash != VALIDATION_SEAL_HASH
        or authorization.authorization_hash != AUTHORIZATION_HASH
        or consumption.consumption_hash != CONSUMPTION_HASH
        or failed_attempt.failed_attempt_hash != FAILED_ATTEMPT_HASH
        or exposure_audit.exposure_audit_hash != EXPOSURE_AUDIT_HASH
        or recovery_decision.recovery_decision_hash != RECOVERY_DECISION_HASH
        or exposure_audit.exposure_classification
        != "RESULT_BEARING_VALIDATION_EXPOSURE_OCCURRED"
        or recovery_decision.replacement_authorization_allowed
        or development.selected_candidate != 1
        or execution_store.evaluation_path.exists()
        or execution_store.observation_path.exists()
        or execution_store.replay_path.exists()
    ):
        raise RuntimeError("M1-46 authority gate differs.")

    closure_store = EconomicCarryFailedValidationClosureStore(M1_46_ROOT)
    if not closure_store.is_empty():
        raise RuntimeError("M1-46 artifacts exist; replacement is prohibited.")
    protected_artifact_paths = (
        execution_store.authorization_path,
        execution_store.consumption_path,
        recovery_store.failed_attempt_path,
        recovery_store.exposure_audit_path,
        recovery_store.recovery_decision_path,
    )
    protected_artifact_bytes = {
        path: path.read_bytes() for path in protected_artifact_paths
    }
    data_before = _core_data_metadata()
    snapshots_before = _snapshot_count()

    by_key = {
        (item.instrument, item.candidate): item
        for item in development.formal_strategy_runs
    }
    evidence = cast(
        tuple[
            DevelopmentInstrumentEvidence,
            DevelopmentInstrumentEvidence,
            DevelopmentInstrumentEvidence,
        ],
        tuple(
            DevelopmentInstrumentEvidence(
                instrument=symbol,
                grace_0_entitlement_events=(
                    by_key[(symbol, 0)].entitlement.dividend_entitlement_event_count
                ),
                grace_1_entitlement_events=(
                    by_key[(symbol, 1)].entitlement.dividend_entitlement_event_count
                ),
                entitlement_event_increase=(
                    by_key[(symbol, 1)].entitlement.dividend_entitlement_event_count
                    - by_key[(symbol, 0)].entitlement.dividend_entitlement_event_count
                ),
                claim="ECONOMIC_CARRY_CLAIM_SUPPORTED",
                grace_0_economic=by_key[(symbol, 0)].economic,
                grace_1_economic=by_key[(symbol, 1)].economic,
                economic_role="DESCRIPTIVE_ONLY",
            )
            for symbol in INSTRUMENTS
        ),
    )

    resources = create_database_resources(load_settings())
    try:
        production_before = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_before = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_before = await _counts(resources.session_factory, GOVERNANCE_MODELS)

        synthesis = EconomicCarryFailedValidationEvidenceSynthesis.create(evidence)
        closure_store.write_synthesis(synthesis)
        closure = EconomicCarryResearchClosure.create(synthesis)
        closure_store.write_closure(closure)

        production_after = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_after = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_after = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        if (
            production_after != production_before
            or research_after != research_before
            or governance_after != governance_before
        ):
            raise RuntimeError("M1-46 zero-execution database gate failed.")
    finally:
        await resources.engine.dispose()

    if (
        _core_data_metadata() != data_before
        or _snapshot_count() != snapshots_before
        or _year_2027_metadata_count() != 0
        or recovery_store.recovery_amendment_path.exists()
        or any(
            path.read_bytes() != content
            for path, content in protected_artifact_bytes.items()
        )
    ):
        raise RuntimeError("M1-46 preservation or future-data gate failed.")
    final_synthesis = closure_store.load_synthesis()
    final_closure = closure_store.load_closure()
    return {
        "status": "succeeded",
        "synthesis_hash": final_synthesis.synthesis_hash,
        "closure_hash": final_closure.closure_hash,
        "development_selected_candidate": 1,
        "development_support": "3/3",
        "validation_evidence_classification": (
            final_synthesis.validation_evidence_classification
        ),
        "validation_research_conclusion": "NONE",
        "mechanism_evidence_state": final_synthesis.mechanism_evidence_state,
        "closure_state": final_closure.current_cycle_closure_state,
        "hidden_validation_result_state": "UNUSED_AND_NOT_RECOVERED",
        "strategy_runs": 0,
        "accounting_runs": 0,
        "backtests": 0,
        "replay": 0,
        "metrics": 0,
        "provider_calls": 0,
        "snapshot_delta": 0,
        "strategy_version_delta": 0,
        "approval_delta": 0,
        "production_side_effects": 0,
        "year_2027_access": 0,
    }


def main() -> int:
    try:
        result = asyncio.run(close_h5())
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
