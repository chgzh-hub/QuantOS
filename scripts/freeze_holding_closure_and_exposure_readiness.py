"""Freeze M1-29 from authoritative artifacts without executing research."""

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
from quantos.research.exposure_control_readiness_artifacts import (
    ExposureControlClosureReadinessStore,
)
from quantos.research.exposure_control_readiness_models import (
    CANDIDATE_2_PARAMETER_HASH,
    CANDIDATE_DESIGN_CONSTRAINTS,
    DEVELOPMENT_SNAPSHOT_HASH,
    HOLDING_STRATEGY_VERSION_ID,
    HYPOTHESIS_2_HASH,
    HYPOTHESIS_3_HASH,
    LEDGER_HASH,
    M1_28_SYNTHESIS_HASH,
    ORIGINAL_FALSIFIABLE_PREDICTION,
    ORIGINAL_HYPOTHESIS_STATEMENT,
    ORIGINAL_MECHANISM_DESCRIPTION,
    UNRESOLVED_FIELDS,
    VALIDATION_SNAPSHOT_HASH,
    CrossHypothesisContaminationStatus,
    ExposureControlReadinessCondition,
    MultiHypothesisDatasetStatus,
    ReadinessSideEffects,
    finalize_closure,
    finalize_readiness,
)
from quantos.research.holding_constraint_development_evaluation_artifacts import (
    HoldingConstraintDevelopmentEvaluationStore,
)
from quantos.research.holding_constraint_evidence_synthesis_artifacts import (
    HoldingConstraintEvidenceSynthesisStore,
)
from quantos.research.holding_constraint_validation_execution_artifacts import (
    HoldingConstraintValidationExecutionStore,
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
M1_25_ROOT = RESEARCH_ROOT / "m1-25"
M1_27_ROOT = RESEARCH_ROOT / "m1-27"
M1_28_ROOT = RESEARCH_ROOT / "m1-28"
M1_29_ROOT = RESEARCH_ROOT / "m1-29"
BASE_COMMIT = "fba40e006908442b9d27b66201068a5ef4c1d9cb"
M1_25_EVALUATION_HASH = (
    "c5723fe9dd70671e4e2fd05978054c38ef36755cc811fe5ce096d17117593bd0"
)
M1_27_EVALUATION_HASH = (
    "0677b74a5599d7b6644c9907eea7f9687cb177a58b6b0a471733ff64510ebe48"
)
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
        values = []
        for model in models:
            count = await session.scalar(select(func.count()).select_from(model))
            values.append(int(count or 0))
        return tuple(values)


async def _approval_count(session_factory: Any) -> int:
    async with session_factory() as session:
        count = await session.scalar(
            select(func.count())
            .select_from(StrategyApprovalRecordORM)
            .where(
                StrategyApprovalRecordORM.strategy_version_id
                == HOLDING_STRATEGY_VERSION_ID
            )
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
        if not path.is_relative_to(M1_29_ROOT)
        and not path.is_relative_to(RESEARCH_ROOT / "backtests")
    }


def _data_metadata() -> tuple[tuple[str, int, int], ...]:
    rows = []
    for path in DATA_ROOT.rglob("*"):
        if path.is_file() and not path.is_relative_to(M1_29_ROOT):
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
            "Hypothesis 3 has not executed; never call this globally unseen.",
        ),
        (
            "2018-2021",
            "OBSERVED_BY_HYPOTHESIS_1_AND_HYPOTHESIS_2",
            ("Hypothesis 1", "Hypothesis 2"),
            "Hypothesis 3 has not executed; future use requires prior protocol.",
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
            "Not a full-year strict unseen holdout.",
        ),
        (
            "2027",
            "NOT_FETCHED / NOT_OBSERVED",
            (),
            "Protected future data, not presently obtainable evidence.",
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
            "HYPOTHESIS_3_IDENTITY_VERIFIED",
            True,
            "Third Ledger hypothesis is Exposure Control with an exact hash.",
        ),
        (
            "ORIGINAL_LEDGER_STATUS_VALID",
            True,
            "Authoritative Ledger status is PROPOSED.",
        ),
        (
            "INDEPENDENT_FROM_HYPOTHESES_1_AND_2",
            True,
            "Ledger experiment varies Exposure Control only from the raw baseline.",
        ),
        (
            "BASELINE_IDENTITY_EXPLICIT",
            True,
            "Ledger fixes original SimpleTrendFilterTargetPercent SMA5 target=1.",
        ),
        (
            "ONLY_CHANGED_DIMENSION_EXPLICIT",
            False,
            "Ledger says one exposure-control rule but does not name its variable.",
        ),
        (
            "ENTRY_SEMANTICS_RESOLVABLE",
            False,
            "Ledger does not say whether entry timing or eligibility changes.",
        ),
        (
            "EXIT_SEMANTICS_RESOLVABLE",
            False,
            "Ledger does not say whether exit timing or eligibility changes.",
        ),
        (
            "EXPOSURE_SEMANTICS_RESOLVABLE",
            False,
            "Ledger does not define fixed/dynamic or ON/OFF target behavior.",
        ),
        (
            "NO_PERFORMANCE_SELECTED_CANDIDATES",
            True,
            "No Exposure Control candidate values are selected in M1-29.",
        ),
        (
            "DATASET_CONTAMINATION_EXPLICIT",
            True,
            "Both historical ranges are labeled multi-hypothesis observed.",
        ),
        (
            "NO_REAL_MARKET_EXECUTION",
            True,
            "M1-29 performs closure/readiness artifact synthesis only.",
        ),
        (
            "FUTURE_2027_UNTOUCHED",
            True,
            "2027 metadata, Provider, price, and Snapshot access remain zero.",
        ),
    )
    return tuple(
        ExposureControlReadinessCondition(
            condition=cast(Any, name), satisfied=satisfied, evidence=evidence
        )
        for name, satisfied, evidence in rows
    )


