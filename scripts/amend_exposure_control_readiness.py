"""Freeze M1-30 semantics and readiness amendment without research execution."""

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
from quantos.research.exposure_control_readiness_artifacts import (
    ExposureControlClosureReadinessStore,
)
from quantos.research.exposure_control_readiness_models import (
    DEVELOPMENT_SNAPSHOT_HASH,
    VALIDATION_SNAPSHOT_HASH,
    CrossHypothesisContaminationStatus,
    MultiHypothesisDatasetStatus,
    ReadinessSideEffects,
)
from quantos.research.exposure_control_semantic_artifacts import (
    ExposureControlSemanticArtifactStore,
)
from quantos.research.exposure_control_semantic_models import (
    CANDIDATE_DESIGN_CONSTRAINTS,
    EXECUTION_COST_HASH,
    FIXED_VARIABLES,
    HYPOTHESIS_3_HASH,
    LEDGER_HASH,
    M1_28_SYNTHESIS_HASH,
    M1_29_HOLDING_CLOSURE_HASH,
    M1_29_READINESS_HASH,
    ORIGINAL_FALSIFIABLE_PREDICTION,
    ORIGINAL_HYPOTHESIS_STATEMENT,
    RESOLVED_SEMANTIC_FIELDS,
    ExposureControlReadinessCondition,
    ResolvedSemanticField,
    finalize_amendment,
    finalize_specification,
)
from quantos.research.holding_constraint_evidence_synthesis_artifacts import (
    HoldingConstraintEvidenceSynthesisStore,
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
M1_28_ROOT = RESEARCH_ROOT / "m1-28"
M1_29_ROOT = RESEARCH_ROOT / "m1-29"
M1_30_ROOT = RESEARCH_ROOT / "m1-30"
BASE_COMMIT = "ecd40f468839e3fa47d8f3111ec56785edd6cb71"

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
        if not path.is_relative_to(M1_30_ROOT)
        and not path.is_relative_to(RESEARCH_ROOT / "backtests")
    }


def _data_metadata() -> tuple[tuple[str, int, int], ...]:
    rows = []
    for path in DATA_ROOT.rglob("*"):
        if path.is_file() and not path.is_relative_to(M1_30_ROOT):
            stat = path.stat()
            rows.append(
                (path.relative_to(DATA_ROOT).as_posix(), stat.st_size, stat.st_mtime_ns)
            )
    return tuple(sorted(rows))


def _snapshot_count() -> int:
    return len(tuple((DATA_ROOT / "snapshots").glob("*/snapshot.json")))


def _datasets() -> tuple[MultiHypothesisDatasetStatus, ...]:
    observed = cast(Any, ("HYPOTHESIS_1", "HYPOTHESIS_2"))
    return (
        MultiHypothesisDatasetStatus(
            role="DEVELOPMENT",
            dataset_snapshot_hash=DEVELOPMENT_SNAPSHOT_HASH,
            evaluation_range="[2010-01-01, 2018-01-01)",
            state="MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET",
            observed_by_hypotheses=observed,
            hypothesis_3_executed=False,
            globally_unseen=False,
            reuse_requires_prior_protocol_freeze=True,
        ),
        MultiHypothesisDatasetStatus(
            role="VALIDATION",
            dataset_snapshot_hash=VALIDATION_SNAPSHOT_HASH,
            evaluation_range="[2018-01-01, 2022-01-01)",
            state="MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET",
            observed_by_hypotheses=observed,
            hypothesis_3_executed=False,
            globally_unseen=False,
            reuse_requires_prior_protocol_freeze=True,
        ),
    )


def _contamination() -> tuple[CrossHypothesisContaminationStatus, ...]:
    rows = (
        (
            "2010-2017",
            "OBSERVED_BY_HYPOTHESIS_1_AND_HYPOTHESIS_2",
            ("Hypothesis 1", "Hypothesis 2"),
            "Hypothesis 3 has not executed; the range is not globally unseen.",
        ),
        (
            "2018-2021",
            "OBSERVED_BY_HYPOTHESIS_1_AND_HYPOTHESIS_2",
            ("Hypothesis 1", "Hypothesis 2"),
            "Hypothesis 3 has not executed; future use requires a prior protocol.",
        ),
        (
            "2025",
            "EVALUATED / STRICT_HOLDOUT_CONSUMED",
            ("M1-14", "M1-15"),
            "The consumed strict holdout can never be relabeled unseen.",
        ),
        (
            "2026",
            "CONTAMINATED / PARTIALLY_EVALUATED",
            ("M1-07",),
            "Alpha Vantage SPY/ARCX 2026-08 was previously observed.",
        ),
        (
            "2027",
            "NOT_FETCHED / NOT_OBSERVED",
            (),
            "Future data remains protected and was not requested.",
        ),
    )
    return tuple(
        CrossHypothesisContaminationStatus(
            interval=interval,
            state=state,
            observed_by=observed_by,
            hypothesis_3_executed=False,
            implication=implication,
        )
        for interval, state, observed_by, implication in rows
    )


