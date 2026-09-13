"""Freeze M1-23 from existing authority without executing market research."""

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
from quantos.research.holding_constraint_readiness_artifacts import (
    HypothesisClosureReadinessStore,
)
from quantos.research.holding_constraint_readiness_models import (
    CANDIDATE_DESIGN_CONSTRAINTS,
    DEVELOPMENT_SNAPSHOT_HASH,
    EXECUTION_COST_HASH,
    FIXED_DIMENSIONS,
    HYPOTHESIS_1_HASH,
    HYPOTHESIS_2_HASH,
    LEDGER_HASH,
    M1_22_SYNTHESIS_HASH,
    SELECTED_PARAMETER_HASH,
    VALIDATION_SNAPSHOT_HASH,
    CrossHypothesisContaminationStatus,
    CrossHypothesisDatasetStatus,
    HoldingConstraintSideEffects,
    HoldingCounterSemantics,
    HypothesisResearchReadinessCondition,
    ReadinessConditionName,
    finalize_closure,
    finalize_readiness,
)
from quantos.research.post_holdout_hypotheses_artifacts import (
    ResearchHypothesisArtifactStore,
)
from quantos.research.post_holdout_hypotheses_models import (
    HypothesisStatus,
    ResearchMechanism,
)
from quantos.research.signal_persistence_evidence_synthesis_artifacts import (
    SignalPersistenceEvidenceSynthesisStore,
)

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M1_16_ROOT = RESEARCH_ROOT / "m1-16"
M1_22_ROOT = RESEARCH_ROOT / "m1-22"
M1_23_ROOT = RESEARCH_ROOT / "m1-23"
BASE_COMMIT = "cec8a47e710ef3e2bf0442cdd52593b50c5f827b"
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


async def _approval_count(session_factory: Any, version_id: object) -> int:
    async with session_factory() as session:
        count = await session.scalar(
            select(func.count())
            .select_from(StrategyApprovalRecordORM)
            .where(StrategyApprovalRecordORM.strategy_version_id == version_id)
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
        if not path.is_relative_to(M1_23_ROOT)
        and not path.is_relative_to(RESEARCH_ROOT / "backtests")
    }


def _data_metadata() -> tuple[tuple[str, int, int], ...]:
    rows = []
    for path in DATA_ROOT.rglob("*"):
        if path.is_file() and not path.is_relative_to(M1_23_ROOT):
            stat = path.stat()
            rows.append(
                (path.relative_to(DATA_ROOT).as_posix(), stat.st_size, stat.st_mtime_ns)
            )
    return tuple(sorted(rows))


def _snapshot_count() -> int:
    return len(tuple((DATA_ROOT / "snapshots").glob("*/snapshot.json")))


def _load_authority() -> tuple[Any, Any]:
    synthesis = SignalPersistenceEvidenceSynthesisStore(M1_22_ROOT).load()
    if (
        synthesis.synthesis_hash != M1_22_SYNTHESIS_HASH
        or synthesis.readiness.decision
        != "DEFER_STRICT_HOLDOUT_PREREGISTRATION"
        or synthesis.mechanism_replication.state != "REPLICATED"
        or synthesis.economic_evidence.state != "ECONOMICALLY_MIXED"
        or synthesis.hypothesis_hash != HYPOTHESIS_1_HASH
        or synthesis.selected_candidate != 2
        or synthesis.selected_parameter_hash != SELECTED_PARAMETER_HASH
        or synthesis.candidate_3_status != "NOT_AUTHORIZED"
        or synthesis.strategy_version_status != "TESTING"
    ):
        raise RuntimeError("M1-22 authority gate failed.")
    ledger = ResearchHypothesisArtifactStore(M1_16_ROOT).load()
    matches = tuple(
        item
        for item in ledger.hypotheses
        if item.mechanism is ResearchMechanism.HOLDING_CONSTRAINT
    )
    if (
        ledger.ledger_hash != LEDGER_HASH
        or len(matches) != 1
        or matches[0].hypothesis_hash != HYPOTHESIS_2_HASH
        or matches[0].status is not HypothesisStatus.PROPOSED
    ):
        raise RuntimeError("Hypothesis 2 authority gate failed.")
    return synthesis, matches[0]


def _code_provenance() -> str:
    paths = (
        ROOT / "quantos/research/holding_constraint_readiness_models.py",
        ROOT / "quantos/research/holding_constraint_readiness_artifacts.py",
        ROOT / "scripts/freeze_hypothesis_closure_and_holding_readiness.py",
    )
    source_hashes = {
        path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in paths
    }
    return (
        f"base_git:{BASE_COMMIT};sources:"
        + json.dumps(source_hashes, sort_keys=True, separators=(",", ":"))
    )


