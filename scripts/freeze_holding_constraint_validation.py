"""Freeze and seal M1-26 without opening Holding Constraint Validation data."""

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
from quantos.persistence.repositories import (
    SQLAlchemyStrategySpecificationRepository,
    SQLAlchemyStrategyVersionRepository,
)
from quantos.research.holding_constraint_development_artifacts import (
    HoldingConstraintDevelopmentProtocolStore,
)
from quantos.research.holding_constraint_development_evaluation_artifacts import (
    HoldingConstraintDevelopmentEvaluationStore,
)
from quantos.research.holding_constraint_readiness_artifacts import (
    HypothesisClosureReadinessStore,
)
from quantos.research.holding_constraint_validation_artifacts import (
    HoldingConstraintValidationProtocolStore,
)
from quantos.research.holding_constraint_validation_models import (
    BENCHMARK_CODE_HASH,
    BENCHMARK_SPEC_HASH,
    BENCHMARK_VERSION_ID,
    CANDIDATE_3_PARAMETER_HASH,
    COMPARATOR_PARAMETER_HASH,
    DEVELOPMENT_EVALUATION_HASH,
    DEVELOPMENT_PROTOCOL_HASH,
    EXECUTION_COST_HASH,
    HYPOTHESIS_1_CLOSURE_HASH,
    HYPOTHESIS_HASH,
    LEDGER_HASH,
    READINESS_HASH,
    SELECTED_PARAMETER_HASH,
    SPY_CANONICAL_V2_HASH,
    STRATEGY_CODE_HASH,
    STRATEGY_GIT_COMMIT,
    STRATEGY_SPEC_HASH,
    STRATEGY_VERSION_ID,
    VALIDATION_SNAPSHOT_HASH,
    HoldingConstraintValidationProtocol,
    HoldingConstraintValidationSeal,
)
from quantos.research.post_holdout_hypotheses_artifacts import (
    ResearchHypothesisArtifactStore,
)

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M1_16_ROOT = RESEARCH_ROOT / "m1-16"
M1_17_ROOT = RESEARCH_ROOT / "m1-17"
M1_23_ROOT = RESEARCH_ROOT / "m1-23"
M1_24_ROOT = RESEARCH_ROOT / "m1-24"
M1_25_ROOT = RESEARCH_ROOT / "m1-25"
M1_26_ROOT = RESEARCH_ROOT / "m1-26"
M1_26_BASE_COMMIT = "a0969d2cbbe649d2959cfaa2d2ff8bb78840524f"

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


async def _counts(
    session_factory: Any, models: Sequence[type[Any]]
) -> tuple[int, ...]:
    async with session_factory() as session:
        counts: list[int] = []
        for model in models:
            value = await session.scalar(select(func.count()).select_from(model))
            counts.append(int(value or 0))
        return tuple(counts)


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
        if not path.is_relative_to(M1_26_ROOT)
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


def _load_authority() -> None:
    closure_store = HypothesisClosureReadinessStore(M1_23_ROOT)
    closure = closure_store.load_closure()
    readiness = closure_store.load_readiness()
    ledger = ResearchHypothesisArtifactStore(M1_16_ROOT).load()
    development_protocol = HoldingConstraintDevelopmentProtocolStore(
        M1_24_ROOT
    ).load()
    evaluation = HoldingConstraintDevelopmentEvaluationStore(M1_25_ROOT).load()
    qualification = json.loads((M1_17_ROOT / "qualification.json").read_text())

    action_versions = qualification.get("validation_revision_binding", {}).get(
        "action_versions", []
    )
    action_hashes = {
        item.get("canonical_hash")
        for item in action_versions
        if isinstance(item, dict)
    }
    decisions = tuple(
        (item.candidate, item.supported_count)
        for item in evaluation.candidate_decisions
    )
    if (
        closure.closure_hash != HYPOTHESIS_1_CLOSURE_HASH
        or readiness.readiness_hash != READINESS_HASH
        or readiness.hypothesis_hash != HYPOTHESIS_HASH
        or ledger.ledger_hash != LEDGER_HASH
        or development_protocol.protocol_hash != DEVELOPMENT_PROTOCOL_HASH
        or evaluation.evaluation_hash != DEVELOPMENT_EVALUATION_HASH
        or evaluation.development_protocol_hash != DEVELOPMENT_PROTOCOL_HASH
        or evaluation.selected_candidate != 2
        or evaluation.development_state
        != "OBSERVED_FOR_HOLDING_CONSTRAINT_DEVELOPMENT"
        or evaluation.validation_state
        != "NOT_EXECUTED_FOR_HOLDING_CONSTRAINT"
        or evaluation.candidate_parameter_hashes
        != (
            COMPARATOR_PARAMETER_HASH,
            SELECTED_PARAMETER_HASH,
            CANDIDATE_3_PARAMETER_HASH,
        )
        or decisions != ((2, 3), (3, 2))
        or qualification.get("validation_snapshot", {}).get("snapshot_hash")
        != VALIDATION_SNAPSHOT_HASH
        or SPY_CANONICAL_V2_HASH not in action_hashes
    ):
        raise RuntimeError("M1-16 through M1-25 authority integrity failed.")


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
        ROOT / "quantos/research/holding_constraint_validation_models.py",
        ROOT / "quantos/research/holding_constraint_validation_artifacts.py",
        ROOT / "scripts/freeze_holding_constraint_validation.py",
    )
    hashes = {
        path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in paths
    }
    return (
        f"base_git:{M1_26_BASE_COMMIT};sources:"
        + json.dumps(hashes, sort_keys=True, separators=(",", ":"))
    )


