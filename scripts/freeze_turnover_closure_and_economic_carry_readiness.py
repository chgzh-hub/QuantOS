"""Freeze M1-40 from authoritative artifacts without executing research."""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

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
from quantos.research.post_holdout_hypotheses_artifacts import (
    ResearchHypothesisArtifactStore,
)
from quantos.research.post_holdout_hypotheses_models import ResearchMechanism
from quantos.research.turnover_control_closure_hypothesis5_readiness_artifacts import (
    TurnoverControlClosureHypothesis5ReadinessStore,
)
from quantos.research.turnover_control_closure_hypothesis5_readiness_models import (
    BASELINE_IDENTITY,
    DEVELOPMENT_EVALUATION_HASH,
    DEVELOPMENT_PROTOCOL_HASH,
    DEVELOPMENT_SNAPSHOT_HASH,
    H4_CANDIDATE_25_STATE,
    H4_CANDIDATE_50_STATE,
    H4_CLOSURE_STATE,
    H4_PROHIBITED_ACTIONS,
    H5_DATA_REQUIREMENTS,
    HYPOTHESIS_4_HASH,
    HYPOTHESIS_5_HASH,
    HYPOTHESIS_5_MECHANISM,
    HYPOTHESIS_5_PREDICTION,
    HYPOTHESIS_5_STATEMENT,
    LEDGER_HASH,
    SYNTHESIS_HASH,
    UNRESOLVED_CHANGED_DIMENSION,
    UNRESOLVED_CONTROLLED_LAYER,
    VALIDATION_EVALUATION_HASH,
    VALIDATION_PROTOCOL_HASH,
    VALIDATION_SEAL_HASH,
    VALIDATION_SNAPSHOT_HASH,
    Hypothesis5ContaminationStatus,
    Hypothesis5DatasetStatus,
    Hypothesis5SemanticQuestion,
    M140SideEffects,
    QuestionName,
    finalize_closure,
    finalize_readiness,
)
from quantos.research.turnover_control_development_evaluation_artifacts import (
    TurnoverControlDevelopmentEvaluationStore,
)
from quantos.research.turnover_control_evidence_synthesis_artifacts import (
    TurnoverControlEvidenceSynthesisStore,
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
M1_36_ROOT = RESEARCH_ROOT / "m1-36"
M1_37_ROOT = RESEARCH_ROOT / "m1-37"
M1_38_ROOT = RESEARCH_ROOT / "m1-38"
M1_39_ROOT = RESEARCH_ROOT / "m1-39"
M1_40_ROOT = RESEARCH_ROOT / "m1-40"
BASE_COMMIT = "5d033d636dd86819a541fdb62f701dd9f1d39f2a"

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
        if not path.is_relative_to(M1_40_ROOT)
        and not path.is_relative_to(RESEARCH_ROOT / "backtests")
    }


def _data_metadata() -> tuple[tuple[str, int, int], ...]:
    rows = []
    for path in DATA_ROOT.rglob("*"):
        if path.is_file() and not path.is_relative_to(M1_40_ROOT):
            stat = path.stat()
            rows.append(
                (path.relative_to(DATA_ROOT).as_posix(), stat.st_size, stat.st_mtime_ns)
            )
    return tuple(sorted(rows))


