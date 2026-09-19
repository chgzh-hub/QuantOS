"""Build M1-28 strictly from frozen Holding Constraint evidence."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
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
from quantos.research.holding_constraint_development_artifacts import (
    HoldingConstraintDevelopmentProtocolStore,
)
from quantos.research.holding_constraint_development_evaluation_artifacts import (
    HoldingConstraintDevelopmentEvaluationStore,
)
from quantos.research.holding_constraint_evidence_synthesis_artifacts import (
    HoldingConstraintEvidenceSynthesisStore,
)
from quantos.research.holding_constraint_evidence_synthesis_models import (
    DEVELOPMENT_EVALUATION_HASH,
    DEVELOPMENT_PROTOCOL_HASH,
    HYPOTHESIS_HASH,
    READINESS_HASH,
    VALIDATION_EVALUATION_HASH,
    VALIDATION_PROTOCOL_HASH,
    VALIDATION_SEAL_HASH,
    ContaminationStatus,
    ExposureEvidence,
    FutureStrictHoldoutReadinessAssessment,
    HoldingConstraintMechanismDirectionEvidence,
    HoldingConstraintMechanismReplicationAssessment,
    HoldingConstraintMechanismReplicationRow,
    Instrument,
    Period,
    PeriodInstrumentEvidence,
    ReadinessDimension,
    SynthesisSideEffects,
    TransactionCostBurden,
    finalize_synthesis,
)
from quantos.research.holding_constraint_readiness_artifacts import (
    HypothesisClosureReadinessStore,
)
from quantos.research.holding_constraint_validation_artifacts import (
    HoldingConstraintValidationProtocolStore,
)
from quantos.research.holding_constraint_validation_execution_artifacts import (
    HoldingConstraintValidationExecutionStore,
)
from quantos.research.holding_constraint_validation_models import (
    CANDIDATE_3_PARAMETER_HASH,
    COMPARATOR_PARAMETER_HASH,
    SELECTED_PARAMETER_HASH,
    STRATEGY_VERSION_ID,
)
from quantos.research.post_holdout_hypotheses_artifacts import (
    ResearchHypothesisArtifactStore,
)

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M1_16_ROOT = RESEARCH_ROOT / "m1-16"
M1_23_ROOT = RESEARCH_ROOT / "m1-23"
M1_24_ROOT = RESEARCH_ROOT / "m1-24"
M1_25_ROOT = RESEARCH_ROOT / "m1-25"
M1_26_ROOT = RESEARCH_ROOT / "m1-26"
M1_27_ROOT = RESEARCH_ROOT / "m1-27"
M1_28_ROOT = RESEARCH_ROOT / "m1-28"
BASE_COMMIT = "2415413d3fdeab245d8a854832f62e6323fed65c"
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
        if not path.is_relative_to(M1_28_ROOT)
        and not path.is_relative_to(RESEARCH_ROOT / "backtests")
    }


def _data_metadata() -> tuple[tuple[str, int, int], ...]:
    rows = []
    for path in DATA_ROOT.rglob("*"):
        if path.is_file() and not path.is_relative_to(M1_28_ROOT):
            stat = path.stat()
            rows.append(
                (path.relative_to(DATA_ROOT).as_posix(), stat.st_size, stat.st_mtime_ns)
            )
    return tuple(sorted(rows))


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
            evidence="SPY, QQQ, and IWM independently repeat the mechanism directions.",
        ),
        ReadinessDimension(
            dimension="DEVELOPMENT_VALIDATION_INDEPENDENCE",
            state="SATISFIED",
            evidence=(
                "Separate frozen 2010-2017 and 2018-2021 artifacts are synthesized."
            ),
        ),
        ReadinessDimension(
            dimension="CANDIDATE_FREEZE_INTEGRITY",
            state="SATISFIED",
            evidence="Candidate 2 and Comparator 0 identities remain exact.",
        ),
        ReadinessDimension(
            dimension="ECONOMIC_EVIDENCE_CONSISTENCY",
            state="CONCERN",
            evidence="Economic directions vary by period, instrument, and metric.",
        ),
        ReadinessDimension(
            dimension="TRANSACTION_COST_BURDEN",
            state="CONCERN",
            evidence="Absolute modeled cost remains material versus 10000 USD capital.",
        ),
        ReadinessDimension(
            dimension="BENCHMARK_GAP",
            state="CONCERN",
            evidence="All six fully invested Benchmarks have higher total return.",
        ),
        ReadinessDimension(
            dimension="MODEL_SIMPLICITY",
            state="SUPPORTIVE",
            evidence="One frozen two-bar exit-eligibility constraint modifies SMA5.",
        ),
        ReadinessDimension(
            dimension="IMPLEMENTATION_INTEGRITY",
            state="SATISFIED",
            evidence=(
                "Raw transitions are invariant and no holding-duration anomaly exists."
            ),
        ),
        ReadinessDimension(
            dimension="DATA_ACCOUNTING_INTEGRITY",
            state="SATISFIED",
            evidence=(
                "Only validated immutable artifacts are loaded; prices are not read."
            ),
        ),
        ReadinessDimension(
            dimension="REMAINING_DEGREES_OF_FREEDOM",
            state="PROTECTED",
            evidence="Candidate 2 is frozen after both periods were observed.",
        ),
        ReadinessDimension(
            dimension="CROSS_HYPOTHESIS_CONTAMINATION",
            state="SATISFIED",
            evidence="2010-2021 is explicitly marked observed by both hypotheses.",
        ),
        ReadinessDimension(
            dimension="FUTURE_HOLDOUT_AVAILABILITY",
            state="PROTECTED",
            evidence="2027 metadata is absent and no Provider access is permitted.",
        ),
        ReadinessDimension(
            dimension="GOVERNANCE_READINESS",
            state="SATISFIED",
            evidence=(
                "Strategy remains TESTING with no approval or PAPER/LIVE authority."
            ),
        ),
    )


def _direction(
    *,
    period: Period,
    instrument: Instrument,
    candidate: Any,
    comparator: Any,
) -> HoldingConstraintMechanismDirectionEvidence:
    candidate_m = candidate.mechanism
    comparator_m = comparator.mechanism
    values = {
        "period": period,
        "instrument": instrument,
        "raw_transition_candidate": candidate_m.raw_regime_transition_count,
        "raw_transition_comparator": comparator_m.raw_regime_transition_count,
        "raw_transition_equal": (
            candidate_m.raw_regime_transition_count
            == comparator_m.raw_regime_transition_count
        ),
        "short_cycle_count_delta": (
            candidate_m.short_cycle_count - comparator_m.short_cycle_count
        ),
        "short_cycle_ratio_delta": (
            candidate_m.short_cycle_ratio - comparator_m.short_cycle_ratio
        ),
        "turnover_delta": candidate_m.turnover - comparator_m.turnover,
        "execution_cost_delta": (
            candidate_m.execution_cost - comparator_m.execution_cost
        ),
        "average_holding_duration_delta": (
            candidate_m.average_holding_duration
            - comparator_m.average_holding_duration
        ),
        "eligible_position_transition_delta": (
            candidate_m.eligible_position_transition_count
            - comparator_m.eligible_position_transition_count
        ),
        "suppressed_exit_count": candidate_m.suppressed_exit_count,
    }
    values["supported"] = all(
        (
            values["raw_transition_equal"],
            values["short_cycle_count_delta"] <= 0,
            values["short_cycle_ratio_delta"] <= 0,
            values["turnover_delta"] <= 0,
            values["execution_cost_delta"] <= 0,
            values["average_holding_duration_delta"] >= 0,
        )
    )
    return HoldingConstraintMechanismDirectionEvidence.model_validate(values)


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
    validation_selected = {
        item.instrument: item for item in validation.formal_selected_runs
    }
    validation_comparators = {
        item.instrument: item for item in validation.formal_comparator_runs
    }
    validation_benchmarks = {
        item.instrument: item for item in validation.formal_benchmark_runs
    }

    replication_rows = []
    layers = []
    costs = []
    exposures = []
    for period in ("DEVELOPMENT", "VALIDATION"):
        for instrument in INSTRUMENTS:
            if period == "DEVELOPMENT":
                candidate = development_runs[(instrument, 2)]
                comparator = development_runs[(instrument, 0)]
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
                TransactionCostBurden(
                    period=period,
                    instrument=instrument,
                    turnover=candidate.mechanism.turnover,
                    execution_cost=candidate.mechanism.execution_cost,
                    cost_to_initial_capital=(
                        candidate.mechanism.execution_cost / Decimal("10000")
                    ),
                )
            )
            exposures.append(
                ExposureEvidence(
                    period=period,
                    instrument=instrument,
                    candidate_time_invested=candidate.mechanism.time_invested,
                    comparator_time_invested=comparator.mechanism.time_invested,
                    time_invested_delta=(
                        candidate.mechanism.time_invested
                        - comparator.mechanism.time_invested
                    ),
                    candidate_average_capital_deployed=(
                        candidate.mechanism.average_capital_deployed
                    ),
                    comparator_average_capital_deployed=(
                        comparator.mechanism.average_capital_deployed
                    ),
                    average_capital_deployed_delta=(
                        candidate.mechanism.average_capital_deployed
                        - comparator.mechanism.average_capital_deployed
                    ),
                )
            )

    for instrument in INSTRUMENTS:
        development_direction = _direction(
            period="DEVELOPMENT",
            instrument=instrument,
            candidate=development_runs[(instrument, 2)],
            comparator=development_runs[(instrument, 0)],
        )
        validation_direction = _direction(
            period="VALIDATION",
            instrument=instrument,
            candidate=validation_selected[instrument],
            comparator=validation_comparators[instrument],
        )
        replication_rows.append(
            HoldingConstraintMechanismReplicationRow(
                instrument=instrument,
                development=development_direction,
                validation=validation_direction,
                replicated=(
                    development_direction.supported
                    and validation_direction.supported
                ),
            )
        )

    replication = HoldingConstraintMechanismReplicationAssessment.create(
        cast(Any, tuple(replication_rows))
    )
    from quantos.research.holding_constraint_evidence_synthesis_models import (
        HoldingConstraintEconomicEvidenceAssessment,
    )

    economic = HoldingConstraintEconomicEvidenceAssessment.create(
        cast(Any, tuple(layers))
    )
    readiness = FutureStrictHoldoutReadinessAssessment.create(
        dimensions=_readiness_dimensions(),
        mechanism_state=replication.state,
        economic_state=economic.state,
        implementation_integrity_verified=True,
        candidate_freeze_integrity_verified=True,
        future_holdout_state="NOT_FETCHED / NOT_OBSERVED",
        future_holdout_metadata_count=0,
    )
    status_2025 = ledger.contamination_map.status_for(2025)
    status_2026 = ledger.contamination_map.status_for(2026)
    status_2027 = ledger.contamination_map.status_for(2027)
    contamination = (
        ContaminationStatus(
            interval="2010-2017",
            state="OBSERVED_BY_HYPOTHESIS_1_AND_HYPOTHESIS_2",
            role="DEVELOPMENT_OBSERVED",
        ),
        ContaminationStatus(
            interval="2018-2021",
            state="OBSERVED_BY_HYPOTHESIS_1_AND_HYPOTHESIS_2",
            role="VALIDATION_OBSERVED",
        ),
        ContaminationStatus(
            interval="2025",
            state=(
                f"{status_2025.data_state.value} / "
                f"{status_2025.observation_state.value}"
            ),
            role="STRICT_HOLDOUT_CONSUMED",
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
            role="FUTURE_GLOBALLY_UNTOUCHED_CANDIDATE",
        ),
    )
    return finalize_synthesis(
        {
            "hypothesis_hash": HYPOTHESIS_HASH,
            "readiness_hash": READINESS_HASH,
            "development_protocol_hash": DEVELOPMENT_PROTOCOL_HASH,
            "development_evaluation_hash": DEVELOPMENT_EVALUATION_HASH,
            "validation_protocol_hash": VALIDATION_PROTOCOL_HASH,
            "validation_seal_hash": VALIDATION_SEAL_HASH,
            "validation_evaluation_hash": VALIDATION_EVALUATION_HASH,
            "strategy_version_id": STRATEGY_VERSION_ID,
            "strategy_version_status": "TESTING",
            "selected_candidate": 2,
            "selected_minimum_holding_bars": 2,
            "selected_parameter_hash": SELECTED_PARAMETER_HASH,
            "comparator_candidate": 0,
            "comparator_minimum_holding_bars": 0,
            "comparator_parameter_hash": COMPARATOR_PARAMETER_HASH,
            "candidate_3_parameter_hash": CANDIDATE_3_PARAMETER_HASH,
            "candidate_3_status": "NOT_AUTHORIZED",
            "candidate_3_runs": 0,
            "development_observation_state": (
                "OBSERVED_FOR_HOLDING_CONSTRAINT_DEVELOPMENT"
            ),
            "validation_observation_state": (
                "OBSERVED_FOR_HOLDING_CONSTRAINT_VALIDATION"
            ),
            "mechanism_replication": replication,
            "economic_evidence": economic,
            "benchmark_context": "DESCRIPTIVE_ONLY",
            "transaction_cost_burden": tuple(costs),
            "exposure_evidence": tuple(exposures),
            "contamination_map": contamination,
            "future_holdout_state": "NOT_FETCHED / NOT_OBSERVED",
            "future_holdout_metadata_count": 0,
            "readiness": readiness,
            "candidate_future_tuning_status": (
                "FROZEN_AFTER_DEVELOPMENT_AND_VALIDATION"
            ),
            "prohibited_next_actions": (
                "tune Candidate 2 after Development and Validation",
                "run Candidate 3 as a rescue candidate",
                "combine Holding Constraint with Signal Persistence post hoc",
                "optimize across 2010-2021 observed data",
                "fetch, read, snapshot, or evaluate 2027",
                "approve or authorize PAPER/LIVE trading",
            ),
            "allowed_next_action": (
                "ARCHIVE_CANDIDATE_2_AND_EVALUATE_HYPOTHESIS_3_READINESS"
            ),
            "side_effects": SynthesisSideEffects(),
            "code_provenance": code_provenance,
        }
    )


def _load_authority() -> tuple[Any, Any, Any]:
    ledger = ResearchHypothesisArtifactStore(M1_16_ROOT).load()
    readiness = HypothesisClosureReadinessStore(M1_23_ROOT).load_readiness()
    development_protocol = HoldingConstraintDevelopmentProtocolStore(
        M1_24_ROOT
    ).load()
    development = HoldingConstraintDevelopmentEvaluationStore(M1_25_ROOT).load()
    validation_store = HoldingConstraintValidationProtocolStore(M1_26_ROOT)
    validation_protocol = validation_store.load_protocol()
    validation_seal = validation_store.load_seal()
    validation = HoldingConstraintValidationExecutionStore(
        M1_27_ROOT
    ).load_evaluation()
    development_candidate_2 = next(
        item for item in development.candidate_decisions if item.candidate == 2
    )
    expected_suppressed = {
        "SPY": (125, 51),
        "QQQ": (111, 52),
        "IWM": (122, 65),
    }
    development_runs = {
        (item.instrument, item.candidate): item
        for item in development.formal_strategy_runs
    }
    validation_runs = {
        item.instrument: item for item in validation.formal_selected_runs
    }
    if (
        readiness.readiness_hash != READINESS_HASH
        or readiness.hypothesis_hash != HYPOTHESIS_HASH
        or development_protocol.protocol_hash != DEVELOPMENT_PROTOCOL_HASH
        or development.evaluation_hash != DEVELOPMENT_EVALUATION_HASH
        or validation_protocol.protocol_hash != VALIDATION_PROTOCOL_HASH
        or validation_seal.seal_hash != VALIDATION_SEAL_HASH
        or validation.evaluation_hash != VALIDATION_EVALUATION_HASH
        or development.hypothesis_hash != HYPOTHESIS_HASH
        or validation.hypothesis_hash != HYPOTHESIS_HASH
        or development.selected_candidate != 2
        or development_candidate_2.supported_count != 3
        or validation.supported_count != 3
        or validation.final_validation_decision != "MECHANISM_CONFIRMED"
        or development.anomaly_state != "NO_IMPLEMENTATION_ANOMALY"
        or validation.implementation_anomaly_state != "NO_IMPLEMENTATION_ANOMALY"
        or development.development_state
        != "OBSERVED_FOR_HOLDING_CONSTRAINT_DEVELOPMENT"
        or validation.validation_observation_state
        != "OBSERVED_FOR_HOLDING_CONSTRAINT_VALIDATION"
        or not all(item.invariant for item in development.raw_transition_identity)
        or not all(item.raw_transition_equal for item in validation.instrument_support)
        or any(
            (
                development_runs[(instrument, 2)].mechanism.suppressed_exit_count,
                validation_runs[instrument].mechanism.suppressed_exit_count,
            )
            != expected_suppressed[instrument]
            for instrument in INSTRUMENTS
        )
    ):
        raise RuntimeError("M1-28 frozen authority or evidence mismatch.")
    return ledger, development, validation


async def synthesize_offline() -> dict[str, object]:
    for credential in (
        "QUANTOS_TIINGO_API_TOKEN",
        "QUANTOS_ALPHA_VANTAGE_API_KEY",
    ):
        os.environ.pop(credential, None)
    store = HoldingConstraintEvidenceSynthesisStore(M1_28_ROOT)
    if store.path.exists():
        raise RuntimeError("M1-28 synthesis already exists; replacement is prohibited.")
    if _year_2027_metadata_count() != 0:
        raise RuntimeError("2027 local price metadata exists; fail closed.")
    historical_before = _historical_hashes()
    metadata_before = _data_metadata()
    snapshot_count_before = len(
        tuple((DATA_ROOT / "snapshots").glob("*/snapshot.json"))
    )
    ledger, development, validation = _load_authority()
    source_hashes = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (
            ROOT / "quantos/research/holding_constraint_evidence_synthesis_models.py",
            ROOT / "scripts/synthesize_holding_constraint_evidence.py",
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
            raise RuntimeError("Holding Constraint StrategyVersion is not TESTING.")

        synthesis = _build_synthesis(
            development, validation, ledger, code_provenance=code_provenance
        )
        store.write(synthesis)
        if store.load() != synthesis:
            raise RuntimeError("M1-28 synthesis disk reload differs.")

        production_after = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_after = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_after = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        if (
            production_after != production_before
            or research_after != research_before
            or governance_after != governance_before
        ):
            raise RuntimeError("M1-28 database side-effect gate failed.")
    finally:
        await resources.engine.dispose()

    if (
        _historical_hashes() != historical_before
        or _data_metadata() != metadata_before
        or len(tuple((DATA_ROOT / "snapshots").glob("*/snapshot.json")))
        != snapshot_count_before
        or _year_2027_metadata_count() != 0
    ):
        raise RuntimeError("M1-28 historical or data-integrity gate failed.")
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
        "benchmark_higher_return_count": (
            final.economic_evidence.benchmark_higher_return_count
        ),
        "readiness_decision": final.readiness.decision,
        "provider_calls": 0,
        "strategy_runs": 0,
        "benchmark_runs": 0,
        "replay_runs": 0,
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
