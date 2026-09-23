"""Freeze M1-44 Economic Carry Validation without opening performance data."""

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
from quantos.research.economic_carry_development_artifacts import (
    EconomicCarryDevelopmentProtocolStore,
)
from quantos.research.economic_carry_development_evaluation_artifacts import (
    EconomicCarryDevelopmentEvaluationStore,
)
from quantos.research.economic_carry_semantic_artifacts import (
    EconomicCarrySemanticArtifactStore,
)
from quantos.research.economic_carry_validation_artifacts import (
    EconomicCarryValidationProtocolStore,
)
from quantos.research.economic_carry_validation_models import (
    CORPORATE_ACTION_BINDING_HASH,
    CORPORATE_ACTION_COMPONENT_HASHES,
    CORPORATE_ACTION_QUALIFICATION_HASH,
    DEVELOPMENT_EVALUATION_HASH,
    DEVELOPMENT_EXECUTION_CA_COMPONENT_HASHES,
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
    VALIDATION_REVISION_BINDING_HASH,
    VALIDATION_SNAPSHOT_HASH,
    VALIDATION_SNAPSHOT_ID,
    EconomicCarryValidationProtocol,
    EconomicCarryValidationSeal,
)
from quantos.research.post_holdout_hypotheses_artifacts import (
    ResearchHypothesisArtifactStore,
)
from quantos.research.post_holdout_hypotheses_models import (
    HypothesisStatus,
    ResearchMechanism,
)

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M1_16_ROOT = RESEARCH_ROOT / "m1-16"
M1_17_ROOT = RESEARCH_ROOT / "m1-17"
M1_41_ROOT = RESEARCH_ROOT / "m1-41"
M1_42_ROOT = RESEARCH_ROOT / "m1-42"
M1_43_ROOT = RESEARCH_ROOT / "m1-43"
M1_44_ROOT = RESEARCH_ROOT / "m1-44"
BASE_COMMIT = "9d2cc39c07095d84ee85e9ee88b087d166302603"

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
        if not path.is_relative_to(M1_44_ROOT)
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
    binding = json.loads((M1_17_ROOT / "binding.json").read_text())
    snapshot = qualification.get("validation_snapshot")
    revision = qualification.get("validation_revision_binding")
    if not isinstance(snapshot, dict) or not isinstance(revision, dict):
        raise RuntimeError("Validation Snapshot authority metadata is absent.")
    snapshot_path = (
        DATA_ROOT / "snapshots" / str(VALIDATION_SNAPSHOT_ID) / "snapshot.json"
    )
    manifest = json.loads(snapshot_path.read_text())
    scope = manifest.get("scope")
    components = manifest.get("components")
    expected_instruments = [
        {"symbol": "SPY", "exchange": "ARCX"},
        {"symbol": "QQQ", "exchange": "XNAS"},
        {"symbol": "IWM", "exchange": "ARCX"},
    ]
    if not isinstance(components, list):
        raise RuntimeError("Validation Snapshot component manifest is malformed.")
    action_components = [
        item
        for item in components
        if isinstance(item, dict)
        and item.get("component_type") == "corporate_action_file"
    ]
    if (
        snapshot.get("snapshot_id") != str(VALIDATION_SNAPSHOT_ID)
        or snapshot.get("snapshot_hash") != VALIDATION_SNAPSHOT_HASH
        or manifest.get("snapshot_id") != str(VALIDATION_SNAPSHOT_ID)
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
        or revision.get("binding_hash") != VALIDATION_REVISION_BINDING_HASH
        or binding.get("qualification_hash") != CORPORATE_ACTION_QUALIFICATION_HASH
        or binding.get("binding_hash") != CORPORATE_ACTION_BINDING_HASH
        or binding.get("validation_revision_binding_hash")
        != VALIDATION_REVISION_BINDING_HASH
        or len(action_components) != 10
        or {item.get("year") for item in action_components}
        != {2017, 2018, 2019, 2020, 2021}
        or any(
            item.get("source") != "tiingo:eod:v1"
            or not isinstance(item.get("content_hash"), str)
            or len(str(item.get("content_hash"))) != 64
            for item in action_components
        )
    ):
        raise RuntimeError("Validation Snapshot or CA manifest identity differs.")
    return {
        "snapshot_id": str(VALIDATION_SNAPSHOT_ID),
        "snapshot_hash": VALIDATION_SNAPSHOT_HASH,
        "technical_context": "[2017-12-01, 2018-01-01)",
        "evaluation": "[2018-01-01, 2022-01-01)",
        "corporate_action_manifest_components": len(action_components),
    }


