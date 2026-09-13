"""Freeze and seal M1-20 without opening Validation market data."""

from __future__ import annotations

import asyncio
import json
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
from quantos.data.real_market.independent_research_models import (
    IndependentResearchDatasetQualification,
    ResearchDatasetFoundationBinding,
)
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
from quantos.research.holdout_artifacts import HoldoutProtocolArtifactStore
from quantos.research.holdout_attribution_artifacts import (
    HoldoutAttributionArtifactStore,
)
from quantos.research.holdout_dataset_artifacts import HoldoutDatasetArtifactStore
from quantos.research.holdout_execution_artifacts import (
    StrictHoldoutExecutionArtifactStore,
)
from quantos.research.hypothesis_development_artifacts import (
    HypothesisDevelopmentProtocolStore,
)
from quantos.research.post_holdout_hypotheses_artifacts import (
    ResearchHypothesisArtifactStore,
)
from quantos.research.signal_persistence_development_artifacts import (
    SignalPersistenceDevelopmentEvaluationStore,
)
from quantos.research.signal_persistence_validation_artifacts import (
    SignalPersistenceValidationProtocolStore,
)
from quantos.research.signal_persistence_validation_models import (
    COMPARATOR_PARAMETER_HASH,
    DEVELOPMENT_EVALUATION_HASH,
    DEVELOPMENT_PROTOCOL_HASH,
    EXECUTION_COST_HASH,
    FOUNDATION_BINDING_HASH,
    HYPOTHESIS_HASH,
    SELECTED_PARAMETER_HASH,
    SPY_CANONICAL_V2_HASH,
    STRATEGY_CODE_HASH,
    STRATEGY_SPEC_HASH,
    STRATEGY_VERSION_ID,
    VALIDATION_SNAPSHOT_HASH,
    SignalPersistenceValidationProtocol,
    ValidationProtocolSeal,
)

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M1_20_ROOT = RESEARCH_ROOT / "m1-20"
M1_20_BASE_COMMIT = "af246c4de60e96cc604ac35960877778692ab114"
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


def _validate_historical_artifacts() -> tuple[Any, Any]:
    HoldoutProtocolArtifactStore(RESEARCH_ROOT / "m1-12").load()
    HoldoutDatasetArtifactStore(RESEARCH_ROOT / "m1-13").load()
    execution = StrictHoldoutExecutionArtifactStore(RESEARCH_ROOT / "m1-14")
    execution.load_authorization()
    execution.load_seal()
    execution.load_attempt()
    execution.load_formal_result()
    execution.load_replay_result()
    execution.load_observation()
    execution.load_completion()
    HoldoutAttributionArtifactStore(RESEARCH_ROOT / "m1-15").load()
    ledger = ResearchHypothesisArtifactStore(RESEARCH_ROOT / "m1-16").load()
    qualification = IndependentResearchDatasetQualification.model_validate_json(
        (RESEARCH_ROOT / "m1-17" / "qualification.json").read_bytes()
    )
    binding = ResearchDatasetFoundationBinding.model_validate_json(
        (RESEARCH_ROOT / "m1-17" / "binding.json").read_bytes()
    )
    development_protocol = HypothesisDevelopmentProtocolStore(
        RESEARCH_ROOT / "m1-18"
    ).load()
    evaluation = SignalPersistenceDevelopmentEvaluationStore(
        RESEARCH_ROOT / "m1-19"
    ).load()
    if (
        ledger.ledger_hash != qualification.ledger_hash
        or binding.binding_hash != FOUNDATION_BINDING_HASH
        or binding.qualification_hash != qualification.qualification_hash
        or binding.validation_snapshot_hash != VALIDATION_SNAPSHOT_HASH
        or development_protocol.protocol_hash != DEVELOPMENT_PROTOCOL_HASH
        or development_protocol.hypothesis_hash != HYPOTHESIS_HASH
        or development_protocol.foundation_hash != FOUNDATION_BINDING_HASH
        or development_protocol.validation_snapshot_hash != VALIDATION_SNAPSHOT_HASH
        or evaluation.evaluation_hash != DEVELOPMENT_EVALUATION_HASH
        or evaluation.protocol_hash != DEVELOPMENT_PROTOCOL_HASH
        or evaluation.hypothesis_hash != HYPOTHESIS_HASH
        or evaluation.foundation_binding_hash != FOUNDATION_BINDING_HASH
        or evaluation.selected_candidate != 2
        or evaluation.development_state
        != "OBSERVED_FOR_SIGNAL_PERSISTENCE_DEVELOPMENT"
        or evaluation.validation_state != "VALIDATION_RESERVED_UNOPENED"
        or evaluation.selection_reason
        != (
            "candidate 2 satisfied the multi-instrument mechanism criterion; "
            "the pre-registered smaller-change preference applies"
        )
        or tuple(
            (item.candidate, item.supported_count)
            for item in evaluation.candidate_decisions
        )
        != ((2, 3), (3, 3))
    ):
        raise RuntimeError("M1-12 through M1-19 authority integrity failed.")
    action_hashes = {
        item.canonical_hash
        for item in qualification.validation_revision_binding.action_versions
    }
    if SPY_CANONICAL_V2_HASH not in action_hashes:
        raise RuntimeError("Validation SPY canonical-v2 binding is absent.")
    return development_protocol, evaluation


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


