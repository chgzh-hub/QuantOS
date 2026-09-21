"""Freeze M1-37 Turnover Control Validation without opening market data."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from collections.abc import Sequence
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from quantos.backtest import (
    CommissionModelType,
    CommissionSpec,
    ExecutionCostConfig,
    SlippageModelType,
    SlippageSpec,
    compute_execution_cost_hash,
)
from quantos.config import load_settings
from quantos.core.enums import StrategyStatus
from quantos.db import create_database_resources
from quantos.persistence.models import (
    AuditRecordORM,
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
from quantos.persistence.repositories import (
    SQLAlchemyStrategySpecificationRepository,
    SQLAlchemyStrategyVersionRepository,
)
from quantos.research.post_holdout_hypotheses_artifacts import (
    ResearchHypothesisArtifactStore,
)
from quantos.research.post_holdout_hypotheses_models import (
    HypothesisStatus,
    ResearchMechanism,
)
from quantos.research.turnover_control_development_artifacts import (
    TurnoverControlDevelopmentProtocolStore,
)
from quantos.research.turnover_control_development_evaluation_artifacts import (
    TurnoverControlDevelopmentEvaluationStore,
)
from quantos.research.turnover_control_semantic_artifacts import (
    TurnoverControlSemanticArtifactStore,
)
from quantos.research.turnover_control_validation_artifacts import (
    TurnoverControlValidationProtocolStore,
)
from quantos.research.turnover_control_validation_models import (
    BENCHMARK_CODE_HASH,
    BENCHMARK_SPEC_HASH,
    BENCHMARK_VERSION_ID,
    DEVELOPMENT_EVALUATION_HASH,
    DEVELOPMENT_PROTOCOL_HASH,
    EXECUTION_COST_HASH,
    HYPOTHESIS_HASH,
    LEDGER_HASH,
    READINESS_AMENDMENT_HASH,
    SEMANTIC_SPECIFICATION_HASH,
    STRATEGY_CODE_HASH,
    STRATEGY_GIT_COMMIT,
    STRATEGY_SPEC_HASH,
    STRATEGY_VERSION_ID,
    VALIDATION_SNAPSHOT_HASH,
    TurnoverControlValidationProtocol,
    TurnoverControlValidationSeal,
)

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M1_16_ROOT = RESEARCH_ROOT / "m1-16"
M1_17_ROOT = RESEARCH_ROOT / "m1-17"
M1_34_ROOT = RESEARCH_ROOT / "m1-34"
M1_35_ROOT = RESEARCH_ROOT / "m1-35"
M1_36_ROOT = RESEARCH_ROOT / "m1-36"
M1_37_ROOT = RESEARCH_ROOT / "m1-37"
BASE_COMMIT = "1d57d3d57b38223628c43ed9ca9ef8b6a6566972"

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
    AuditRecordORM,
)


async def _counts(
    session_factory: Any,
    models: Sequence[type[Any]],
) -> tuple[int, ...]:
    async with session_factory() as session:
        values: list[int] = []
        for model in models:
            count = await session.scalar(select(func.count()).select_from(model))
            values.append(int(count or 0))
        return tuple(values)


async def _approval_count(session_factory: Any) -> int:
    async with session_factory() as session:
        count = await session.scalar(
            select(func.count())
            .select_from(StrategyApprovalRecordORM)
            .where(StrategyApprovalRecordORM.strategy_version_id == STRATEGY_VERSION_ID)
        )
        return int(count or 0)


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


def _historical_hashes() -> dict[str, str]:
    return {
        path.relative_to(RESEARCH_ROOT).as_posix(): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in RESEARCH_ROOT.rglob("*.json")
        if not path.is_relative_to(M1_37_ROOT)
        and not path.is_relative_to(RESEARCH_ROOT / "backtests")
    }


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


def _snapshot_count() -> int:
    return len(tuple((DATA_ROOT / "snapshots").glob("*/snapshot.json")))


def _load_validation_snapshot_metadata() -> dict[str, object]:
    qualification = json.loads((M1_17_ROOT / "qualification.json").read_text())
    snapshot = qualification.get("validation_snapshot")
    if not isinstance(snapshot, dict):
        raise RuntimeError("Validation Snapshot qualification is absent.")
    snapshot_id = snapshot.get("snapshot_id")
    if not isinstance(snapshot_id, str):
        raise RuntimeError("Validation Snapshot ID metadata is absent.")
    snapshot_path = DATA_ROOT / "snapshots" / snapshot_id / "snapshot.json"
    manifest = json.loads(snapshot_path.read_text())
    scope = manifest.get("scope")
    expected_instruments = [
        {"symbol": "SPY", "exchange": "ARCX"},
        {"symbol": "QQQ", "exchange": "XNAS"},
        {"symbol": "IWM", "exchange": "ARCX"},
    ]
    if (
        snapshot.get("snapshot_hash") != VALIDATION_SNAPSHOT_HASH
        or manifest.get("snapshot_hash") != VALIDATION_SNAPSHOT_HASH
        or snapshot.get("start") != "2017-12-01T00:00:00Z"
        or snapshot.get("end") != "2022-01-01T00:00:00Z"
        or snapshot.get("instruments") != expected_instruments
        or snapshot.get("adjustment") != "none"
        or snapshot.get("timeframe") != "1d"
        or not isinstance(scope, dict)
        or scope.get("start") != "2017-12-01T00:00:00Z"
        or scope.get("end") != "2022-01-01T00:00:00Z"
        or scope.get("instruments") != expected_instruments
        or scope.get("adjustment") != "none"
        or scope.get("timeframe") != "1d"
    ):
        raise RuntimeError("Validation Snapshot metadata identity differs.")
    return {
        "snapshot_id": snapshot_id,
        "snapshot_hash": VALIDATION_SNAPSHOT_HASH,
        "manifest_path": snapshot_path.relative_to(DATA_ROOT).as_posix(),
        "technical_context": "[2017-12-01, 2018-01-01)",
        "evaluation": "[2018-01-01, 2022-01-01)",
    }


def _authority_gate() -> dict[str, object]:
    ledger = ResearchHypothesisArtifactStore(M1_16_ROOT).load()
    hypothesis = ledger.hypotheses[3]
    semantic_store = TurnoverControlSemanticArtifactStore(M1_34_ROOT)
    specification = semantic_store.load_specification()
    amendment = semantic_store.load_amendment()
    development_protocol = TurnoverControlDevelopmentProtocolStore(M1_35_ROOT).load()
    evaluation_store = TurnoverControlDevelopmentEvaluationStore(M1_36_ROOT)
    evaluation = evaluation_store.load_evaluation()
    replay = evaluation_store.load_replay(evaluation)
    supports = {
        item.candidate: item.supported_instrument_count
        for item in evaluation.candidate_claim_decisions
    }
    if (
        ledger.ledger_hash != LEDGER_HASH
        or hypothesis.mechanism is not ResearchMechanism.TURNOVER_CONTROL
        or hypothesis.hypothesis_hash != HYPOTHESIS_HASH
        or hypothesis.status is not HypothesisStatus.PROPOSED
        or ledger.future_sequence[3] is not ResearchMechanism.TURNOVER_CONTROL
        or specification.specification_hash != SEMANTIC_SPECIFICATION_HASH
        or amendment.amendment_hash != READINESS_AMENDMENT_HASH
        or development_protocol.protocol_hash != DEVELOPMENT_PROTOCOL_HASH
        or evaluation.evaluation_hash != DEVELOPMENT_EVALUATION_HASH
        or evaluation.development_protocol_hash != DEVELOPMENT_PROTOCOL_HASH
        or evaluation.development_state != "OBSERVED_FOR_TURNOVER_CONTROL_DEVELOPMENT"
        or evaluation.logical_observations != 1
        or evaluation.selected_candidate != 25
        or evaluation.anomaly_state != "NO_IMPLEMENTATION_ANOMALY"
        or supports != {25: 3, 50: 3}
        or evaluation.validation_state != "NOT_EXECUTED_FOR_TURNOVER_CONTROL"
        or evaluation.validation_strategy_runs != 0
        or replay.evaluation_hash != evaluation.evaluation_hash
        or replay.logical_observation_delta != 0
        or not replay.strategy_result_hashes_equal
        or not replay.strategy_metrics_hashes_equal
        or not replay.benchmark_result_hashes_equal
        or not replay.benchmark_metrics_hashes_equal
        or not replay.decisions_equal
        or not replay.selection_equal
    ):
        raise RuntimeError("M1-37 authority gate failed.")
    return _load_validation_snapshot_metadata()


def _validate_cost_identity() -> None:
    costs = ExecutionCostConfig(
        commission=CommissionSpec(
            model_type=CommissionModelType.PROPORTIONAL,
            rate=Decimal("0.001"),
        ),
        slippage=SlippageSpec(
            model_type=SlippageModelType.BPS,
            bps=Decimal("5"),
        ),
    )
    if compute_execution_cost_hash(costs) != EXECUTION_COST_HASH:
        raise RuntimeError("Validation execution-cost identity changed.")


def _code_provenance() -> str:
    paths = (
        ROOT / "quantos/research/turnover_control_validation_models.py",
        ROOT / "quantos/research/turnover_control_validation_artifacts.py",
        ROOT / "scripts/freeze_turnover_control_validation.py",
    )
    hashes = {
        path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in paths
    }
    return f"base_git:{BASE_COMMIT};sources:" + json.dumps(
        hashes,
        sort_keys=True,
        separators=(",", ":"),
    )


async def freeze() -> dict[str, object]:
    for credential in (
        "QUANTOS_TIINGO_API_TOKEN",
        "QUANTOS_ALPHA_VANTAGE_API_KEY",
    ):
        os.environ.pop(credential, None)
    store = TurnoverControlValidationProtocolStore(M1_37_ROOT)
    if store.protocol_path.exists() or store.seal_path.exists():
        raise RuntimeError("M1-37 artifacts already exist; replacement is prohibited.")
    metadata = _authority_gate()
    _validate_cost_identity()
    if _year_2027_metadata_count() != 0:
        raise RuntimeError("2027 local price metadata exists; fail closed.")

    historical_before = _historical_hashes()
    data_before = _core_data_metadata()
    snapshots_before = _snapshot_count()
    resources = create_database_resources(load_settings())
    try:
        production_before = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_before = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_before = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        approval_before = await _approval_count(resources.session_factory)
        if governance_before[1] != 8 or approval_before != 0:
            raise RuntimeError("Strategy governance baseline differs.")

        versions = SQLAlchemyStrategyVersionRepository(resources.session_factory)
        specifications = SQLAlchemyStrategySpecificationRepository(
            resources.session_factory
        )
        version = await versions.get_by_id(STRATEGY_VERSION_ID)
        specification = await specifications.get_by_strategy_version(
            STRATEGY_VERSION_ID
        )
        benchmark = await versions.get_by_id(BENCHMARK_VERSION_ID)
        benchmark_specification = await specifications.get_by_strategy_version(
            BENCHMARK_VERSION_ID
        )
        if (
            version is None
            or specification is None
            or specification.runtime is None
            or benchmark is None
            or benchmark_specification is None
            or benchmark_specification.runtime is None
            or version.status is not StrategyStatus.TESTING
            or version.spec_hash != STRATEGY_SPEC_HASH
            or version.code_hash != STRATEGY_CODE_HASH
            or version.git_commit != STRATEGY_GIT_COMMIT
            or benchmark.status is not StrategyStatus.TESTING
            or benchmark.spec_hash != BENCHMARK_SPEC_HASH
            or benchmark.code_hash != BENCHMARK_CODE_HASH
            or specification.runtime.runtime_id
            != "simple_trend_filter_turnover_hysteresis_target_percent"
            or benchmark_specification.runtime.runtime_id
            != "fully_invested_buy_and_hold"
        ):
            raise RuntimeError("Frozen StrategyVersion authority changed.")

        protocol = TurnoverControlValidationProtocol.create(
            code_provenance=_code_provenance()
        )
        store.write_protocol(protocol)
        if store.load_protocol() != protocol:
            raise RuntimeError("Validation Protocol durable reload differs.")
        seal = TurnoverControlValidationSeal.create(
            protocol,
            sealed_at=datetime.now(timezone.utc),
        )
        store.write_seal(protocol, seal)
        if store.load_seal(protocol) != seal:
            raise RuntimeError("Validation Seal durable reload differs.")

        production_after = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_after = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_after = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        approval_after = await _approval_count(resources.session_factory)
    finally:
        await resources.engine.dispose()

    if (
        production_after != production_before
        or research_after != research_before
        or governance_after != governance_before
        or approval_after != approval_before
        or _historical_hashes() != historical_before
        or _core_data_metadata() != data_before
        or _snapshot_count() != snapshots_before
        or _year_2027_metadata_count() != 0
    ):
        raise RuntimeError("M1-37 produced a prohibited side effect.")
    artifact_names = tuple(sorted(path.name for path in M1_37_ROOT.glob("*.json")))
    if artifact_names != ("validation_protocol.json", "validation_seal.json"):
        raise RuntimeError("M1-37 created an unauthorized artifact.")

    return {
        "status": "succeeded",
        "protocol_hash": protocol.protocol_hash,
        "seal_hash": seal.seal_hash,
        "seal_state": seal.protocol_state,
        "selected_candidate": 25,
        "comparator": 0,
        "candidate_50_status": "NOT_AUTHORIZED_FOR_VALIDATION",
        "validation_candidate_set": [0, 25],
        "validation_snapshot": metadata,
        "future_strategy_runs": 6,
        "future_benchmark_runs": 3,
        "current_strategy_runs": 0,
        "current_benchmark_runs": 0,
        "backtest_delta": 0,
        "metrics_delta": 0,
        "provider_calls": 0,
        "snapshot_delta": 0,
        "strategy_version_delta": 0,
        "approval_delta": 0,
        "production_delta": [0 for _ in PRODUCTION_MODELS],
        "validation_performance_access": 0,
        "validation_observation_count": 0,
        "authorization_issued": False,
        "year_2027_metadata_count": 0,
    }


def main() -> int:
    try:
        result = asyncio.run(freeze())
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
