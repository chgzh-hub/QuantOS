"""Build M1-39 strictly from frozen Turnover Control evidence."""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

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
from quantos.research.post_holdout_hypotheses_artifacts import (
    ResearchHypothesisArtifactStore,
)
from quantos.research.post_holdout_hypotheses_models import ResearchMechanism
from quantos.research.turnover_control_development_artifacts import (
    TurnoverControlDevelopmentProtocolStore,
)
from quantos.research.turnover_control_development_evaluation_artifacts import (
    TurnoverControlDevelopmentEvaluationStore,
)
from quantos.research.turnover_control_evidence_synthesis_artifacts import (
    TurnoverControlEvidenceSynthesisStore,
)
from quantos.research.turnover_control_evidence_synthesis_models import (
    DEVELOPMENT_EVALUATION_HASH,
    DEVELOPMENT_PROTOCOL_HASH,
    HYPOTHESIS_HASH,
    LEDGER_HASH,
    SEMANTIC_SPECIFICATION_HASH,
    VALIDATION_EVALUATION_HASH,
    VALIDATION_PROTOCOL_HASH,
    VALIDATION_SEAL_HASH,
    CandidateGovernance,
    ContaminationStatus,
    EconomicEvidence,
    Instrument,
    MechanismEvidence,
    Period,
    SynthesisSideEffects,
    economic_delta,
    finalize_synthesis,
)
from quantos.research.turnover_control_semantic_artifacts import (
    TurnoverControlSemanticArtifactStore,
)
from quantos.research.turnover_control_validation_artifacts import (
    TurnoverControlValidationProtocolStore,
)
from quantos.research.turnover_control_validation_execution_artifacts import (
    TurnoverControlValidationExecutionStore,
)

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M1_16_ROOT = RESEARCH_ROOT / "m1-16"
M1_34_ROOT = RESEARCH_ROOT / "m1-34"
M1_35_ROOT = RESEARCH_ROOT / "m1-35"
M1_36_ROOT = RESEARCH_ROOT / "m1-36"
M1_37_ROOT = RESEARCH_ROOT / "m1-37"
M1_38_ROOT = RESEARCH_ROOT / "m1-38"
M1_39_ROOT = RESEARCH_ROOT / "m1-39"
BASE_COMMIT = "d379b7198a5dbe91e2b9b1575ab97c2f10371c6a"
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
        if not path.is_relative_to(M1_39_ROOT)
        and not path.is_relative_to(RESEARCH_ROOT / "backtests")
    }


def _data_metadata() -> tuple[tuple[str, int, int], ...]:
    rows = []
    for path in DATA_ROOT.rglob("*"):
        if path.is_file() and not path.is_relative_to(M1_39_ROOT):
            stat = path.stat()
            rows.append(
                (path.relative_to(DATA_ROOT).as_posix(), stat.st_size, stat.st_mtime_ns)
            )
    return tuple(sorted(rows))


def _mechanism_evidence(
    *, period: Period, instrument: Instrument, comparator: Any, candidate: Any
) -> MechanismEvidence:
    return MechanismEvidence(
        period=period,
        instrument=instrument,
        comparator=comparator.mechanism,
        candidate=candidate.mechanism,
        raw_transition_delta=(
            candidate.mechanism.raw_regime_transition_count
            - comparator.mechanism.raw_regime_transition_count
        ),
        turnover_delta=candidate.mechanism.turnover - comparator.mechanism.turnover,
        execution_cost_delta=(
            candidate.mechanism.execution_cost - comparator.mechanism.execution_cost
        ),
        transition_sanity=(
            candidate.mechanism.raw_regime_transition_count
            <= comparator.mechanism.raw_regime_transition_count
        ),
        direction_integrity=(
            comparator.mechanism.direction_integrity
            and candidate.mechanism.direction_integrity
        ),
        supported=(
            candidate.mechanism.raw_regime_transition_count
            <= comparator.mechanism.raw_regime_transition_count
            and comparator.mechanism.direction_integrity
            and candidate.mechanism.direction_integrity
            and candidate.mechanism.turnover < comparator.mechanism.turnover
            and candidate.mechanism.execution_cost < comparator.mechanism.execution_cost
        ),
    )