def _semantic_questions() -> tuple[Hypothesis5SemanticQuestion, ...]:
    evidence: tuple[tuple[QuestionName, bool, str], ...] = (
        (
            "CHANGED_DIMENSION",
            False,
            "Ledger says continuity-only but does not define one executable variable.",
        ),
        (
            "CONTROLLED_LAYER",
            False,
            (
                "Ledger does not bind continuity to signal, target, portfolio, "
                "execution, or accounting control."
            ),
        ),
        (
            "CARRY_ECONOMIC_SOURCE",
            True,
            "Ledger explicitly identifies incidental dividend entitlement.",
        ),
        (
            "CORPORATE_ACTION_DEPENDENCY",
            True,
            "Ledger requires authoritative frozen corporate-action facts.",
        ),
        (
            "TARGET_EXPOSURE_SEMANTICS",
            False,
            (
                "Baseline target is fixed but continuity effects on target "
                "exposure are unspecified."
            ),
        ),
        (
            "ENTRY_SEMANTICS",
            False,
            "Ledger does not define whether or how entry eligibility changes.",
        ),
        (
            "EXIT_SEMANTICS",
            False,
            (
                "Ledger does not define exit suppression, release, or "
                "cancellation semantics."
            ),
        ),
        (
            "HOLDING_PERIOD_SEMANTICS",
            False,
            "Ledger does not define a counter, duration, start point, or release rule.",
        ),
        (
            "RETURN_PRICE_CASHFLOW_COST_DEPENDENCE",
            False,
            (
                "Optimization is forbidden, but permitted runtime inputs are "
                "not fully specified."
            ),
        ),
        (
            "PORTFOLIO_STATE_DEPENDENCE",
            False,
            "Ledger does not define whether position or entitlement state may be read.",
        ),
        (
            "FUTURE_INFORMATION_DEPENDENCE",
            True,
            "Future corporate-action inspection and ex-date targeting are prohibited.",
        ),
        (
            "LOOKAHEAD_PREVENTION",
            False,
            (
                "The prohibition is clear, but executable point-in-time "
                "enforcement is unspecified."
            ),
        ),
        (
            "INDEPENDENCE_FROM_H1_H4",
            True,
            "M1-40 forbids inheritance or combination with H1 through H4 mechanisms.",
        ),
        (
            "EXISTING_DATA_ACCOUNTING_SUPPORT",
            True,
            (
                "Frozen corporate-action facts and accounting v1 support "
                "dividend entitlement facts."
            ),
        ),
        (
            "REMAINING_LEDGER_AMBIGUITY",
            False,
            "Critical state-transition and layer boundaries remain unresolved.",
        ),
    )
    return tuple(
        Hypothesis5SemanticQuestion(
            question=question,
            resolved=resolved,
            evidence=description,
        )
        for question, resolved, description in evidence
    )


def _datasets() -> tuple[Hypothesis5DatasetStatus, Hypothesis5DatasetStatus]:
    return (
        Hypothesis5DatasetStatus(
            role="DEVELOPMENT",
            dataset_snapshot_hash=DEVELOPMENT_SNAPSHOT_HASH,
            evaluation_range="[2010-01-01, 2018-01-01)",
            state="MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET",
            observed_by_hypotheses=(
                "HYPOTHESIS_1",
                "HYPOTHESIS_2",
                "HYPOTHESIS_3",
                "HYPOTHESIS_4",
            ),
            hypothesis_5_executed=False,
            globally_unseen=False,
            reuse_requires_prior_protocol_freeze=True,
        ),
        Hypothesis5DatasetStatus(
            role="VALIDATION",
            dataset_snapshot_hash=VALIDATION_SNAPSHOT_HASH,
            evaluation_range="[2018-01-01, 2022-01-01)",
            state="MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET",
            observed_by_hypotheses=(
                "HYPOTHESIS_1",
                "HYPOTHESIS_2",
                "HYPOTHESIS_4",
            ),
            hypothesis_5_executed=False,
            globally_unseen=False,
            reuse_requires_prior_protocol_freeze=True,
        ),
    )


def _contamination() -> tuple[Hypothesis5ContaminationStatus, ...]:
    values = (
        (
            "2010-2017",
            "OBSERVED_BY_HYPOTHESES_1_2_3_4",
            ("H1", "H2", "H3", "H4"),
            "multi-hypothesis observed Development data",
        ),
        (
            "2018-2021",
            "OBSERVED_BY_HYPOTHESES_1_2_4",
            ("H1", "H2", "H4"),
            "multi-hypothesis observed Validation data",
        ),
        (
            "2025",
            "EVALUATED / STRICT_HOLDOUT_CONSUMED",
            ("M1-14",),
            "not reusable as unseen H5 evidence",
        ),
        (
            "2026",
            "CONTAMINATED / PARTIALLY_EVALUATED",
            ("M1-07",),
            "not a complete strict unseen year",
        ),
        (
            "2027",
            "NOT_FETCHED / NOT_OBSERVED",
            (),
            "protected future strict-holdout candidate",
        ),
    )
    return tuple(
        Hypothesis5ContaminationStatus(
            interval=interval,
            state=state,
            observed_by=observed_by,
            hypothesis_5_executed=False,
            implication=implication,
        )
        for interval, state, observed_by, implication in values
    )