def _authority_gate() -> dict[str, object]:
    ledger = ResearchHypothesisArtifactStore(M1_16_ROOT).load()
    hypothesis = ledger.hypotheses[4]
    semantic_store = EconomicCarrySemanticArtifactStore(M1_41_ROOT)
    specification = semantic_store.load_specification()
    amendment = semantic_store.load_amendment()
    development_protocol = EconomicCarryDevelopmentProtocolStore(M1_42_ROOT).load()
    evaluation_store = EconomicCarryDevelopmentEvaluationStore(M1_43_ROOT)
    evaluation = evaluation_store.load_evaluation()
    replay = evaluation_store.load_replay(evaluation)
    supports = {
        item.candidate: item.supported_instrument_count
        for item in evaluation.candidate_claim_decisions
    }
    if (
        ledger.ledger_hash != LEDGER_HASH
        or hypothesis.mechanism is not ResearchMechanism.ECONOMIC_CARRY
        or hypothesis.hypothesis_hash != HYPOTHESIS_HASH
        or hypothesis.status is not HypothesisStatus.PROPOSED
        or ledger.future_sequence[4] is not ResearchMechanism.ECONOMIC_CARRY
        or specification.specification_hash != SEMANTIC_SPECIFICATION_HASH
        or amendment.amendment_hash != READINESS_AMENDMENT_HASH
        or development_protocol.protocol_hash != DEVELOPMENT_PROTOCOL_HASH
        or evaluation.evaluation_hash != DEVELOPMENT_EVALUATION_HASH
        or evaluation.development_protocol_hash != DEVELOPMENT_PROTOCOL_HASH
        or evaluation.development_state
        != "OBSERVED_FOR_ECONOMIC_CARRY_DEVELOPMENT"
        or evaluation.logical_observations != 1
        or evaluation.selected_candidate != 1
        or evaluation.anomaly_state
        != "NO_IMPLEMENTATION_OR_ACCOUNTING_ANOMALY"
        or supports != {1: 3, 2: 3}
        or evaluation.validation_state != "NOT_EXECUTED_FOR_ECONOMIC_CARRY"
        or evaluation.validation_strategy_runs != 0
        or evaluation.validation_accounting_runs != 0
        or evaluation.validation_entitlement_metrics != 0
        or evaluation.corporate_action_component_hashes
        != CORPORATE_ACTION_COMPONENT_HASHES
        or evaluation.execution_corporate_action_component_hashes
        != DEVELOPMENT_EXECUTION_CA_COMPONENT_HASHES
        or replay.evaluation_hash != evaluation.evaluation_hash
        or replay.logical_observation_delta != 0
        or not replay.strategy_result_hashes_equal
        or not replay.strategy_metrics_hashes_equal
        or not replay.diagnostics_equal
        or not replay.entitlement_metrics_equal
        or not replay.decisions_equal
        or not replay.selection_equal
    ):
        raise RuntimeError("M1-44 authority gate failed.")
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
        ROOT / "quantos/research/economic_carry_validation_models.py",
        ROOT / "quantos/research/economic_carry_validation_artifacts.py",
        ROOT / "scripts/freeze_economic_carry_validation.py",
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
    store = EconomicCarryValidationProtocolStore(M1_44_ROOT)
    if store.protocol_path.exists() or store.seal_path.exists():
        raise RuntimeError("M1-44 artifacts already exist; replacement is prohibited.")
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

        versions = SQLAlchemyStrategyVersionRepository(resources.session_factory)
        specifications = SQLAlchemyStrategySpecificationRepository(
            resources.session_factory
        )
        version = await versions.get_by_id(STRATEGY_VERSION_ID)
        specification = await specifications.get_by_strategy_version(
            STRATEGY_VERSION_ID
        )
        if (
            version is None
            or specification is None
            or specification.runtime is None
            or version.status is not StrategyStatus.TESTING
            or version.spec_hash != STRATEGY_SPEC_HASH
            or version.code_hash != STRATEGY_CODE_HASH
            or version.git_commit != STRATEGY_GIT_COMMIT
            or specification.runtime.runtime_id
            != "simple_trend_filter_exit_continuity_grace_target_percent"
            or specification.runtime.runtime_version != "1.0.0"
            or approval_before != 0
        ):
            raise RuntimeError("Frozen StrategyVersion authority changed.")

        protocol = EconomicCarryValidationProtocol.create(
            code_provenance=_code_provenance()
        )
        store.write_protocol(protocol)
        if store.load_protocol() != protocol:
            raise RuntimeError("Validation Protocol durable reload differs.")
        seal = EconomicCarryValidationSeal.create(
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
        raise RuntimeError("M1-44 produced a prohibited side effect.")
    artifact_names = tuple(sorted(path.name for path in M1_44_ROOT.glob("*.json")))
    if artifact_names != ("validation_protocol.json", "validation_seal.json"):
        raise RuntimeError("M1-44 created an unauthorized artifact.")

    return {
        "status": "succeeded",
        "protocol_hash": protocol.protocol_hash,
        "seal_hash": seal.seal_hash,
        "seal_state": seal.protocol_state,
        "selected_candidate": 1,
        "comparator": 0,
        "candidate_2_status": "NOT_AUTHORIZED_FOR_VALIDATION",
        "validation_candidate_set": [0, 1],
        "validation_snapshot": metadata,
        "future_strategy_runs": 6,
        "future_benchmark_runs": 0,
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
        "validation_accounting_runs": 0,
        "validation_entitlement_metrics": 0,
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