def _closure(code_provenance: str) -> Any:
    return finalize_closure(
        {
            "hypothesis_hash": HYPOTHESIS_1_HASH,
            "synthesis_hash": M1_22_SYNTHESIS_HASH,
            "replication_state": "REPLICATED",
            "economic_state": "ECONOMICALLY_MIXED",
            "strict_holdout_readiness_decision": (
                "DEFER_STRICT_HOLDOUT_PREREGISTRATION"
            ),
            "closure_state": "MECHANISM_REPLICATED_STRICT_HOLDOUT_DEFERRED",
            "candidate_2_confirmation_bars": 2,
            "candidate_2_parameter_hash": SELECTED_PARAMETER_HASH,
            "candidate_2_freeze_state": (
                "FROZEN_AFTER_DEVELOPMENT_AND_VALIDATION"
            ),
            "candidate_3_status": "NOT_AUTHORIZED",
            "strategy_version_status": "TESTING",
            "approval_count": 0,
            "prohibited_future_actions": (
                "tune Candidate 2 under the same Signal Persistence hypothesis",
                "change Candidate 2 SMA, cost, target, entry, or exit semantics",
                "run Candidate 3 as a rescue",
                "combine Signal Persistence with another mechanism under Candidate 2",
                "fetch, read, snapshot, or evaluate 2027",
            ),
            "allowed_future_actions": (
                "archive the existing evidence without consuming 2027",
                "treat any future modification as a new hypothesis, new "
                "StrategyVersion, and new protocol with contamination disclosure",
            ),
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "code_provenance": code_provenance,
        }
    )


def _datasets() -> tuple[CrossHypothesisDatasetStatus, ...]:
    return (
        CrossHypothesisDatasetStatus(
            role="DEVELOPMENT",
            dataset_snapshot_hash=DEVELOPMENT_SNAPSHOT_HASH,
            evaluation_range="[2010-01-01, 2018-01-01)",
            state="REUSED_OBSERVED_RESEARCH_DATASET",
            globally_unseen=False,
            reuse_requires_prior_protocol_freeze=True,
        ),
        CrossHypothesisDatasetStatus(
            role="VALIDATION",
            dataset_snapshot_hash=VALIDATION_SNAPSHOT_HASH,
            evaluation_range="[2018-01-01, 2022-01-01)",
            state="CROSS_HYPOTHESIS_OBSERVED_VALIDATION_DATASET",
            globally_unseen=False,
            reuse_requires_prior_protocol_freeze=True,
        ),
    )


def _contamination() -> tuple[CrossHypothesisContaminationStatus, ...]:
    rows = (
        (
            "2010-2017",
            "OBSERVED_FOR_SIGNAL_PERSISTENCE_DEVELOPMENT",
            "Reusable only as disclosed Holding Constraint Development data.",
        ),
        (
            "2018-2021",
            "OBSERVED_FOR_SIGNAL_PERSISTENCE_VALIDATION",
            "Not globally unseen; future Validation needs a frozen protocol.",
        ),
        (
            "2025",
            "EVALUATED / STRICT_HOLDOUT_CONSUMED",
            "Historical motivation only; never an unseen holdout again.",
        ),
        (
            "2026",
            "CONTAMINATED / PARTIALLY_EVALUATED",
            "Not eligible as a full-year strict unseen holdout.",
        ),
        (
            "2027",
            "NOT_FETCHED / NOT_OBSERVED",
            "Protected globally untouched future candidate.",
        ),
    )
    return tuple(
        CrossHypothesisContaminationStatus(
            interval=interval, state=state, implication=implication
        )
        for interval, state, implication in rows
    )


def _conditions() -> tuple[HypothesisResearchReadinessCondition, ...]:
    rows: tuple[tuple[ReadinessConditionName, str], ...] = (
        ("HYPOTHESIS_IDENTITY_VALID", "Exact M1-16 ledger identity is loaded."),
        (
            "MECHANISM_INDEPENDENT_FROM_SIGNAL_PERSISTENCE",
            "The baseline has no confirmation and no persistence combination.",
        ),
        ("BASELINE_FIXED", "SMA5 TARGET_PERCENT baseline inputs remain fixed."),
        ("EXIT_ONLY_CONSTRAINT", "Only exit eligibility may change."),
        (
            "HOLDING_COUNTER_SEMANTICS_DEFINED",
            "Held formal evaluation bars begin after entry execution.",
        ),
        (
            "COST_EXECUTION_ACCOUNTING_UNCHANGED",
            "Execution, cost, sizing, and accounting identities remain fixed.",
        ),
        ("NO_REAL_DATA_EXECUTION", "M1-23 performs artifact synthesis only."),
        (
            "CONTAMINATION_MAP_EXPLICIT",
            "Development and Validation are cross-hypothesis observed.",
        ),
        ("NO_2027_ACCESS", "Local metadata count is zero; prices remain untouched."),
        (
            "NO_PERFORMANCE_BASED_CANDIDATE_SELECTION",
            "Only future mechanistic design constraints are recorded.",
        ),
    )
    return tuple(
        HypothesisResearchReadinessCondition(
            condition=name, satisfied=True, evidence=evidence
        )
        for name, evidence in rows
    )