def _load_authority() -> tuple[Any, Any, Any]:
    ledger = ResearchHypothesisArtifactStore(M1_16_ROOT).load()
    if len(ledger.hypotheses) < 5 or len(ledger.experiments) < 5:
        raise RuntimeError("M1-16 Ledger has no exact fifth hypothesis.")
    hypothesis_5 = ledger.hypotheses[4]
    experiment_5 = ledger.experiments[4]

    development_store = TurnoverControlDevelopmentEvaluationStore(M1_36_ROOT)
    development = development_store.load_evaluation()
    development_store.load_replay(development)
    validation_store = TurnoverControlValidationProtocolStore(M1_37_ROOT)
    validation_protocol = validation_store.load_protocol()
    validation_seal = validation_store.load_seal(validation_protocol)
    execution_store = TurnoverControlValidationExecutionStore(M1_38_ROOT)
    validation = execution_store.load_evaluation()
    execution_store.load_replay()
    synthesis = TurnoverControlEvidenceSynthesisStore(M1_39_ROOT).load()
    if (
        ledger.ledger_hash != LEDGER_HASH
        or hypothesis_5.hypothesis_hash != HYPOTHESIS_5_HASH
        or hypothesis_5.mechanism is not ResearchMechanism.ECONOMIC_CARRY
        or hypothesis_5.status.value != "PROPOSED"
        or hypothesis_5.statement != HYPOTHESIS_5_STATEMENT
        or hypothesis_5.falsifiable_prediction != HYPOTHESIS_5_PREDICTION
        or experiment_5.hypothesis_hash != HYPOTHESIS_5_HASH
        or experiment_5.independent_variable is not ResearchMechanism.ECONOMIC_CARRY
        or not any(
            "baseline SimpleTrendFilterTargetPercent behavior remains fixed" in item
            for item in experiment_5.fixed_variables
        )
        or development.evaluation_hash != DEVELOPMENT_EVALUATION_HASH
        or validation_protocol.protocol_hash != VALIDATION_PROTOCOL_HASH
        or validation_seal.seal_hash != VALIDATION_SEAL_HASH
        or validation.evaluation_hash != VALIDATION_EVALUATION_HASH
        or synthesis.synthesis_hash != SYNTHESIS_HASH
        or synthesis.hypothesis_hash != HYPOTHESIS_4_HASH
        or synthesis.overall_research_state != H4_CLOSURE_STATE
    ):
        raise RuntimeError("M1-40 authority or exact Ledger identity mismatch.")
    return hypothesis_5, synthesis, experiment_5


def _build_closure(synthesis: Any, *, code_provenance: str) -> Any:
    return finalize_closure(
        {
            "hypothesis_name": "Turnover Control",
            "hypothesis_hash": HYPOTHESIS_4_HASH,
            "ledger_hash": LEDGER_HASH,
            "development_protocol_hash": DEVELOPMENT_PROTOCOL_HASH,
            "development_evaluation_hash": DEVELOPMENT_EVALUATION_HASH,
            "validation_protocol_hash": VALIDATION_PROTOCOL_HASH,
            "validation_seal_hash": VALIDATION_SEAL_HASH,
            "validation_evaluation_hash": VALIDATION_EVALUATION_HASH,
            "synthesis_hash": SYNTHESIS_HASH,
            "frozen_candidate_bps": 25,
            "candidate_25_state": H4_CANDIDATE_25_STATE,
            "candidate_50_state": H4_CANDIDATE_50_STATE,
            "development_evidence": synthesis.development_evidence,
            "validation_evidence": synthesis.validation_evidence,
            "development_supported_count": 3,
            "validation_supported_count": 3,
            "validation_classification": "HYPOTHESIS_SPECIFIC_VALIDATION",
            "mechanism_state": synthesis.mechanism_replication_state,
            "economic_state": synthesis.economic_evidence_state,
            "benchmark_context": synthesis.benchmark_context,
            "future_holdout_decision": synthesis.future_strict_holdout_decision,
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "prohibited_future_actions": H4_PROHIBITED_ACTIONS,
            "closure_state": H4_CLOSURE_STATE,
            "side_effects": M140SideEffects(),
            "code_provenance": code_provenance,
        }
    )


