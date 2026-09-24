"""Build M1-22 from frozen evidence without running research."""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

from sqlalchemy import func, select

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
from quantos.persistence.repositories import SQLAlchemyStrategyVersionRepository
from quantos.research.hypothesis_development_artifacts import (
    HypothesisDevelopmentProtocolStore,
)
from quantos.research.post_holdout_hypotheses_artifacts import (
    ResearchHypothesisArtifactStore,
)
from quantos.research.signal_persistence_development_artifacts import (
    SignalPersistenceDevelopmentEvaluationStore,
)
from quantos.research.signal_persistence_evidence_synthesis_artifacts import (
    SignalPersistenceEvidenceSynthesisStore,
)
from quantos.research.signal_persistence_evidence_synthesis_models import (
    DEVELOPMENT_EVALUATION_HASH,
    DEVELOPMENT_PROTOCOL_HASH,
    HYPOTHESIS_HASH,
    VALIDATION_EVALUATION_HASH,
    VALIDATION_PROTOCOL_HASH,
    VALIDATION_SEAL_HASH,
    ContaminationStatus,
    CostBurdenEvidence,
    EconomicEvidenceAssessment,
    Instrument,
    MechanismDirectionEvidence,
    MechanismReplicationAssessment,
    MechanismReplicationRow,
    Period,
    PeriodInstrumentEvidence,
    ReadinessDimension,
    SecondaryMechanismEvidence,
    StrictHoldoutReadinessAssessment,
    SynthesisSideEffects,
    finalize_synthesis,
)
from quantos.research.signal_persistence_validation_artifacts import (
    SignalPersistenceValidationProtocolStore,
)
from quantos.research.signal_persistence_validation_execution_artifacts import (
    SignalPersistenceValidationExecutionStore,
)
from quantos.research.signal_persistence_validation_models import (
    CANDIDATE_3_PARAMETER_HASH,
    COMPARATOR_PARAMETER_HASH,
    SELECTED_PARAMETER_HASH,
    STRATEGY_VERSION_ID,
)

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M1_16_ROOT = RESEARCH_ROOT / "m1-16"
M1_18_ROOT = RESEARCH_ROOT / "m1-18"
M1_19_ROOT = RESEARCH_ROOT / "m1-19"
M1_20_ROOT = RESEARCH_ROOT / "m1-20"
M1_21_ROOT = RESEARCH_ROOT / "m1-21"
M1_22_ROOT = RESEARCH_ROOT / "m1-22"
BASE_COMMIT = "2e2b1ebfe654be7f211615dce8f3383864dba272"
INSTRUMENTS: tuple[Instrument, Instrument, Instrument] = ("SPY", "QQQ", "IWM")
PERIODS: tuple[Period, Period] = ("DEVELOPMENT", "VALIDATION")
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
        values: list[int] = []
        for model in models:
            count = await session.scalar(select(func.count()).select_from(model))
            values.append(int(count or 0))
        return tuple(values)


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
        if not path.is_relative_to(M1_22_ROOT)
        and not path.is_relative_to(RESEARCH_ROOT / "backtests")
    }


def _data_metadata() -> tuple[tuple[str, int, int], ...]:
    rows = []
    for path in DATA_ROOT.rglob("*"):
        if path.is_file() and not path.is_relative_to(M1_22_ROOT):
            stat = path.stat()
            rows.append(
                (path.relative_to(DATA_ROOT).as_posix(), stat.st_size, stat.st_mtime_ns)
            )
    return tuple(sorted(rows))


def _direction(
    *,
    period: Period,
    instrument: Instrument,
    transitions: int,
    short_ratio: Decimal,
    turnover: Decimal,
    cost: Decimal,
) -> MechanismDirectionEvidence:
    checks = (transitions <= 0, short_ratio <= 0, turnover <= 0, cost <= 0)
    return MechanismDirectionEvidence(
        period=period,
        instrument=instrument,
        regime_transitions_delta=transitions,
        short_cycle_ratio_delta=short_ratio,
        turnover_delta=turnover,
        execution_cost_delta=cost,
        transitions_nonincrease=checks[0],
        short_cycle_ratio_nonincrease=checks[1],
        turnover_nonincrease=checks[2],
        execution_cost_nonincrease=checks[3],
        supported=all(checks),
    )