def _closure(code_provenance: str) -> Any:
    return finalize_closure(
        {
            "hypothesis_hash": HYPOTHESIS_2_HASH,
            "m1_28_synthesis_hash": M1_28_SYNTHESIS_HASH,
            "development_supported_count": 3,
            "validation_supported_count": 3,
            "replication_state": "REPLICATED",
            "economic_state": "ECONOMICALLY_MIXED",
            "benchmark_higher_return_count": 6,
            "transaction_cost_burden": "MATERIAL",
            "future_holdout_readiness_decision": (
                "DEFER_FUTURE_STRICT_HOLDOUT_PREREGISTRATION"
            ),
            "closure_state": (
                "MECHANISM_REPLICATED_FUTURE_HOLDOUT_DEFERRED"
            ),
            "candidate_2_minimum_holding_bars": 2,
            "candidate_2_parameter_hash": CANDIDATE_2_PARAMETER_HASH,
            "candidate_2_freeze_state": (
                "FROZEN_AFTER_DEVELOPMENT_AND_VALIDATION"
            ),
            "candidate_3_status": "NOT_AUTHORIZED",
            "strategy_version_id": HOLDING_STRATEGY_VERSION_ID,
            "strategy_version_status": "TESTING",
            "approval_count": 0,
            "prohibited_future_actions": (
                "tune Candidate 2 under the same Holding Constraint hypothesis",
                "run Candidate 3 as a rescue",
                "change SMA, target, exit, cost, execution, or candidate set",
                "combine Holding Constraint with Signal Persistence or "
                "Exposure Control",
                "fetch, read, snapshot, or evaluate 2027",
            ),
            "allowed_future_actions": (
                "archive Hypothesis 2 without consuming 2027",
                "evaluate Hypothesis 3 readiness from the authoritative Ledger",
                "treat any Holding modification as a new hypothesis, new "
                "StrategyVersion, and new preregistration",
            ),
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "code_provenance": code_provenance,
        }
    )