async def freeze() -> dict[str, object]:
    os.environ.pop("QUANTOS_TIINGO_API_TOKEN", None)
    os.environ.pop("QUANTOS_ALPHA_VANTAGE_API_KEY", None)
    _load_authority()
    _validate_cost_identity()
    year_2027_before = _year_2027_metadata_count()
    if year_2027_before != 0:
        raise RuntimeError("2027 local price metadata exists; fail closed.")

    historical_before = _historical_hashes()
    data_before = _core_data_metadata()
    snapshots_before = _snapshot_count()
    resources = create_database_resources(load_settings())
    try:
        research_before = await _counts(resources.session_factory, RESEARCH_MODELS)
        production_before = await _counts(resources.session_factory, PRODUCTION_MODELS)
        governance_before = await _counts(resources.session_factory, GOVERNANCE_MODELS)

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
            or benchmark is None
            or benchmark_specification is None
            or version.status is not StrategyStatus.TESTING
            or version.spec_hash != STRATEGY_SPEC_HASH
            or version.code_hash != STRATEGY_CODE_HASH
            or version.git_commit != STRATEGY_GIT_COMMIT
            or benchmark.status is not StrategyStatus.TESTING
            or benchmark.spec_hash != BENCHMARK_SPEC_HASH
            or benchmark.code_hash != BENCHMARK_CODE_HASH
        ):
            raise RuntimeError("Frozen StrategyVersion authority changed.")

        protocol = HoldingConstraintValidationProtocol.create(
            code_provenance=_code_provenance()
        )
        store = HoldingConstraintValidationProtocolStore(M1_26_ROOT)
        if store.protocol_path.exists() or store.seal_path.exists():
            existing_protocol = store.load_protocol()
            existing_seal = store.load_seal()
            if existing_protocol != protocol:
                raise RuntimeError("Existing M1-26 protocol identity differs.")
            seal = existing_seal
        else:
            store.write_protocol(protocol)
            if store.load_protocol() != protocol:
                raise RuntimeError("Protocol durable reload differs before sealing.")
            seal = HoldingConstraintValidationSeal.create(
                protocol, sealed_at=datetime.now(timezone.utc)
            )
            store.write_seal(seal)
        if store.load_protocol() != protocol or store.load_seal() != seal:
            raise RuntimeError("M1-26 disk reload differs.")

        research_after = await _counts(resources.session_factory, RESEARCH_MODELS)
        production_after = await _counts(resources.session_factory, PRODUCTION_MODELS)
        governance_after = await _counts(resources.session_factory, GOVERNANCE_MODELS)
    finally:
        await resources.engine.dispose()

    if (
        research_after != research_before
        or production_after != production_before
        or governance_after != governance_before
        or _snapshot_count() != snapshots_before
        or _historical_hashes() != historical_before
        or _core_data_metadata() != data_before
        or _year_2027_metadata_count() != year_2027_before
    ):
        raise RuntimeError("M1-26 produced a prohibited side effect.")
    if tuple(path.name for path in M1_26_ROOT.glob("*.json")) not in (
        ("validation_protocol.json", "validation_seal.json"),
        ("validation_seal.json", "validation_protocol.json"),
    ):
        raise RuntimeError("M1-26 created an unauthorized artifact.")

    return {
        "status": "succeeded",
        "protocol_hash": protocol.protocol_hash,
        "seal_hash": seal.seal_hash,
        "protocol_state": seal.protocol_state,
        "validation_state": protocol.validation_state,
        "selected_candidate": protocol.selected_candidate.minimum_holding_bars,
        "comparator": protocol.comparator.minimum_holding_bars,
        "candidate_3_status": protocol.candidate_3.role,
        "future_selected_runs": 3,
        "future_comparator_runs": 3,
        "future_benchmark_runs": 3,
        "development_runs": 0,
        "validation_selected_runs": 0,
        "validation_comparator_runs": 0,
        "validation_benchmark_runs": 0,
        "provider_calls": 0,
        "backtest_delta": [0, 0, 0],
        "production_delta": [0 for _ in PRODUCTION_MODELS],
        "governance_delta": [0, 0],
        "snapshot_delta": 0,
        "year_2027_metadata_count": year_2027_before,
        "execution_authorization_created": False,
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
