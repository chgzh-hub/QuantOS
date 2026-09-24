"""Freeze M1-33 from authoritative artifacts without executing research."""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from pathlib import Path
from typing import Literal

from quantos.research.exposure_control_development_artifacts import (
    ExposureControlDevelopmentProtocolStore,
)
from quantos.research.exposure_control_development_evaluation_artifacts import (
    ExposureControlDevelopmentEvaluationStore,
)
from quantos.research.exposure_control_development_provenance_artifacts import (
    ExposureControlDevelopmentProvenanceStore,
)
from quantos.research.exposure_control_semantic_artifacts import (
    ExposureControlSemanticArtifactStore,
)
from quantos.research.hypothesis3_closure_hypothesis4_readiness_artifacts import (
    Hypothesis3ClosureHypothesis4ReadinessStore,
)
from quantos.research.hypothesis3_closure_hypothesis4_readiness_models import (
    ALLOWED_NEXT_ACTION,
    BASELINE_IDENTITY,
    CANDIDATE_DESIGN_CONSTRAINTS,
    CANDIDATE_SET,
    CLOSURE_STATE,
    DEVELOPMENT_CONTAMINATION,
    DEVELOPMENT_EVALUATION_HASH,
    DEVELOPMENT_OBSERVATION_STATE,
    DEVELOPMENT_PROTOCOL_HASH,
    DEVELOPMENT_SNAPSHOT_HASH,
    HYPOTHESIS_3_HASH,
    HYPOTHESIS_4_HASH,
    HYPOTHESIS_4_MECHANISM,
    HYPOTHESIS_4_PREDICTION,
    HYPOTHESIS_4_STATEMENT,
    LEDGER_HASH,
    PROHIBITED_EXPOSURE_ACTIONS,
    PROVENANCE_AMENDMENT_HASH,
    READINESS_AMENDMENT_HASH,
    SEMANTIC_SPECIFICATION_HASH,
    UNRESOLVED_CHANGED_DIMENSION,
    VALIDATION_AUTHORIZATION,
    VALIDATION_SNAPSHOT_HASH,
    ExposureCandidateClosureStatus,
    Hypothesis4ContaminationStatus,
    Hypothesis4DatasetStatus,
    Hypothesis4SemanticQuestion,
    M133SideEffects,
    OpportunityCostSummary,
    QuestionName,
    RiskPreservationSummary,
    finalize_closure,
    finalize_readiness,
)
from quantos.research.post_holdout_hypotheses_artifacts import (
    ResearchHypothesisArtifactStore,
)

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M1_16_ROOT = RESEARCH_ROOT / "m1-16"
M1_30_ROOT = RESEARCH_ROOT / "m1-30"
M1_31_ROOT = RESEARCH_ROOT / "m1-31"
M1_32_ROOT = RESEARCH_ROOT / "m1-32"
M1_33_ROOT = RESEARCH_ROOT / "m1-33"
BASE_COMMIT = "c9fa1601f9f2428e2abd50374f7a9a013926247d"
BASELINE_FIXED_DECLARATION = (
    "baseline SimpleTrendFilterTargetPercent behavior remains fixed "
    "except the single declared mechanism"
)
SOURCE_PATHS = (
    ROOT / "quantos/research/post_holdout_hypotheses_models.py",
    ROOT / "quantos/research/exposure_control_development_evaluation_models.py",
    ROOT / "quantos/research/hypothesis3_closure_hypothesis4_readiness_models.py",
    ROOT / "quantos/research/hypothesis3_closure_hypothesis4_readiness_artifacts.py",
    ROOT / "scripts/freeze_exposure_closure_and_turnover_readiness.py",
)


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _code_provenance() -> str:
    sources = {
        path.relative_to(ROOT).as_posix(): _sha256(path.read_bytes())
        for path in SOURCE_PATHS
    }
    return f"base_git:{BASE_COMMIT};sources:{json.dumps(sources, sort_keys=True)}"


def _historical_hashes() -> dict[str, str]:
    return {
        path.relative_to(RESEARCH_ROOT).as_posix(): _sha256(path.read_bytes())
        for path in RESEARCH_ROOT.rglob("*.json")
        if not path.is_relative_to(M1_33_ROOT)
        and not path.is_relative_to(RESEARCH_ROOT / "backtests")
    }