def _readiness(hypothesis: Any, code_provenance: str) -> Any:
    development, validation = _datasets()
    return finalize_readiness(
        {
            "hypothesis_hash": hypothesis.hypothesis_hash,
            "ledger_hash": LEDGER_HASH,
            "ledger_status": hypothesis.status.value,
            "exact_name": hypothesis.mechanism.value,
            "original_intended_order": 3,
            "original_hypothesis_statement": hypothesis.statement,
            "original_mechanism_description": hypothesis.mechanism.value,
            "original_falsifiable_prediction": hypothesis.falsifiable_prediction,
            "independent_from_signal_persistence": True,
            "independent_from_holding_constraint": True,
            "combination_authorized": False,
            "baseline_identity": "simple_trend_filter_target_percent@1.0.0",
            "baseline_sma_period": 5,
            "baseline_target_percent": "1",
            "baseline_signal_persistence": False,
            "baseline_holding_constraint": False,
            "allowed_changed_dimension": (
                "UNRESOLVED_EXPOSURE_CONTROL_DIMENSION"
            ),
            "entry_semantics": "UNRESOLVED_ENTRY_SEMANTICS",
            "exit_semantics": "UNRESOLVED_EXIT_SEMANTICS",
            "exposure_semantics": "UNRESOLVED_EXPOSURE_SEMANTICS",
            "unresolved_semantic_fields": UNRESOLVED_FIELDS,
            "candidate_design_constraints": CANDIDATE_DESIGN_CONSTRAINTS,
            "candidate_values_selected": False,
            "candidate_values": (),
            "development_dataset": development,
            "validation_dataset": validation,
            "contamination_map": _contamination(),
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "readiness_conditions": _conditions(),
            "readiness_rationale": (
                "Ledger identity, baseline, independence, contamination, and "
                "future-data protections are explicit.",
                "The controlling exposure variable and fixed-versus-dynamic "
                "behavior are not defined.",
                "ON/OFF targets and entry, exit, and signal effects are unresolved.",
                "M1-29 must return NOT_READY instead of inventing semantics.",
            ),
            "side_effects": ReadinessSideEffects(),
            "code_provenance": code_provenance,
        }
    )


def _load_authority() -> tuple[Any, Any]:
    synthesis = HoldingConstraintEvidenceSynthesisStore(M1_28_ROOT).load()
    ledger = ResearchHypothesisArtifactStore(M1_16_ROOT).load()
    development = HoldingConstraintDevelopmentEvaluationStore(M1_25_ROOT).load()
    validation = HoldingConstraintValidationExecutionStore(
        M1_27_ROOT
    ).load_evaluation()
    if (
        synthesis.synthesis_hash != M1_28_SYNTHESIS_HASH
        or synthesis.mechanism_replication.state != "REPLICATED"
        or synthesis.economic_evidence.state != "ECONOMICALLY_MIXED"
        or synthesis.readiness.decision
        != "DEFER_FUTURE_STRICT_HOLDOUT_PREREGISTRATION"
        or synthesis.candidate_future_tuning_status
        != "FROZEN_AFTER_DEVELOPMENT_AND_VALIDATION"
        or synthesis.hypothesis_hash != HYPOTHESIS_2_HASH
        or ledger.ledger_hash != LEDGER_HASH
        or development.evaluation_hash != M1_25_EVALUATION_HASH
        or validation.evaluation_hash != M1_27_EVALUATION_HASH
    ):
        raise RuntimeError("M1-29 authority identity mismatch.")
    if len(ledger.hypotheses) < 3 or len(ledger.experiments) < 3:
        raise RuntimeError("M1-16 Ledger does not contain Hypothesis 3.")
    hypothesis = ledger.hypotheses[2]
    experiment = ledger.experiments[2]
    if (
        hypothesis.mechanism is not ResearchMechanism.EXPOSURE_CONTROL
        or hypothesis.hypothesis_hash != HYPOTHESIS_3_HASH
        or hypothesis.status is not HypothesisStatus.PROPOSED
        or ledger.future_sequence[2] is not ResearchMechanism.EXPOSURE_CONTROL
        or experiment.hypothesis_hash != hypothesis.hypothesis_hash
        or experiment.independent_variable is not ResearchMechanism.EXPOSURE_CONTROL
        or hypothesis.statement != ORIGINAL_HYPOTHESIS_STATEMENT
        or hypothesis.mechanism.value != ORIGINAL_MECHANISM_DESCRIPTION
        or hypothesis.falsifiable_prediction != ORIGINAL_FALSIFIABLE_PREDICTION
    ):
        raise RuntimeError("Ledger Hypothesis 3 is not exact Exposure Control.")
    return synthesis, hypothesis