def _readiness_dimensions() -> tuple[ReadinessDimension, ...]:
    return (
        ReadinessDimension(
            dimension="MECHANISM_REPLICATION",
            state="SUPPORTIVE",
            evidence="Development and Validation each support 3 of 3 instruments.",
        ),
        ReadinessDimension(
            dimension="CROSS_INSTRUMENT_CONSISTENCY",
            state="SUPPORTIVE",
            evidence="All three instruments repeat all four non-increase directions.",
        ),
        ReadinessDimension(
            dimension="DEVELOPMENT_VALIDATION_INDEPENDENCE",
            state="SATISFIED",
            evidence="Only separate frozen evaluation artifacts are synthesized.",
        ),
        ReadinessDimension(
            dimension="PARAMETER_FREEZE_INTEGRITY",
            state="SATISFIED",
            evidence="Candidate 2 and all fixed protocol identities remain unchanged.",
        ),
        ReadinessDimension(
            dimension="ECONOMIC_EVIDENCE_CONSISTENCY",
            state="CONCERN",
            evidence="Candidate-versus-Comparator economic directions are mixed.",
        ),
        ReadinessDimension(
            dimension="TRANSACTION_COST_BURDEN",
            state="CONCERN",
            evidence="Modeled cost remains material relative to initial capital.",
        ),
        ReadinessDimension(
            dimension="BENCHMARK_GAP",
            state="CONCERN",
            evidence="All six fully invested Benchmarks have higher total return.",
        ),
        ReadinessDimension(
            dimension="MODEL_SIMPLICITY",
            state="SUPPORTIVE",
            evidence="One confirmation mechanism changes a simple SMA5 regime.",
        ),
        ReadinessDimension(
            dimension="DATA_ACCOUNTING_INTEGRITY",
            state="SATISFIED",
            evidence="Frozen Snapshot and corporate-action identities remain intact.",
        ),
        ReadinessDimension(
            dimension="REMAINING_DEGREES_OF_FREEDOM",
            state="PROTECTED",
            evidence="Candidate 2 cannot be tuned after both periods were observed.",
        ),
        ReadinessDimension(
            dimension="YEAR_2027_CONTAMINATION_STATUS",
            state="PROTECTED",
            evidence="2027 metadata is absent and no Provider access is permitted.",
        ),
        ReadinessDimension(
            dimension="GOVERNANCE_READINESS",
            state="SATISFIED",
            evidence="Strategy remains TESTING with no new approval or live authority.",
        ),
    )


