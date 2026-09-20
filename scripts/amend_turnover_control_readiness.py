"""Freeze M1-34 semantics and readiness amendment without research execution."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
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
from quantos.research.exposure_control_development_evaluation_artifacts import (
    ExposureControlDevelopmentEvaluationStore,
)
from quantos.research.exposure_control_development_provenance_artifacts import (
    ExposureControlDevelopmentProvenanceStore,
)
from quantos.research.hypothesis3_closure_hypothesis4_readiness_artifacts import (
    Hypothesis3ClosureHypothesis4ReadinessStore,
)
from quantos.research.hypothesis3_closure_hypothesis4_readiness_models import (
    DEVELOPMENT_SNAPSHOT_HASH,
    VALIDATION_SNAPSHOT_HASH,
    Hypothesis4ContaminationStatus,
    Hypothesis4DatasetStatus,
)
from quantos.research.post_holdout_hypotheses_artifacts import (
    ResearchHypothesisArtifactStore,
)
from quantos.research.post_holdout_hypotheses_models import (
    HypothesisStatus,
    ResearchMechanism,
)
from quantos.research.turnover_control_semantic_artifacts import (
    TurnoverControlSemanticArtifactStore,
)
from quantos.research.turnover_control_semantic_models import (
    ANTI_COMBINATION_RULES,
    BASELINE_EQUIVALENCE,
    CANDIDATE_DESIGN_CONSTRAINTS,
    CHANGED_DIMENSION,
    CONTROLLED_OBJECT,
    DEADBAND_SEMANTICS,
    ECONOMIC_METRICS,
    EQUALITY_SEMANTICS,
    HYPOTHESIS_4_HASH,
    LAYER_BOUNDARY,
    LEDGER_HASH,
    LOWER_THRESHOLD_FORMULA,
    M1_32_EVALUATION_HASH,
    M1_32_PROVENANCE_AMENDMENT_HASH,
    M1_33_EXPOSURE_CLOSURE_HASH,
    M1_33_READINESS_HASH,
    MECHANISM_TYPE,
    OFF_STATE_RULE,
    ON_STATE_RULE,
    ORIGINAL_FALSIFIABLE_PREDICTION,
    ORIGINAL_HYPOTHESIS_STATEMENT,
    PRIMARY_MECHANISM_METRICS,
    RESOLVED_SEMANTIC_FIELDS,
    SEMANTIC_SUPPLEMENT_PROVENANCE,
    UPPER_THRESHOLD_FORMULA,
    WARMUP_SEMANTICS,
    M134SideEffects,
    ResolvedTurnoverSemanticField,
    TurnoverControlReadinessCondition,
    finalize_amendment,
    finalize_specification,
)

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M1_16_ROOT = RESEARCH_ROOT / "m1-16"
M1_32_ROOT = RESEARCH_ROOT / "m1-32"
M1_33_ROOT = RESEARCH_ROOT / "m1-33"
M1_34_ROOT = RESEARCH_ROOT / "m1-34"
BASE_COMMIT = "6ed945cdfe7c139e478baeb3fce148fd88aac241"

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
        values = []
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
        if not path.is_relative_to(M1_34_ROOT)
        and not path.is_relative_to(RESEARCH_ROOT / "backtests")
    }


def _data_metadata() -> tuple[tuple[str, int, int], ...]:
    rows = []
    for path in DATA_ROOT.rglob("*"):
        if path.is_file() and not path.is_relative_to(M1_34_ROOT):
            stat = path.stat()
            rows.append(
                (path.relative_to(DATA_ROOT).as_posix(), stat.st_size, stat.st_mtime_ns)
            )
    return tuple(sorted(rows))


def _snapshot_count() -> int:
    return len(tuple((DATA_ROOT / "snapshots").glob("*/snapshot.json")))


def _datasets() -> tuple[Hypothesis4DatasetStatus, Hypothesis4DatasetStatus]:
    return (
        Hypothesis4DatasetStatus(
            role="DEVELOPMENT",
            dataset_snapshot_hash=DEVELOPMENT_SNAPSHOT_HASH,
            evaluation_range="[2010-01-01, 2018-01-01)",
            state="MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET",
            observed_by_hypotheses=(
                "HYPOTHESIS_1",
                "HYPOTHESIS_2",
                "HYPOTHESIS_3",
            ),
            hypothesis_4_executed=False,
            globally_unseen=False,
            reuse_requires_prior_protocol_freeze=True,
        ),
        Hypothesis4DatasetStatus(
            role="VALIDATION",
            dataset_snapshot_hash=VALIDATION_SNAPSHOT_HASH,
            evaluation_range="[2018-01-01, 2022-01-01)",
            state="MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET",
            observed_by_hypotheses=("HYPOTHESIS_1", "HYPOTHESIS_2"),
            hypothesis_4_executed=False,
            globally_unseen=False,
            reuse_requires_prior_protocol_freeze=True,
        ),
    )


def _contamination() -> tuple[Hypothesis4ContaminationStatus, ...]:
    rows = (
        (
            "2010-2017",
            "OBSERVED_BY_HYPOTHESES_1_2_3",
            ("Hypothesis 1", "Hypothesis 2", "Hypothesis 3"),
            "Hypothesis 4 has not executed; this is not globally unseen.",
        ),
        (
            "2018-2021",
            "OBSERVED_BY_HYPOTHESES_1_2",
            ("Hypothesis 1", "Hypothesis 2"),
            "Hypotheses 3 and 4 have not executed Validation.",
        ),
        (
            "2025",
            "EVALUATED / STRICT_HOLDOUT_CONSUMED",
            ("M1-14", "M1-15"),
            "Never reusable as unseen evidence.",
        ),
        (
            "2026",
            "CONTAMINATED / PARTIALLY_EVALUATED",
            ("M1-07",),
            "Not a complete strict unseen year.",
        ),
        (
            "2027",
            "NOT_FETCHED / NOT_OBSERVED",
            (),
            "Protected future data; no request, read, Snapshot, or evaluation.",
        ),
    )
    return tuple(
        Hypothesis4ContaminationStatus(
            interval=interval,
            state=state,
            observed_by=observed_by,
            hypothesis_4_executed=False,
            implication=implication,
        )
        for interval, state, observed_by, implication in rows
    )


def _conditions() -> tuple[TurnoverControlReadinessCondition, ...]:
    rows = (
        (
            "EXACT_H4_IDENTITY_VERIFIED",
            "The fourth M1-16 Ledger identity and every authority hash match.",
        ),
        (
            "ORIGINAL_LEDGER_TEXT_PRESERVED",
            "The original statement and falsifiable prediction are unchanged.",
        ),
        (
            "HYSTERESIS_MECHANISM_EXPLICIT",
            "The supplement defines a symmetric SMA5 hysteresis band.",
        ),
        (
            "SINGLE_VARIABLE_EXPLICIT",
            "turnover_hysteresis_band_bps is the only changed dimension.",
        ),
        (
            "BASELINE_ZERO_EXPLICIT",
            "The baseline band is exactly zero integer basis points.",
        ),
        (
            "BASELINE_EQUIVALENCE_EXPLICIT",
            "Zero band reproduces the complete original raw regime sequence.",
        ),
        (
            "ENTRY_THRESHOLD_EXPLICIT",
            "OFF enters ON only strictly above the upper threshold.",
        ),
        (
            "EXIT_THRESHOLD_EXPLICIT",
            "ON exits at or below the lower threshold.",
        ),
        (
            "EQUALITY_BOUNDARY_EXPLICIT",
            "Upper equality stays OFF and lower equality transitions OFF.",
        ),
        (
            "TARGET_MAPPING_UNCHANGED",
            "ON maps to one and OFF maps to zero.",
        ),
        (
            "INITIAL_STATE_EXPLICIT",
            "Formal evaluation begins OFF after warmup.",
        ),
        (
            "LAYER_BOUNDARY_EXPLICIT",
            "Stateful signal regime is controlled; execution is unchanged.",
        ),
        (
            "TIME_DEPENDENCE_EXPLICIT",
            "No counter, timer, holding age, schedule, or cooldown is used.",
        ),
        (
            "COST_DEPENDENCE_EXPLICIT",
            "Runtime cost dependency is NONE.",
        ),
        (
            "PORTFOLIO_DEPENDENCE_EXPLICIT",
            "Runtime portfolio-state dependency is NONE.",
        ),
        (
            "INDEPENDENT_FROM_PRIOR_HYPOTHESES",
            "Signal Persistence, Holding Constraint, and Exposure Control are off.",
        ),
        (
            "CANDIDATE_VALUES_NOT_SELECTED",
            "M1-34 freezes baseline zero and design constraints only.",
        ),
        (
            "CONTAMINATION_EXPLICIT",
            "Both datasets retain their multi-hypothesis observed labels.",
        ),
        (
            "NO_REAL_RESEARCH_EXECUTION",
            "No Strategy, Benchmark, Backtest, Metrics, or Provider ran.",
        ),
        (
            "FUTURE_2027_UNTOUCHED",
            "2027 remains not fetched and not observed with zero metadata.",
        ),
    )
    return tuple(
        TurnoverControlReadinessCondition(
            condition=cast(Any, name),
            satisfied=True,
            evidence=evidence,
        )
        for name, evidence in rows
    )


def _specification(hypothesis: Any, code_provenance: str) -> Any:
    development, validation = _datasets()
    return finalize_specification(
        {
            "hypothesis_name": hypothesis.mechanism.value,
            "hypothesis_hash": hypothesis.hypothesis_hash,
            "ledger_hash": LEDGER_HASH,
            "ledger_status": hypothesis.status.value,
            "original_priority": 4,
            "original_ledger_statement": hypothesis.statement,
            "original_falsifiable_prediction": hypothesis.falsifiable_prediction,
            "semantic_supplement_provenance": SEMANTIC_SUPPLEMENT_PROVENANCE,
            "previous_readiness_hash": M1_33_READINESS_HASH,
            "exposure_control_closure_hash": M1_33_EXPOSURE_CLOSURE_HASH,
            "exposure_control_evaluation_hash": M1_32_EVALUATION_HASH,
            "exposure_control_provenance_hash": M1_32_PROVENANCE_AMENDMENT_HASH,
            "mechanism_type": MECHANISM_TYPE,
            "changed_dimension": CHANGED_DIMENSION,
            "variable_type": "NON_NEGATIVE_INTEGER_BASIS_POINTS",
            "baseline_value_bps": 0,
            "baseline_identity": "simple_trend_filter_target_percent@1.0.0",
            "controlled_object": CONTROLLED_OBJECT,
            "layer_boundary": LAYER_BOUNDARY,
            "band_ratio_formula": "turnover_hysteresis_band_bps / 10000",
            "upper_threshold_formula": UPPER_THRESHOLD_FORMULA,
            "lower_threshold_formula": LOWER_THRESHOLD_FORMULA,
            "off_state_rule": OFF_STATE_RULE,
            "on_state_rule": ON_STATE_RULE,
            "equality_semantics": EQUALITY_SEMANTICS,
            "deadband_semantics": DEADBAND_SEMANTICS,
            "baseline_equivalence": BASELINE_EQUIVALENCE,
            "initial_regime_state": "OFF",
            "first_evaluation_bar_rule": "APPLY_OFF_STATE_RULE",
            "warmup_semantics": WARMUP_SEMANTICS,
            "on_target_percent": 1,
            "off_target_percent": 0,
            "entry_semantics": ("OFF_TO_ON_ONLY_ABOVE_UPPER_SMA_HYSTERESIS_THRESHOLD"),
            "exit_semantics": ("ON_TO_OFF_AT_OR_BELOW_LOWER_SMA_HYSTERESIS_THRESHOLD"),
            "previous_regime_state_dependence": "PREVIOUS_REGIME_STATE_DEPENDENCE",
            "allowed_regime_states": ("ON", "OFF"),
            "explicit_time_dependence": "NONE",
            "cost_dependence": "NONE",
            "portfolio_state_dependence": "NONE",
            "signal_persistence": "DISABLED",
            "holding_constraint": "DISABLED",
            "exposure_control": "DISABLED",
            "cooldown": "DISABLED",
            "rebalance_frequency_control": "DISABLED",
            "order_size_threshold": "DISABLED",
            "cost_aware_execution_gate": "DISABLED",
            "execution_engine_unchanged": True,
            "anti_combination_rules": ANTI_COMBINATION_RULES,
            "candidate_design_constraints": CANDIDATE_DESIGN_CONSTRAINTS,
            "candidate_values_frozen": False,
            "candidate_values": (),
            "primary_mechanism_metrics": PRIMARY_MECHANISM_METRICS,
            "economic_metrics": ECONOMIC_METRICS,
            "performance_thresholds_created": False,
            "development_dataset": development,
            "validation_dataset": validation,
            "contamination_map": _contamination(),
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "provider_calls": 0,
            "code_provenance": code_provenance,
        }
    )


def _amendment(specification: Any, code_provenance: str) -> Any:
    resolved = tuple(
        ResolvedTurnoverSemanticField(
            field_name=cast(Any, name),
            resolved_value=value,
        )
        for name, value in RESOLVED_SEMANTIC_FIELDS
    )
    return finalize_amendment(
        {
            "hypothesis_hash": HYPOTHESIS_4_HASH,
            "ledger_hash": LEDGER_HASH,
            "previous_readiness_hash": M1_33_READINESS_HASH,
            "previous_readiness_state": "NOT_READY",
            "historical_readiness_preserved": True,
            "semantic_specification_hash": specification.specification_hash,
            "resolved_semantic_fields": resolved,
            "unresolved_semantic_fields": (),
            "independent_from_signal_persistence": True,
            "independent_from_holding_constraint": True,
            "independent_from_exposure_control": True,
            "combination_authorized": False,
            "candidate_values_selected": False,
            "candidate_values_frozen": False,
            "candidate_values": (),
            "dataset_contamination_explicit": True,
            "real_research_executed": False,
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "readiness_conditions": _conditions(),
            "side_effects": M134SideEffects(),
            "readiness_rationale": (
                "M1-33 NOT_READY remains immutable historical evidence.",
                "The architecture-approved supplement resolves all nine fields.",
                "The zero-width band preserves the complete baseline regime sequence.",
                "No candidate value was selected and no real research was executed.",
                "Dataset contamination and future-2027 protection remain explicit.",
            ),
            "code_provenance": code_provenance,
        }
    )


def _load_authority() -> Any:
    m1_33 = Hypothesis3ClosureHypothesis4ReadinessStore(M1_33_ROOT)
    historical_readiness = m1_33.load_readiness()
    exposure_closure = m1_33.load_closure()
    evaluation = ExposureControlDevelopmentEvaluationStore(M1_32_ROOT).load()
    provenance = ExposureControlDevelopmentProvenanceStore(M1_32_ROOT).load(evaluation)
    ledger = ResearchHypothesisArtifactStore(M1_16_ROOT).load()
    if (
        historical_readiness.readiness_hash != M1_33_READINESS_HASH
        or historical_readiness.readiness_state != "NOT_READY"
        or exposure_closure.closure_hash != M1_33_EXPOSURE_CLOSURE_HASH
        or evaluation.evaluation_hash != M1_32_EVALUATION_HASH
        or provenance.amendment_hash != M1_32_PROVENANCE_AMENDMENT_HASH
        or ledger.ledger_hash != LEDGER_HASH
    ):
        raise RuntimeError("M1-34 authority identity mismatch.")
    if len(ledger.hypotheses) < 4 or len(ledger.experiments) < 4:
        raise RuntimeError("M1-16 Ledger does not contain Hypothesis 4.")
    hypothesis = ledger.hypotheses[3]
    experiment = ledger.experiments[3]
    if (
        hypothesis.mechanism is not ResearchMechanism.TURNOVER_CONTROL
        or hypothesis.hypothesis_hash != HYPOTHESIS_4_HASH
        or hypothesis.status is not HypothesisStatus.PROPOSED
        or hypothesis.statement != ORIGINAL_HYPOTHESIS_STATEMENT
        or hypothesis.falsifiable_prediction != ORIGINAL_FALSIFIABLE_PREDICTION
        or ledger.future_sequence[3] is not ResearchMechanism.TURNOVER_CONTROL
        or experiment.hypothesis_hash != HYPOTHESIS_4_HASH
        or experiment.independent_variable is not ResearchMechanism.TURNOVER_CONTROL
    ):
        raise RuntimeError("Ledger Hypothesis 4 identity differs.")
    return hypothesis


async def freeze_offline() -> dict[str, object]:
    for credential in (
        "QUANTOS_TIINGO_API_TOKEN",
        "QUANTOS_ALPHA_VANTAGE_API_KEY",
    ):
        os.environ.pop(credential, None)
    store = TurnoverControlSemanticArtifactStore(M1_34_ROOT)
    if not store.is_empty():
        raise RuntimeError("M1-34 artifacts already exist; replacement is prohibited.")
    if _year_2027_metadata_count() != 0:
        raise RuntimeError("2027 local price metadata exists; fail closed.")
    historical_before = _historical_hashes()
    metadata_before = _data_metadata()
    snapshots_before = _snapshot_count()
    hypothesis = _load_authority()
    source_hashes = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (
            ROOT / "quantos/research/turnover_control_semantic_models.py",
            ROOT / "quantos/research/turnover_control_semantic_artifacts.py",
            ROOT / "scripts/amend_turnover_control_readiness.py",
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

        specification = _specification(hypothesis, code_provenance)
        store.write_specification(specification)
        if store.load_specification() != specification:
            raise RuntimeError("M1-34 specification disk reload differs.")
        amendment = _amendment(specification, code_provenance)
        store.write_amendment(amendment)
        if store.load_amendment() != amendment:
            raise RuntimeError("M1-34 amendment disk reload differs.")

        production_after = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_after = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_after = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        if (
            production_after != production_before
            or research_after != research_before
            or governance_after != governance_before
        ):
            raise RuntimeError("M1-34 database side-effect gate failed.")
    finally:
        await resources.engine.dispose()

    if (
        _historical_hashes() != historical_before
        or _data_metadata() != metadata_before
        or _snapshot_count() != snapshots_before
        or _year_2027_metadata_count() != 0
    ):
        raise RuntimeError("M1-34 historical or data-integrity gate failed.")
    specification = store.load_specification()
    amendment = store.load_amendment()
    return {
        "status": "succeeded",
        "previous_readiness_hash": M1_33_READINESS_HASH,
        "previous_readiness_state": "NOT_READY",
        "specification_hash": specification.specification_hash,
        "amendment_hash": amendment.amendment_hash,
        "new_readiness_state": amendment.new_readiness_state,
        "resolved_semantic_fields": len(amendment.resolved_semantic_fields),
        "candidate_values_selected": False,
        "provider_calls": 0,
        "strategy_runs": 0,
        "benchmark_runs": 0,
        "backtest_delta": 0,
        "metrics_delta": 0,
        "snapshot_delta": 0,
        "strategy_version_delta": 0,
        "approval_delta": 0,
        "production_delta": 0,
        "year_2027_metadata_count": 0,
    }


def main() -> int:
    try:
        result = asyncio.run(freeze_offline())
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