def _economic_evidence(
    *,
    period: Period,
    instrument: Instrument,
    comparator: Any,
    candidate: Any,
    benchmark: Any,
) -> EconomicEvidence:
    return EconomicEvidence(
        period=period,
        instrument=instrument,
        candidate=candidate.economic,
        comparator=comparator.economic,
        benchmark=benchmark.economic,
        candidate_minus_comparator=economic_delta(
            candidate.economic, comparator.economic
        ),
        candidate_return_above_comparator=(
            candidate.economic.total_return > comparator.economic.total_return
        ),
        benchmark_return_above_candidate=(
            benchmark.economic.total_return > candidate.economic.total_return
        ),
        role="DESCRIPTIVE_ECONOMIC_EVIDENCE",
    )


def _build_synthesis(
    development: Any,
    validation: Any,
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
    validation_comparators = {
        item.instrument: item
        for item in validation.formal_strategy_runs
        if item.turnover_hysteresis_band_bps == 0
    }
    validation_candidates = {
        item.instrument: item
        for item in validation.formal_strategy_runs
        if item.turnover_hysteresis_band_bps == 25
    }
    validation_benchmarks = {
        item.instrument: item for item in validation.formal_benchmark_runs
    }

    development_mechanism = tuple(
        _mechanism_evidence(
            period="DEVELOPMENT",
            instrument=instrument,
            comparator=development_runs[(instrument, 0)],
            candidate=development_runs[(instrument, 25)],
        )
        for instrument in INSTRUMENTS
    )
    validation_mechanism = tuple(
        _mechanism_evidence(
            period="VALIDATION",
            instrument=instrument,
            comparator=validation_comparators[instrument],
            candidate=validation_candidates[instrument],
        )
        for instrument in INSTRUMENTS
    )
    development_economic = tuple(
        _economic_evidence(
            period="DEVELOPMENT",
            instrument=instrument,
            comparator=development_runs[(instrument, 0)],
            candidate=development_runs[(instrument, 25)],
            benchmark=development_benchmarks[instrument],
        )
        for instrument in INSTRUMENTS
    )
    validation_economic = tuple(
        _economic_evidence(
            period="VALIDATION",
            instrument=instrument,
            comparator=validation_comparators[instrument],
            candidate=validation_candidates[instrument],
            benchmark=validation_benchmarks[instrument],
        )
        for instrument in INSTRUMENTS
    )
    return finalize_synthesis(
        {
            "hypothesis_name": "Turnover Control",
            "hypothesis_hash": HYPOTHESIS_HASH,
            "ledger_hash": LEDGER_HASH,
            "semantic_specification_hash": SEMANTIC_SPECIFICATION_HASH,
            "development_protocol_hash": DEVELOPMENT_PROTOCOL_HASH,
            "development_evaluation_hash": DEVELOPMENT_EVALUATION_HASH,
            "validation_protocol_hash": VALIDATION_PROTOCOL_HASH,
            "validation_seal_hash": VALIDATION_SEAL_HASH,
            "validation_evaluation_hash": VALIDATION_EVALUATION_HASH,
            "mechanism": "SYMMETRIC_SMA_HYSTERESIS_BAND",
            "selected_candidate_bps": 25,
            "candidate_governance": CandidateGovernance(
                candidate_25_bps="FROZEN_AFTER_DEVELOPMENT_AND_VALIDATION",
                candidate_50_bps=(
                    "DEVELOPMENT_SUPPORTED_NOT_SELECTED_VALIDATION_NOT_AUTHORIZED"
                ),
                candidate_50_development_supported=True,
                candidate_50_validation_strategy_runs=0,
                candidate_50_validation_performance_reads=0,
                candidate_50_validation_metrics=0,
                candidate_50_rescue_prohibited=True,
            ),
            "development_evidence": development_mechanism,
            "validation_evidence": validation_mechanism,
            "development_supported_count": 3,
            "validation_supported_count": 3,
            "development_mechanism_state": "SUPPORTED",
            "validation_outcome": "MECHANISM_CONFIRMED",
            "validation_classification": "HYPOTHESIS_SPECIFIC_VALIDATION",
            "mechanism_replication_state": "MECHANISM_REPLICATED",
            "development_economic_summary": development_economic,
            "validation_economic_summary": validation_economic,
            "benchmark_context": (
                "FULLY_INVESTED_BENCHMARK_RETURN_HIGHER_ON_ALL_SIX_COMPARISONS"
            ),
            "economic_evidence_state": (
                "ECONOMICALLY_POSITIVE_VS_BASELINE_BUT_BENCHMARK_LAGGING"
            ),
            "economic_metrics_affect_mechanism_decision": False,
            "contamination_classification": (
                ContaminationStatus(
                    year=2025,
                    state="EVALUATED / STRICT_HOLDOUT_CONSUMED",
                    role="HISTORICAL_EVIDENCE_ONLY",
                ),
                ContaminationStatus(
                    year=2026,
                    state="CONTAMINATED / PARTIALLY_EVALUATED",
                    role="NOT_STRICT_HOLDOUT_ELIGIBLE",
                ),
                ContaminationStatus(
                    year=2027,
                    state="NOT_FETCHED / NOT_OBSERVED",
                    role="FUTURE_STRICT_HOLDOUT_CANDIDATE",
                ),
            ),
            "future_strict_holdout_decision": (
                "DEFER_FUTURE_STRICT_HOLDOUT_PREREGISTRATION"
            ),
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "year_2027_protection": "PROTECTED_AND_DEFERRED",
            "overall_research_state": ("MECHANISM_REPLICATED_FUTURE_HOLDOUT_DEFERRED"),
            "side_effects": SynthesisSideEffects(),
            "code_provenance": code_provenance,
        }
    )


def _load_authority() -> tuple[Any, Any]:
    ledger = ResearchHypothesisArtifactStore(M1_16_ROOT).load()
    matching_hypotheses = tuple(
        item for item in ledger.hypotheses if item.hypothesis_hash == HYPOTHESIS_HASH
    )
    semantic_store = TurnoverControlSemanticArtifactStore(M1_34_ROOT)
    semantic = semantic_store.load_specification()
    development_protocol = TurnoverControlDevelopmentProtocolStore(M1_35_ROOT).load()
    development_store = TurnoverControlDevelopmentEvaluationStore(M1_36_ROOT)
    development = development_store.load_evaluation()
    development_store.load_replay(development)
    validation_store = TurnoverControlValidationProtocolStore(M1_37_ROOT)
    validation_protocol = validation_store.load_protocol()
    validation_seal = validation_store.load_seal(validation_protocol)
    execution_store = TurnoverControlValidationExecutionStore(M1_38_ROOT)
    authorization = execution_store.load_authorization()
    consumption = execution_store.load_consumption()
    validation = execution_store.load_evaluation()
    execution_store.load_observation()
    execution_store.load_replay()
    candidate_50 = next(
        item for item in development.candidate_claim_decisions if item.candidate == 50
    )
    if (
        ledger.ledger_hash != LEDGER_HASH
        or len(matching_hypotheses) != 1
        or matching_hypotheses[0].mechanism is not ResearchMechanism.TURNOVER_CONTROL
        or semantic.specification_hash != SEMANTIC_SPECIFICATION_HASH
        or development_protocol.protocol_hash != DEVELOPMENT_PROTOCOL_HASH
        or development.evaluation_hash != DEVELOPMENT_EVALUATION_HASH
        or validation_protocol.protocol_hash != VALIDATION_PROTOCOL_HASH
        or validation_seal.seal_hash != VALIDATION_SEAL_HASH
        or validation.evaluation_hash != VALIDATION_EVALUATION_HASH
        or authorization.protocol_hash != VALIDATION_PROTOCOL_HASH
        or consumption.protocol_hash != VALIDATION_PROTOCOL_HASH
        or development.selected_candidate != 25
        or development.anomaly_state != "NO_IMPLEMENTATION_ANOMALY"
        or candidate_50.supported_instrument_count != 3
        or validation.supported_instrument_count != 3
        or validation.validation_outcome != "MECHANISM_CONFIRMED"
        or validation.validation_classification != "HYPOTHESIS_SPECIFIC_VALIDATION"
        or validation.candidate_50_strategy_runs != 0
        or validation.candidate_50_performance_reads != 0
        or validation.candidate_50_metrics != 0
    ):
        raise RuntimeError("M1-39 frozen authority or evidence mismatch.")
    return development, validation


async def synthesize_offline() -> dict[str, object]:
    store = TurnoverControlEvidenceSynthesisStore(M1_39_ROOT)
    if store.path.exists():
        raise RuntimeError("M1-39 synthesis already exists; replacement is prohibited.")
    if _year_2027_metadata_count() != 0:
        raise RuntimeError("2027 local price metadata exists; fail closed.")
    historical_before = _historical_hashes()
    metadata_before = _data_metadata()
    snapshot_count_before = len(
        tuple((DATA_ROOT / "snapshots").glob("*/snapshot.json"))
    )
    development, validation = _load_authority()
    source_hashes = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (
            ROOT / "quantos/research/turnover_control_evidence_synthesis_models.py",
            ROOT / "scripts/synthesize_turnover_control_evidence.py",
        )
    }
    code_provenance = f"base_git:{BASE_COMMIT};sources:" + json.dumps(
        source_hashes, sort_keys=True, separators=(",", ":")
    )

    resources = create_database_resources(load_settings())
    try:
        production_before = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_before = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_before = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        version = await SQLAlchemyStrategyVersionRepository(
            resources.session_factory
        ).get_by_id(development.strategy_version_id)
        if version is None or version.status is not StrategyStatus.TESTING:
            raise RuntimeError("Turnover Control StrategyVersion is not TESTING.")

        synthesis = _build_synthesis(
            development, validation, code_provenance=code_provenance
        )
        store.write(synthesis)
        if store.load() != synthesis:
            raise RuntimeError("M1-39 synthesis disk reload differs.")

        production_after = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_after = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_after = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        if (
            production_after != production_before
            or research_after != research_before
            or governance_after != governance_before
        ):
            raise RuntimeError("M1-39 database side-effect gate failed.")
    finally:
        await resources.engine.dispose()

    if (
        _historical_hashes() != historical_before
        or _data_metadata() != metadata_before
        or len(tuple((DATA_ROOT / "snapshots").glob("*/snapshot.json")))
        != snapshot_count_before
        or _year_2027_metadata_count() != 0
    ):
        raise RuntimeError("M1-39 historical or data-integrity gate failed.")
    final = store.load()
    return {
        "status": "succeeded",
        "synthesis_hash": final.synthesis_hash,
        "mechanism_replication_state": final.mechanism_replication_state,
        "development_supported": final.development_supported_count,
        "validation_supported": final.validation_supported_count,
        "economic_evidence_state": final.economic_evidence_state,
        "future_holdout_decision": final.future_strict_holdout_decision,
        "overall_research_state": final.overall_research_state,
        "candidate_50_validation_access": 0,
        "provider_calls": 0,
        "strategy_runs": 0,
        "benchmark_runs": 0,
        "replay_runs": 0,
        "backtest_delta": 0,
        "metrics_delta": 0,
        "snapshot_delta": 0,
        "strategy_version_delta": 0,
        "approval_delta": 0,
        "production_side_effects": 0,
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