def _build_synthesis(
    development: Any,
    validation: Any,
    ledger: Any,
    *,
    code_provenance: str,
) -> Any:
    development_runs = {
        (item.instrument, item.candidate): item
        for item in development.formal_strategy_runs
    }
    development_benchmarks = {
        item.instrument: item for item in development.formal_benchmark_runs
    }
    development_comparisons = {
        item.instrument: item
        for item in development.comparisons
        if item.candidate == 2
    }
    validation_selected = {
        item.instrument: item for item in validation.formal_selected_runs
    }
    validation_comparators = {
        item.instrument: item for item in validation.formal_comparator_runs
    }
    validation_benchmarks = {
        item.instrument: item for item in validation.formal_benchmark_runs
    }
    validation_support = {
        item.instrument: item for item in validation.instrument_support
    }

    replication_rows = []
    layers = []
    costs = []
    secondary = []
    for period in PERIODS:
        for instrument in INSTRUMENTS:
            if period == "DEVELOPMENT":
                candidate = development_runs[(instrument, 2)]
                comparator = development_runs[(instrument, 1)]
                benchmark = development_benchmarks[instrument]
            else:
                candidate = validation_selected[instrument]
                comparator = validation_comparators[instrument]
                benchmark = validation_benchmarks[instrument]
            layers.append(
                PeriodInstrumentEvidence(
                    period=period,
                    instrument=instrument,
                    candidate=candidate.economic,
                    comparator=comparator.economic,
                    benchmark=benchmark.economic,
                    candidate_mechanism=candidate.mechanism,
                    comparator_mechanism=comparator.mechanism,
                )
            )
            costs.append(
                CostBurdenEvidence(
                    period=period,
                    instrument=instrument,
                    turnover=candidate.mechanism.turnover,
                    execution_cost=candidate.mechanism.execution_cost,
                    cost_to_initial_capital=(
                        candidate.mechanism.execution_cost / Decimal("10000")
                    ),
                )
            )
            secondary.append(
                SecondaryMechanismEvidence(
                    period=period,
                    instrument=instrument,
                    average_holding_duration_delta=(
                        candidate.mechanism.average_holding_duration
                        - comparator.mechanism.average_holding_duration
                    ),
                    time_invested_delta=(
                        candidate.mechanism.time_invested
                        - comparator.mechanism.time_invested
                    ),
                    average_capital_deployed_delta=(
                        candidate.mechanism.average_capital_deployed
                        - comparator.mechanism.average_capital_deployed
                    ),
                    dividend_income_delta=(
                        candidate.economic.dividend_income
                        - comparator.economic.dividend_income
                    ),
                )
            )

    for instrument in INSTRUMENTS:
        development_delta = development_comparisons[instrument].delta
        validation_delta = validation_support[instrument].delta
        development_direction = _direction(
            period="DEVELOPMENT",
            instrument=instrument,
            transitions=development_delta.regime_transitions,
            short_ratio=development_delta.short_cycle_ratio,
            turnover=development_delta.turnover,
            cost=development_delta.execution_cost,
        )
        validation_direction = _direction(
            period="VALIDATION",
            instrument=instrument,
            transitions=validation_delta.regime_transitions,
            short_ratio=validation_delta.short_cycle_ratio,
            turnover=validation_delta.turnover,
            cost=validation_delta.execution_cost,
        )
        replication_rows.append(
            MechanismReplicationRow(
                instrument=instrument,
                development=development_direction,
                validation=validation_direction,
                replicated=(
                    development_direction.supported
                    and validation_direction.supported
                ),
            )
        )

    replication = MechanismReplicationAssessment.create(
        cast(Any, tuple(replication_rows))
    )
    economic = EconomicEvidenceAssessment.create(cast(Any, tuple(layers)))
    readiness = StrictHoldoutReadinessAssessment.create(
        dimensions=_readiness_dimensions(),
        mechanism_state=replication.state,
        economic_state=economic.state,
        integrity_verified=True,
        year_2027_state="NOT_FETCHED / NOT_OBSERVED",
        year_2027_metadata_count=0,
    )
    status_2025 = ledger.contamination_map.status_for(2025)
    status_2026 = ledger.contamination_map.status_for(2026)
    status_2027 = ledger.contamination_map.status_for(2027)
    contamination = (
        ContaminationStatus(
            interval="2010-2017",
            state="OBSERVED_FOR_SIGNAL_PERSISTENCE_DEVELOPMENT",
            role="DEVELOPMENT",
        ),
        ContaminationStatus(
            interval="2018-2021",
            state="OBSERVED_FOR_SIGNAL_PERSISTENCE_VALIDATION",
            role="VALIDATION",
        ),
        ContaminationStatus(
            interval="2025",
            state=(
                f"{status_2025.data_state.value} / "
                f"{status_2025.observation_state.value}"
            ),
            role="HISTORICAL_MOTIVATION_ONLY",
        ),
        ContaminationStatus(
            interval="2026",
            state=(
                f"{status_2026.data_state.value} / "
                f"{status_2026.observation_state.value}"
            ),
            role="NOT_STRICT_HOLDOUT_ELIGIBLE",
        ),
        ContaminationStatus(
            interval="2027",
            state=(
                f"{status_2027.data_state.value} / "
                f"{status_2027.observation_state.value}"
            ),
            role="FUTURE_STRICT_HOLDOUT_CANDIDATE",
        ),
    )
    return finalize_synthesis(
        {
            "hypothesis_hash": HYPOTHESIS_HASH,
            "development_protocol_hash": DEVELOPMENT_PROTOCOL_HASH,
            "development_evaluation_hash": DEVELOPMENT_EVALUATION_HASH,
            "validation_protocol_hash": VALIDATION_PROTOCOL_HASH,
            "validation_seal_hash": VALIDATION_SEAL_HASH,
            "validation_evaluation_hash": VALIDATION_EVALUATION_HASH,
            "strategy_version_id": STRATEGY_VERSION_ID,
            "strategy_version_status": "TESTING",
            "selected_candidate": 2,
            "selected_parameter_hash": SELECTED_PARAMETER_HASH,
            "comparator_candidate": 1,
            "comparator_parameter_hash": COMPARATOR_PARAMETER_HASH,
            "candidate_3_parameter_hash": CANDIDATE_3_PARAMETER_HASH,
            "candidate_3_status": "NOT_AUTHORIZED",
            "development_observation_state": (
                "OBSERVED_FOR_SIGNAL_PERSISTENCE_DEVELOPMENT"
            ),
            "validation_observation_state": (
                "OBSERVED_FOR_SIGNAL_PERSISTENCE_VALIDATION"
            ),
            "mechanism_replication": replication,
            "economic_evidence": economic,
            "benchmark_context": "DESCRIPTIVE_ONLY",
            "transaction_cost_evidence": tuple(costs),
            "secondary_mechanism_evidence": tuple(secondary),
            "contamination_map": contamination,
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "readiness": readiness,
            "prohibited_next_actions": (
                "tune Candidate 2 on observed Development or Validation",
                "run Candidate 3 as rescue",
                "fetch, read, snapshot, or evaluate 2027",
                "approve or authorize PAPER/LIVE trading",
                "combine Development and Validation for post-hoc optimization",
            ),
            "allowed_next_action": (
                "END_HYPOTHESIS_1_OR_REVIEW_HYPOTHESIS_2_READINESS"
            ),
            "side_effects": SynthesisSideEffects(),
            "code_provenance": code_provenance,
        }
    )