async def freeze_offline() -> dict[str, object]:
    for credential in (
        "QUANTOS_TIINGO_API_TOKEN",
        "QUANTOS_ALPHA_VANTAGE_API_KEY",
    ):
        os.environ.pop(credential, None)
    store = ExposureControlClosureReadinessStore(M1_29_ROOT)
    if not store.is_empty():
        raise RuntimeError("M1-29 artifacts already exist; replacement is prohibited.")
    if _year_2027_metadata_count() != 0:
        raise RuntimeError("2027 local price metadata exists; fail closed.")
    historical_before = _historical_hashes()
    metadata_before = _data_metadata()
    snapshots_before = _snapshot_count()
    _, hypothesis = _load_authority()
    source_hashes = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (
            ROOT / "quantos/research/exposure_control_readiness_models.py",
            ROOT / "scripts/freeze_holding_closure_and_exposure_readiness.py",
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
        approval_before = await _approval_count(resources.session_factory)
        version = await SQLAlchemyStrategyVersionRepository(
            resources.session_factory
        ).get_by_id(HOLDING_STRATEGY_VERSION_ID)
        if version is None or version.status is not StrategyStatus.TESTING:
            raise RuntimeError("Holding Constraint StrategyVersion is not TESTING.")
        if approval_before != 0:
            raise RuntimeError("Holding Constraint approval count is not zero.")

        closure = _closure(code_provenance)
        store.write_closure(closure)
        if store.load_closure() != closure:
            raise RuntimeError("M1-29 closure disk reload differs.")
        readiness = _readiness(hypothesis, code_provenance)
        store.write_readiness(readiness)
        if store.load_readiness() != readiness:
            raise RuntimeError("M1-29 readiness disk reload differs.")

        production_after = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_after = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_after = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        approval_after = await _approval_count(resources.session_factory)
        if (
            production_after != production_before
            or research_after != research_before
            or governance_after != governance_before
            or approval_after != approval_before
        ):
            raise RuntimeError("M1-29 database side-effect gate failed.")
    finally:
        await resources.engine.dispose()

    if (
        _historical_hashes() != historical_before
        or _data_metadata() != metadata_before
        or _snapshot_count() != snapshots_before
        or _year_2027_metadata_count() != 0
    ):
        raise RuntimeError("M1-29 historical or data-integrity gate failed.")
    closure = store.load_closure()
    readiness = store.load_readiness()
    return {
        "status": "succeeded",
        "closure_hash": closure.closure_hash,
        "closure_state": closure.closure_state,
        "hypothesis_3_name": readiness.exact_name,
        "hypothesis_3_hash": readiness.hypothesis_hash,
        "hypothesis_3_ledger_status": readiness.ledger_status,
        "readiness_hash": readiness.readiness_hash,
        "readiness_state": readiness.readiness_state,
        "unresolved_semantic_fields": readiness.unresolved_semantic_fields,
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