def _build_readiness(
    hypothesis_5: Any,
    closure_hash: str,
    *,
    code_provenance: str,
) -> Any:
    development, validation = _datasets()
    return finalize_readiness(
        {
            "hypothesis_4_closure_hash": closure_hash,
            "hypothesis_name": HYPOTHESIS_5_MECHANISM,
            "hypothesis_hash": hypothesis_5.hypothesis_hash,
            "ledger_hash": LEDGER_HASH,
            "ledger_status": hypothesis_5.status.value,
            "original_priority": 5,
            "original_statement": hypothesis_5.statement,
            "original_mechanism_description": hypothesis_5.mechanism.value,
            "original_falsifiable_prediction": hypothesis_5.falsifiable_prediction,
            "baseline_identity": BASELINE_IDENTITY,
            "baseline_source": "M1_16_LEDGER_EXPERIMENT_FIXED_VARIABLES",
            "independent_from_signal_persistence": True,
            "independent_from_holding_constraint": True,
            "independent_from_exposure_control": True,
            "independent_from_turnover_control": True,
            "combination_authorized": False,
            "single_changed_dimension": UNRESOLVED_CHANGED_DIMENSION,
            "controlled_layer": UNRESOLVED_CONTROLLED_LAYER,
            "economic_carry_source": (
                "INCIDENTAL_DIVIDEND_ENTITLEMENT_FROM_HOLDING_CONTINUITY"
            ),
            "corporate_action_dependency": (
                "AUTHORITATIVE_FROZEN_CORPORATE_ACTION_FACTS_REQUIRED"
            ),
            "semantic_questions": _semantic_questions(),
            "data_requirements": H5_DATA_REQUIREMENTS,
            "candidate_values_selected": False,
            "candidate_values": (),
            "development_dataset": development,
            "validation_dataset": validation,
            "contamination_map": _contamination(),
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "readiness_rationale": (
                "Ledger fixes incidental dividend entitlement as the economic source.",
                (
                    "Ledger prohibits future corporate-action inspection and "
                    "ex-date targeting."
                ),
                (
                    "The executable continuity variable, controlled layer, state "
                    "transitions, and point-in-time enforcement remain unresolved."
                ),
                "No H5 candidate value may be selected during readiness assessment.",
            ),
            "required_next_action": (
                "HYPOTHESIS_5_SEMANTIC_RESOLUTION_AND_READINESS_AMENDMENT"
            ),
            "side_effects": M140SideEffects(),
            "code_provenance": code_provenance,
        }
    )


async def freeze_offline() -> dict[str, object]:
    store = TurnoverControlClosureHypothesis5ReadinessStore(M1_40_ROOT)
    if not store.is_empty():
        raise RuntimeError("M1-40 artifacts already exist; replacement is prohibited.")
    if _year_2027_metadata_count() != 0:
        raise RuntimeError("2027 local price metadata exists; fail closed.")
    historical_before = _historical_hashes()
    metadata_before = _data_metadata()
    snapshot_count_before = len(
        tuple((DATA_ROOT / "snapshots").glob("*/snapshot.json"))
    )
    hypothesis_5, synthesis, _ = _load_authority()
    source_hashes = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (
            ROOT
            / (
                "quantos/research/"
                "turnover_control_closure_hypothesis5_readiness_models.py"
            ),
            ROOT / "scripts/freeze_turnover_closure_and_economic_carry_readiness.py",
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

        closure = _build_closure(synthesis, code_provenance=code_provenance)
        readiness = _build_readiness(
            hypothesis_5,
            closure.closure_hash,
            code_provenance=code_provenance,
        )
        store.write_closure(closure)
        store.write_readiness(readiness)
        if store.load_closure() != closure or store.load_readiness() != readiness:
            raise RuntimeError("M1-40 disk reload differs.")

        production_after = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_after = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_after = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        if (
            production_after != production_before
            or research_after != research_before
            or governance_after != governance_before
        ):
            raise RuntimeError("M1-40 database side-effect gate failed.")
    finally:
        await resources.engine.dispose()

    if (
        _historical_hashes() != historical_before
        or _data_metadata() != metadata_before
        or len(tuple((DATA_ROOT / "snapshots").glob("*/snapshot.json")))
        != snapshot_count_before
        or _year_2027_metadata_count() != 0
    ):
        raise RuntimeError("M1-40 historical or data-integrity gate failed.")
    final_closure = store.load_closure()
    final_readiness = store.load_readiness()
    return {
        "status": "succeeded",
        "closure_hash": final_closure.closure_hash,
        "closure_state": final_closure.closure_state,
        "hypothesis_5_name": final_readiness.hypothesis_name,
        "hypothesis_5_hash": final_readiness.hypothesis_hash,
        "readiness_hash": final_readiness.readiness_hash,
        "readiness_state": final_readiness.readiness_state,
        "candidate_values_selected": False,
        "provider_calls": 0,
        "strategy_runs": 0,
        "benchmark_runs": 0,
        "backtest_delta": 0,
        "replay_runs": 0,
        "metrics_delta": 0,
        "snapshot_delta": 0,
        "strategy_version_delta": 0,
        "approval_delta": 0,
        "production_side_effects": 0,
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