def _data_metadata() -> tuple[tuple[str, int, int], ...]:
    rows = []
    for path in DATA_ROOT.rglob("*"):
        if path.is_file() and not path.is_relative_to(M1_33_ROOT):
            stat = path.stat()
            rows.append(
                (path.relative_to(DATA_ROOT).as_posix(), stat.st_size, stat.st_mtime_ns)
            )
    return tuple(sorted(rows))


def _year_2027_metadata_count() -> int:
    manifest = json.loads((DATA_ROOT / "manifest.json").read_text())
    files = manifest.get("files")
    if not isinstance(files, list):
        raise RuntimeError("Local market-data manifest is malformed.")
    return sum(
        1
        for item in files
        if isinstance(item, dict) and item.get("partition_year") == 2027
    )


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


def _semantic_questions() -> tuple[Hypothesis4SemanticQuestion, ...]:
    rows: tuple[tuple[QuestionName, bool, str], ...] = (
        (
            "UNIQUE_CONTROL_VARIABLE",
            False,
            "Ledger names one turnover-control rule but not its variable.",
        ),
        (
            "CONTROLLED_OBJECT",
            False,
            (
                "Ledger does not state whether signal, target, order, "
                "or execution is controlled."
            ),
        ),
        (
            "ENTRY_SEMANTICS",
            False,
            "Ledger does not define whether or how entry behavior changes.",
        ),
        (
            "EXIT_SEMANTICS",
            False,
            "Ledger does not define whether or how exit behavior changes.",
        ),
        (
            "TARGET_EXPOSURE_SEMANTICS",
            False,
            "Ledger does not define whether target exposure changes.",
        ),
        (
            "TIME_DEPENDENCE",
            False,
            "Ledger does not define whether the rule uses time or cooldown state.",
        ),
        (
            "COST_DEPENDENCE",
            False,
            "Fixed cost assumptions do not specify whether the rule reads cost inputs.",
        ),
        (
            "PORTFOLIO_STATE_DEPENDENCE",
            False,
            "Ledger does not define whether portfolio state is required.",
        ),
        (
            "SIGNAL_EXECUTION_LAYER_BOUNDARY",
            False,
            "Ledger does not locate the mechanism in signal or execution layers.",
        ),
        (
            "INDEPENDENCE_FROM_PRIOR_HYPOTHESES",
            True,
            (
                "Ledger declares a turnover-control-only variant and "
                "one mechanism at a time."
            ),
        ),
    )
    return tuple(
        Hypothesis4SemanticQuestion(
            question=question,
            resolved=resolved,
            evidence=evidence,
        )
        for question, resolved, evidence in rows
    )