def _readiness(code_provenance: str) -> Any:
    development, validation = _datasets()
    return finalize_readiness(
        {
            "hypothesis_hash": HYPOTHESIS_2_HASH,
            "ledger_hash": LEDGER_HASH,
            "ledger_status": "PROPOSED",
            "mechanism_name": "Holding Constraint",
            "mechanism_definition": (
                "WHILE_LONG_BLOCK_EXIT_UNTIL_MINIMUM_FORMAL_EVALUATION_BARS_HELD"
            ),
            "baseline_runtime": "simple_trend_filter_target_percent@1.0.0",
            "baseline_sma_period": 5,
            "baseline_target_percent": "1",
            "baseline_signal_persistence": False,
            "baseline_entry_confirmation": False,
            "entry_semantics": "UNCHANGED_BASELINE_SMA5_ENTRY",
            "exit_semantics": (
                "RAW_OFF_EXIT_IS_DELAYED_ONLY_WHILE_HELD_BARS_BELOW_MINIMUM"
            ),
            "no_forced_entry": True,
            "no_permanent_hold": True,
            "corporate_actions_continue": True,
            "allowed_changed_dimension": (
                "MINIMUM_HOLDING_BARS_EXIT_ELIGIBILITY_ONLY"
            ),
            "fixed_dimensions": FIXED_DIMENSIONS,
            "holding_counter": HoldingCounterSemantics(
                unit="FORMAL_EVALUATION_BARS_WHILE_POSITION_IS_HELD",
                starts_on=(
                    "FIRST_FORMAL_EVALUATION_BAR_AFTER_ENTRY_EXECUTION_COMPLETES"
                ),
                entry_execution_bar_counts=False,
                warmup_bars_count=False,
                calendar_days_count=False,
                execution_delay_adds_holding=False,
                increments_once_per_held_evaluation_bar=True,
            ),
            "whipsaw_definition": "CLOSED_CYCLE_EXIT_WITHIN_5_EVALUATION_BARS",
            "candidate_design_constraints": CANDIDATE_DESIGN_CONSTRAINTS,
            "candidate_set_frozen": False,
            "signal_persistence_combination": False,
            "development_dataset": development,
            "validation_dataset": validation,
            "contamination_map": _contamination(),
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "execution_mode": "NEXT_BAR_CLOSE",
            "position_sizing": "TARGET_PERCENT_V1",
            "execution_cost_hash": EXECUTION_COST_HASH,
            "long_only": True,
            "cash_only": True,
            "leverage_allowed": False,
            "short_allowed": False,
            "readiness_conditions": _conditions(),
            "side_effects": HoldingConstraintSideEffects(),
            "code_provenance": code_provenance,
        }
    )


async def freeze_offline() -> dict[str, object]:
    store = HypothesisClosureReadinessStore(M1_23_ROOT)
    if not store.is_empty():
        raise RuntimeError("M1-23 artifacts already exist; replacement is prohibited.")
    count_2027_before = _year_2027_metadata_count()
    if count_2027_before != 0:
        raise RuntimeError("2027 local price metadata exists; fail closed.")
    historical_before = _historical_hashes()
    metadata_before = _data_metadata()
    snapshots_before = _snapshot_count()
    synthesis, _ = _load_authority()
    provenance = _code_provenance()

    resources = create_database_resources(load_settings())
    try:
        production_before = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_before = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_before = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        approval_before = await _approval_count(
            resources.session_factory, synthesis.strategy_version_id
        )
        version = await SQLAlchemyStrategyVersionRepository(
            resources.session_factory
        ).get_by_id(synthesis.strategy_version_id)
        if version is None or version.status is not StrategyStatus.TESTING:
            raise RuntimeError("Signal Persistence StrategyVersion is not TESTING.")
        if approval_before != 0:
            raise RuntimeError("Signal Persistence approval count is not zero.")

        closure = _closure(provenance)
        store.write_closure(closure)
        if store.load_closure() != closure:
            raise RuntimeError("Hypothesis 1 closure disk reload differs.")
        readiness = _readiness(provenance)
        store.write_readiness(readiness)
        if store.load_readiness() != readiness:
            raise RuntimeError("Hypothesis 2 readiness disk reload differs.")

        production_after = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_after = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_after = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        approval_after = await _approval_count(
            resources.session_factory, synthesis.strategy_version_id
        )
        if (
            production_after != production_before
            or research_after != research_before
            or governance_after != governance_before
            or approval_after != approval_before
        ):
            raise RuntimeError("M1-23 database side-effect gate failed.")
    finally:
        await resources.engine.dispose()

    if (
        _historical_hashes() != historical_before
        or _data_metadata() != metadata_before
        or _snapshot_count() != snapshots_before
        or _year_2027_metadata_count() != count_2027_before
    ):
        raise RuntimeError("M1-23 historical or data-integrity gate failed.")
    final_closure = store.load_closure()
    final_readiness = store.load_readiness()
    return {
        "status": "succeeded",
        "closure_state": final_closure.closure_state,
        "closure_hash": final_closure.closure_hash,
        "readiness_state": final_readiness.readiness_state,
        "readiness_hash": final_readiness.readiness_hash,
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