def _conditions() -> tuple[ExposureControlReadinessCondition, ...]:
    rows = (
        (
            "AUTHORITY_HASHES_VERIFIED",
            "M1-29 readiness/closure, M1-28 synthesis, and M1-16 Ledger match.",
        ),
        (
            "SIX_SEMANTIC_FIELDS_RESOLVED",
            "The architecture-approved supplement resolves all six M1-29 fields.",
        ),
        (
            "MECHANISM_INDEPENDENT",
            "Signal Persistence, Holding Constraint, and combinations are disabled.",
        ),
        (
            "DATASET_CONTAMINATION_EXPLICIT",
            "Development and Validation remain labeled multi-hypothesis observed.",
        ),
        (
            "CANDIDATES_NOT_SELECTED",
            "M1-30 freezes bounds and design constraints but no nonzero values.",
        ),
        (
            "NO_REAL_RESEARCH_EXECUTION",
            "No Strategy, Benchmark, Backtest, Replay, Metrics, or Provider ran.",
        ),
        (
            "FUTURE_2027_UNTOUCHED",
            "2027 metadata and Provider calls remain zero.",
        ),
    )
    return tuple(
        ExposureControlReadinessCondition(
            condition=cast(Any, name), satisfied=True, evidence=evidence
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
            "original_priority": 3,
            "original_ledger_statement": hypothesis.statement,
            "original_falsifiable_prediction": hypothesis.falsifiable_prediction,
            "semantic_supplement_provenance": (
                "M1-30_ARCHITECTURE_APPROVED_SEMANTIC_SUPPLEMENT"
            ),
            "previous_readiness_hash": M1_29_READINESS_HASH,
            "holding_constraint_closure_hash": M1_29_HOLDING_CLOSURE_HASH,
            "holding_constraint_synthesis_hash": M1_28_SYNTHESIS_HASH,
            "changed_dimension": "off_state_target_percent",
            "variable_type": "DECIMAL_BOUNDED_RATIO_0_INCLUSIVE_1_EXCLUSIVE",
            "baseline_value": Decimal("0"),
            "control_type": "FIXED_TWO_STATE_EXPOSURE_MAPPING",
            "on_state_target": Decimal("1"),
            "off_state_target": "off_state_target_percent",
            "initial_off_behavior": ("TARGET_PERCENT_EQUALS_OFF_STATE_TARGET_PERCENT"),
            "raw_sma5_regime_rule": (
                "CLOSE_GREATER_THAN_VISIBLE_SMA5_IS_ON_OTHERWISE_OFF"
            ),
            "signal_semantics": "RAW_SMA5_REGIME_UNCHANGED",
            "entry_exit_interpretation": (
                "REGIME_TO_TARGET_MAPPING_NOT_BINARY_ENTRY_EXIT"
            ),
            "on_to_off_behavior": (
                "TARGET_PERCENT_EQUALS_OFF_STATE_TARGET_PERCENT_"
                "PARTIAL_REDUCTION_IF_NONZERO"
            ),
            "off_to_on_behavior": "TARGET_PERCENT_1",
            "path_dependence": "NONE",
            "volatility_dependency": "NONE",
            "dynamic_control_prohibited": True,
            "signal_persistence": "DISABLED",
            "holding_constraint": "DISABLED",
            "combination_authorized": False,
            "position_sizing": "TARGET_PERCENT_V1",
            "execution_mode": "NEXT_BAR_CLOSE",
            "execution_cost_hash": EXECUTION_COST_HASH,
            "adjustment": "NONE",
            "corporate_action_accounting": "V1",
            "long_only": True,
            "cash_only": True,
            "leverage_allowed": False,
            "short_allowed": False,
            "fixed_variables": FIXED_VARIABLES,
            "candidate_design_constraints": CANDIDATE_DESIGN_CONSTRAINTS,
            "candidate_values_frozen": False,
            "candidate_values": (),
            "primary_mechanism_metrics": (
                "average_capital_deployed",
                "average_target_exposure",
            ),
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
        ResolvedSemanticField(field_name=cast(Any, name), resolved_value=value)
        for name, value in RESOLVED_SEMANTIC_FIELDS
    )
    return finalize_amendment(
        {
            "hypothesis_hash": HYPOTHESIS_3_HASH,
            "ledger_hash": LEDGER_HASH,
            "previous_readiness_hash": M1_29_READINESS_HASH,
            "previous_readiness_state": "NOT_READY",
            "historical_readiness_preserved": True,
            "semantic_specification_hash": specification.specification_hash,
            "resolved_semantic_fields": resolved,
            "unresolved_semantic_fields": (),
            "independent_from_signal_persistence": True,
            "independent_from_holding_constraint": True,
            "combination_authorized": False,
            "candidate_values_selected": False,
            "candidate_values": (),
            "dataset_contamination_explicit": True,
            "real_research_executed": False,
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "readiness_conditions": _conditions(),
            "side_effects": ReadinessSideEffects(),
            "readiness_rationale": (
                "M1-29 NOT_READY remains immutable historical evidence.",
                "The architecture-approved specification resolves exactly the six "
                "previously ambiguous fields without selecting candidates.",
                "Exposure Control remains independent and no market research ran.",
                "Observed-dataset labels and future-2027 protections are explicit.",
            ),
            "code_provenance": code_provenance,
        }
    )


def _load_authority() -> tuple[Any, Any]:
    m1_29 = ExposureControlClosureReadinessStore(M1_29_ROOT)
    historical_readiness = m1_29.load_readiness()
    holding_closure = m1_29.load_closure()
    synthesis = HoldingConstraintEvidenceSynthesisStore(M1_28_ROOT).load()
    ledger = ResearchHypothesisArtifactStore(M1_16_ROOT).load()
    if (
        historical_readiness.readiness_hash != M1_29_READINESS_HASH
        or historical_readiness.readiness_state != "NOT_READY"
        or holding_closure.closure_hash != M1_29_HOLDING_CLOSURE_HASH
        or synthesis.synthesis_hash != M1_28_SYNTHESIS_HASH
        or ledger.ledger_hash != LEDGER_HASH
    ):
        raise RuntimeError("M1-30 authority identity mismatch.")
    if len(ledger.hypotheses) < 3 or len(ledger.experiments) < 3:
        raise RuntimeError("M1-16 Ledger does not contain Hypothesis 3.")
    hypothesis = ledger.hypotheses[2]
    experiment = ledger.experiments[2]
    if (
        hypothesis.mechanism is not ResearchMechanism.EXPOSURE_CONTROL
        or hypothesis.hypothesis_hash != HYPOTHESIS_3_HASH
        or hypothesis.status is not HypothesisStatus.PROPOSED
        or hypothesis.statement != ORIGINAL_HYPOTHESIS_STATEMENT
        or hypothesis.falsifiable_prediction != ORIGINAL_FALSIFIABLE_PREDICTION
        or ledger.future_sequence[2] is not ResearchMechanism.EXPOSURE_CONTROL
        or experiment.hypothesis_hash != HYPOTHESIS_3_HASH
        or experiment.independent_variable is not ResearchMechanism.EXPOSURE_CONTROL
    ):
        raise RuntimeError("Ledger Hypothesis 3 identity differs.")
    return historical_readiness, hypothesis


async def freeze_offline() -> dict[str, object]:
    for credential in (
        "QUANTOS_TIINGO_API_TOKEN",
        "QUANTOS_ALPHA_VANTAGE_API_KEY",
    ):
        os.environ.pop(credential, None)
    store = ExposureControlSemanticArtifactStore(M1_30_ROOT)
    if not store.is_empty():
        raise RuntimeError("M1-30 artifacts already exist; replacement is prohibited.")
    if _year_2027_metadata_count() != 0:
        raise RuntimeError("2027 local price metadata exists; fail closed.")
    historical_before = _historical_hashes()
    metadata_before = _data_metadata()
    snapshots_before = _snapshot_count()
    _, hypothesis = _load_authority()
    source_hashes = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (
            ROOT / "quantos/research/exposure_control_semantic_models.py",
            ROOT / "scripts/amend_exposure_control_readiness.py",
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
            raise RuntimeError("M1-30 specification disk reload differs.")
        amendment = _amendment(specification, code_provenance)
        store.write_amendment(amendment)
        if store.load_amendment() != amendment:
            raise RuntimeError("M1-30 amendment disk reload differs.")

        production_after = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_after = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_after = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        if (
            production_after != production_before
            or research_after != research_before
            or governance_after != governance_before
        ):
            raise RuntimeError("M1-30 database side-effect gate failed.")
    finally:
        await resources.engine.dispose()

    if (
        _historical_hashes() != historical_before
        or _data_metadata() != metadata_before
        or _snapshot_count() != snapshots_before
        or _year_2027_metadata_count() != 0
    ):
        raise RuntimeError("M1-30 historical or data-integrity gate failed.")
    specification = store.load_specification()
    amendment = store.load_amendment()
    return {
        "status": "succeeded",
        "previous_readiness_hash": M1_29_READINESS_HASH,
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