async def freeze() -> dict[str, object]:
    _, evaluation = _validate_historical_artifacts()
    _validate_cost_identity()
    count_2027 = _year_2027_metadata_count()
    if count_2027 != 0:
        raise RuntimeError("2027 local price metadata exists; fail closed.")
    if (
        evaluation.candidate_parameter_hashes[1] != SELECTED_PARAMETER_HASH
        or evaluation.candidate_parameter_hashes[0] != COMPARATOR_PARAMETER_HASH
    ):
        raise RuntimeError("Selected or comparator parameter identity changed.")

    settings = load_settings()
    resources = create_database_resources(settings)
    try:
        before_research = await _counts(resources.session_factory, RESEARCH_MODELS)
        before_production = await _counts(resources.session_factory, PRODUCTION_MODELS)
        before_governance = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        before_snapshots = len(
            tuple((DATA_ROOT / "snapshots").glob("*/snapshot.json"))
        )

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
            or version.status is not StrategyStatus.TESTING
            or version.spec_hash != STRATEGY_SPEC_HASH
            or version.code_hash != STRATEGY_CODE_HASH
        ):
            raise RuntimeError("Validation StrategyVersion authority changed.")

        protocol = SignalPersistenceValidationProtocol.create(
            code_provenance=(
                f"git:{M1_20_BASE_COMMIT};scope:m1-20-validation-protocol"
            )
        )
        store = SignalPersistenceValidationProtocolStore(M1_20_ROOT)
        if store.protocol_path.exists() or store.seal_path.exists():
            existing_protocol = store.load_protocol()
            existing_seal = store.load_seal()
            if existing_protocol != protocol:
                raise RuntimeError("Existing Validation protocol identity differs.")
            seal = existing_seal
        else:
            seal = ValidationProtocolSeal.create(
                protocol, sealed_at=datetime.now(timezone.utc)
            )
            store.write_protocol(protocol)
            store.write_seal(seal)
        if store.load_protocol() != protocol or store.load_seal() != seal:
            raise RuntimeError("Validation protocol disk reload differs.")

        after_research = await _counts(resources.session_factory, RESEARCH_MODELS)
        after_production = await _counts(resources.session_factory, PRODUCTION_MODELS)
        after_governance = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        after_snapshots = len(
            tuple((DATA_ROOT / "snapshots").glob("*/snapshot.json"))
        )
        if (
            before_research != after_research
            or before_production != after_production
            or before_governance != after_governance
            or before_snapshots != after_snapshots
        ):
            raise RuntimeError("M1-20 produced a prohibited side effect.")

        return {
            "status": "succeeded",
            "protocol_hash": protocol.protocol_hash,
            "seal_hash": seal.seal_hash,
            "development_evaluation_hash": evaluation.evaluation_hash,
            "selected_candidate": protocol.selected_candidate,
            "baseline_comparator": protocol.fixed_baseline_comparator,
            "candidate_3_status": protocol.candidate_3_status,
            "validation_state": protocol.validation_state,
            "protocol_state": seal.protocol_state,
            "future_selected_runs": 3,
            "future_comparator_runs": 3,
            "future_benchmark_runs": 3,
            "development_runs": 0,
            "validation_selected_runs": 0,
            "validation_comparator_runs": 0,
            "validation_benchmark_runs": 0,
            "provider_calls": 0,
            "backtest_delta": tuple(
                after - before
                for before, after in zip(before_research, after_research)
            ),
            "production_delta": tuple(
                after - before
                for before, after in zip(before_production, after_production)
            ),
            "governance_delta": tuple(
                after - before
                for before, after in zip(before_governance, after_governance)
            ),
            "snapshot_delta": after_snapshots - before_snapshots,
            "year_2027_state": protocol.year_2027_state,
            "year_2027_metadata_count": count_2027,
            "execution_authorization_created": (
                seal.execution_authorization_created
            ),
        }
    finally:
        await resources.engine.dispose()


def main() -> int:
    try:
        result = asyncio.run(freeze())
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