def _load_authority() -> tuple[Any, Any, Any, Any, Any, Any]:
    ledger = ResearchHypothesisArtifactStore(M1_16_ROOT).load()
    development_protocol = HypothesisDevelopmentProtocolStore(M1_18_ROOT).load()
    development = SignalPersistenceDevelopmentEvaluationStore(M1_19_ROOT).load()
    validation_store = SignalPersistenceValidationProtocolStore(M1_20_ROOT)
    validation_protocol = validation_store.load_protocol()
    validation_seal = validation_store.load_seal()
    validation = SignalPersistenceValidationExecutionStore(
        M1_21_ROOT
    ).load_evaluation()
    if (
        development_protocol.protocol_hash != DEVELOPMENT_PROTOCOL_HASH
        or development.evaluation_hash != DEVELOPMENT_EVALUATION_HASH
        or validation_protocol.protocol_hash != VALIDATION_PROTOCOL_HASH
        or validation_seal.seal_hash != VALIDATION_SEAL_HASH
        or validation.evaluation_hash != VALIDATION_EVALUATION_HASH
        or development.hypothesis_hash != HYPOTHESIS_HASH
        or validation.hypothesis_hash != HYPOTHESIS_HASH
        or development.selected_candidate != 2
        or validation.selected_parameter_hash != SELECTED_PARAMETER_HASH
        or validation.candidate_3_formal_runs != 0
        or validation.candidate_3_replay_runs != 0
    ):
        raise RuntimeError("M1-22 frozen authority identity mismatch.")
    return (
        ledger,
        development_protocol,
        development,
        validation_protocol,
        validation_seal,
        validation,
    )


async def synthesize_offline() -> dict[str, object]:
    store = SignalPersistenceEvidenceSynthesisStore(M1_22_ROOT)
    if store.path.exists():
        raise RuntimeError("M1-22 synthesis already exists; replacement is prohibited.")
    count_2027_before = _year_2027_metadata_count()
    if count_2027_before != 0:
        raise RuntimeError("2027 local price metadata exists; fail closed.")
    historical_before = _historical_hashes()
    metadata_before = _data_metadata()
    snapshot_count_before = len(
        tuple((DATA_ROOT / "snapshots").glob("*/snapshot.json"))
    )
    ledger, _, development, _, _, validation = _load_authority()

    source_hashes = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (
            ROOT / "quantos/research/signal_persistence_evidence_synthesis_models.py",
            ROOT / "scripts/synthesize_signal_persistence_evidence.py",
        )
    }
    code_provenance = (
        f"base_git:{BASE_COMMIT};sources:"
        + json.dumps(source_hashes, sort_keys=True, separators=(",", ":"))
    )

    resources = create_database_resources(load_settings())
    try:
        production_before = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_before = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_before = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        version = await SQLAlchemyStrategyVersionRepository(
            resources.session_factory
        ).get_by_id(STRATEGY_VERSION_ID)
        if version is None or version.status is not StrategyStatus.TESTING:
            raise RuntimeError("Signal Persistence StrategyVersion is not TESTING.")

        synthesis = _build_synthesis(
            development, validation, ledger, code_provenance=code_provenance
        )
        store.write(synthesis)
        if store.load() != synthesis:
            raise RuntimeError("M1-22 synthesis disk reload differs.")

        production_after = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_after = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_after = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        if (
            production_after != production_before
            or research_after != research_before
            or governance_after != governance_before
        ):
            raise RuntimeError("M1-22 database side-effect gate failed.")
    finally:
        await resources.engine.dispose()

    if (
        _historical_hashes() != historical_before
        or _data_metadata() != metadata_before
        or len(tuple((DATA_ROOT / "snapshots").glob("*/snapshot.json")))
        != snapshot_count_before
        or _year_2027_metadata_count() != 0
    ):
        raise RuntimeError("M1-22 historical or data-integrity gate failed.")
    final = store.load()
    return {
        "status": "succeeded",
        "synthesis_hash": final.synthesis_hash,
        "mechanism_replication": final.mechanism_replication.state,
        "development_supported": (
            final.mechanism_replication.development_supported_count
        ),
        "validation_supported": final.mechanism_replication.validation_supported_count,
        "economic_evidence": final.economic_evidence.state,
        "candidate_return_better_count": (
            final.economic_evidence.candidate_return_better_count
        ),
        "benchmark_return_gap_count": (
            final.economic_evidence.benchmark_return_gap_count
        ),
        "readiness_decision": final.readiness.decision,
        "provider_calls": 0,
        "strategy_runs": 0,
        "benchmark_runs": 0,
        "backtest_delta": 0,
        "metrics_delta": 0,
        "snapshot_delta": 0,
        "governance_delta": 0,
        "production_delta": 0,
        "data_mutation": 0,
        "year_2027_metadata_count": 0,
    }


def main() -> int:
    try:
        result = asyncio.run(synthesize_offline())
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