def main() -> None:
    store = Hypothesis3ClosureHypothesis4ReadinessStore(M1_33_ROOT)
    if not store.is_empty():
        raise RuntimeError("M1-33 artifact destination is not empty.")

    historical_before = _historical_hashes()
    metadata_before = _data_metadata()
    snapshots_before = _snapshot_count()
    if _year_2027_metadata_count() != 0:
        raise RuntimeError("M1-33 fail-closed: local 2027 metadata exists.")

    ledger = ResearchHypothesisArtifactStore(M1_16_ROOT).load()
    if ledger.ledger_hash != LEDGER_HASH or len(ledger.hypotheses) < 4:
        raise RuntimeError("M1-16 Ledger identity or ordering differs.")
    hypothesis_3 = ledger.hypotheses[2]
    hypothesis_4 = ledger.hypotheses[3]
    template_4 = ledger.experiments[3]
    if hypothesis_3.hypothesis_hash != HYPOTHESIS_3_HASH:
        raise RuntimeError("Hypothesis 3 Ledger identity differs.")
    if (
        hypothesis_4.hypothesis_hash != HYPOTHESIS_4_HASH
        or hypothesis_4.mechanism.value != HYPOTHESIS_4_MECHANISM
        or hypothesis_4.status.value != "PROPOSED"
        or hypothesis_4.statement != HYPOTHESIS_4_STATEMENT
        or hypothesis_4.falsifiable_prediction != HYPOTHESIS_4_PREDICTION
        or template_4.hypothesis_hash != hypothesis_4.hypothesis_hash
        or template_4.independent_variable.value != HYPOTHESIS_4_MECHANISM
        or BASELINE_FIXED_DECLARATION not in template_4.fixed_variables
    ):
        raise RuntimeError("Hypothesis 4 authoritative Ledger facts differ.")

    semantic_store = ExposureControlSemanticArtifactStore(M1_30_ROOT)
    specification = semantic_store.load_specification()
    readiness_amendment = semantic_store.load_amendment()
    protocol = ExposureControlDevelopmentProtocolStore(M1_31_ROOT).load()
    evaluation_store = ExposureControlDevelopmentEvaluationStore(M1_32_ROOT)
    evaluation = evaluation_store.load()
    provenance = ExposureControlDevelopmentProvenanceStore(M1_32_ROOT).load(evaluation)
    if (
        specification.specification_hash != SEMANTIC_SPECIFICATION_HASH
        or readiness_amendment.amendment_hash != READINESS_AMENDMENT_HASH
        or protocol.protocol_hash != DEVELOPMENT_PROTOCOL_HASH
        or tuple(item.off_state_target_percent for item in protocol.candidates)
        != CANDIDATE_SET
        or evaluation.evaluation_hash != DEVELOPMENT_EVALUATION_HASH
        or provenance.amendment_hash != PROVENANCE_AMENDMENT_HASH
        or evaluation.development_state != "OBSERVED_FOR_EXPOSURE_CONTROL_DEVELOPMENT"
        or evaluation.logical_observations != 1
        or evaluation.selected_candidate != "NONE"
        or evaluation.anomaly_state != "NO_IMPLEMENTATION_ANOMALY"
    ):
        raise RuntimeError("M1-32 authority or Development conclusion differs.")

    candidate_decisions = {
        item.candidate: item for item in evaluation.candidate_decisions
    }
    if (
        candidate_decisions[Decimal("0.25")].supported_instrument_count != 0
        or candidate_decisions[Decimal("0.50")].supported_instrument_count != 1
    ):
        raise RuntimeError("M1-32 candidate support counts differ.")
    tradeoffs = {
        (item.candidate, item.instrument): item
        for item in evaluation.tradeoff_decisions
    }
    expected_risk: dict[
        tuple[Decimal, Literal["SPY", "QQQ", "IWM"]], bool
    ] = {
        (Decimal("0.25"), "SPY"): False,
        (Decimal("0.25"), "QQQ"): False,
        (Decimal("0.25"), "IWM"): False,
        (Decimal("0.50"), "SPY"): False,
        (Decimal("0.50"), "QQQ"): False,
        (Decimal("0.50"), "IWM"): True,
    }
    if any(
        not item.opportunity_cost_direction_supported
        for item in evaluation.tradeoff_decisions
    ) or any(
        tradeoffs[key].risk_reduction_preserved != expected
        for key, expected in expected_risk.items()
    ):
        raise RuntimeError("M1-32 opportunity-cost or risk evidence differs.")

    code_provenance = _code_provenance()
    closure = finalize_closure(
        {
            "hypothesis_name": "Exposure Control",
            "hypothesis_hash": HYPOTHESIS_3_HASH,
            "ledger_hash": LEDGER_HASH,
            "semantic_specification_hash": SEMANTIC_SPECIFICATION_HASH,
            "readiness_amendment_hash": READINESS_AMENDMENT_HASH,
            "development_protocol_hash": DEVELOPMENT_PROTOCOL_HASH,
            "development_evaluation_hash": DEVELOPMENT_EVALUATION_HASH,
            "provenance_amendment_hash": PROVENANCE_AMENDMENT_HASH,
            "development_observation_state": DEVELOPMENT_OBSERVATION_STATE,
            "logical_observations": 1,
            "candidate_set": CANDIDATE_SET,
            "candidates": (
                ExposureCandidateClosureStatus(
                    candidate=Decimal("0.25"),
                    supported_instrument_count=0,
                    multi_instrument_state="MULTI_INSTRUMENT_TRADEOFF_CRITERION_FAIL",
                    freeze_state="FROZEN_AFTER_DEVELOPMENT_NOT_SELECTED",
                ),
                ExposureCandidateClosureStatus(
                    candidate=Decimal("0.50"),
                    supported_instrument_count=1,
                    multi_instrument_state="MULTI_INSTRUMENT_TRADEOFF_CRITERION_FAIL",
                    freeze_state="FROZEN_AFTER_DEVELOPMENT_NOT_SELECTED",
                ),
            ),
            "selected_candidate": "NONE",
            "implementation_anomaly_state": "NO_IMPLEMENTATION_ANOMALY",
            "opportunity_cost_evidence": tuple(
                OpportunityCostSummary(
                    candidate=value,
                    supported_instrument_count=3,
                    state="OPPORTUNITY_COST_DIRECTION_SUPPORTED_ALL_INSTRUMENTS",
                )
                for value in (Decimal("0.25"), Decimal("0.50"))
            ),
            "risk_preservation_evidence": (
                RiskPreservationSummary(
                    candidate=Decimal("0.25"),
                    spy_preserved=False,
                    qqq_preserved=False,
                    iwm_preserved=False,
                ),
                RiskPreservationSummary(
                    candidate=Decimal("0.50"),
                    spy_preserved=False,
                    qqq_preserved=False,
                    iwm_preserved=True,
                ),
            ),
            "closure_state": CLOSURE_STATE,
            "validation_authorization": VALIDATION_AUTHORIZATION,
            "validation_strategy_runs": 0,
            "accounting_fix_timing": "BEFORE_SUCCESSFUL_FORMAL_DEVELOPMENT_EXECUTION",
            "accounting_semantics": "CORPORATE_ACTION_ACCOUNTING_V1_UNCHANGED",
            "original_evaluation_preserved": True,
            "formal_run_repeated_for_provenance": False,
            "prohibited_future_actions": PROHIBITED_EXPOSURE_ACTIONS,
            "allowed_next_action": ALLOWED_NEXT_ACTION,
            "cross_hypothesis_contamination": DEVELOPMENT_CONTAMINATION,
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "provider_calls": 0,
            "code_provenance": code_provenance,
        }
    )
    development_dataset, validation_dataset = _datasets()
    readiness = finalize_readiness(
        {
            "hypothesis_3_closure_hash": closure.closure_hash,
            "hypothesis_name": HYPOTHESIS_4_MECHANISM,
            "hypothesis_hash": HYPOTHESIS_4_HASH,
            "ledger_hash": LEDGER_HASH,
            "ledger_status": "PROPOSED",
            "original_priority": 4,
            "original_statement": hypothesis_4.statement,
            "original_mechanism_description": hypothesis_4.mechanism.value,
            "original_falsifiable_prediction": hypothesis_4.falsifiable_prediction,
            "baseline_identity": BASELINE_IDENTITY,
            "baseline_source": "M1_16_LEDGER_EXPERIMENT_FIXED_VARIABLES",
            "independent_from_signal_persistence": True,
            "independent_from_holding_constraint": True,
            "independent_from_exposure_control": True,
            "combination_authorized": False,
            "single_changed_dimension": UNRESOLVED_CHANGED_DIMENSION,
            "semantic_questions": _semantic_questions(),
            "candidate_design_constraints": CANDIDATE_DESIGN_CONSTRAINTS,
            "candidate_values_selected": False,
            "candidate_values": (),
            "development_dataset": development_dataset,
            "validation_dataset": validation_dataset,
            "contamination_map": _contamination(),
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "readiness_rationale": (
                (
                    "Ledger supplies a falsifiable direction but not an "
                    "executable mechanism."
                ),
                (
                    "The unique variable and signal/target/order/execution "
                    "layer are unresolved."
                ),
                (
                    "Entry, exit, target, time, cost, and portfolio-state "
                    "semantics are unresolved."
                ),
                (
                    "Fail-closed readiness is NOT_READY; no candidate "
                    "values were selected."
                ),
            ),
            "side_effects": M133SideEffects(),
            "code_provenance": code_provenance,
        }
    )
    if readiness.readiness_state != "NOT_READY":
        raise RuntimeError("Ambiguous Hypothesis 4 semantics did not fail closed.")

    store.write_closure(closure)
    store.write_readiness(readiness)
    if store.load_closure() != closure or store.load_readiness() != readiness:
        raise RuntimeError("M1-33 artifact reload differs.")
    if (
        _historical_hashes() != historical_before
        or _data_metadata() != metadata_before
        or _snapshot_count() != snapshots_before
        or _year_2027_metadata_count() != 0
    ):
        raise RuntimeError("M1-33 changed historical or market-data state.")

    print("M1-33 artifacts: frozen")
    print(f"closure_hash={closure.closure_hash}")
    print(f"readiness_hash={readiness.readiness_hash}")
    print(f"hypothesis_4={readiness.hypothesis_name}")
    print(f"readiness_state={readiness.readiness_state}")
    print("provider_calls=0")
    print("strategy_runs=0")
    print("benchmark_runs=0")
    print("backtest_delta=0")
    print("metrics_delta=0")
    print("snapshot_delta=0")
    print("strategy_version_delta=0")
    print("approval_delta=0")
    print("production_delta=0")


if __name__ == "__main__":
    main()
