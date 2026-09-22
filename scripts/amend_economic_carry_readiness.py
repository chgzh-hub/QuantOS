"""Freeze M1-41 semantics and readiness amendment without research execution."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any, cast

from sqlalchemy import func, select

from quantos.backtest.corporate_actions import CORPORATE_ACTION_ACCOUNTING_VERSION
from quantos.config import load_settings
from quantos.data.real_market.independent_research_artifacts import (
    IndependentResearchDatasetArtifactStore,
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
from quantos.research.economic_carry_semantic_artifacts import (
    EconomicCarrySemanticArtifactStore,
)
from quantos.research.economic_carry_semantic_models import (
    ACCOUNTING_DEPENDENCY,
    ACCOUNTING_SEQUENCE,
    ADDITIONAL_ENTITLEMENT_METRICS,
    BASELINE_EQUIVALENCE,
    BASELINE_IDENTITY,
    CHANGED_DIMENSION,
    CONTINUITY_DIAGNOSTICS,
    CONTROLLED_LAYER,
    CORPORATE_ACTION_BINDING_HASH,
    CORPORATE_ACTION_QUALIFICATION_HASH,
    ECONOMIC_METRICS,
    ENTRY_SEMANTICS,
    EQUALITY_OUTCOME,
    EXIT_SEMANTICS,
    FORBIDDEN_CORPORATE_ACTION_INPUTS,
    FUTURE_CANDIDATE_CONSTRAINTS,
    HYPOTHESIS_5_HASH,
    LEDGER_HASH,
    LOOKAHEAD_PROTECTION,
    M1_39_SYNTHESIS_HASH,
    M1_40_H4_CLOSURE_HASH,
    M1_40_READINESS_HASH,
    MECHANISM_TYPE,
    ORIGINAL_FALSIFIABLE_PREDICTION,
    ORIGINAL_HYPOTHESIS_STATEMENT,
    POINT_IN_TIME_RULE,
    PRIMARY_MECHANISM_CRITERION,
    PRIMARY_MECHANISM_METRIC,
    RAW_REGIME_DEFINITION,
    RESOLVED_SEMANTIC_FIELDS,
    RUNTIME_ALLOWED_INPUTS,
    SEMANTIC_SUPPLEMENT_PROVENANCE,
    TARGET_MAPPING,
    TIME_DEPENDENCE,
    CorporateActionSourceIdentity,
    EconomicCarryReadinessCondition,
    M141SideEffects,
    ResolvedEconomicCarrySemanticField,
    finalize_amendment,
    finalize_specification,
)
from quantos.research.post_holdout_hypotheses_artifacts import (
    ResearchHypothesisArtifactStore,
)
from quantos.research.post_holdout_hypotheses_models import (
    HypothesisStatus,
    ResearchMechanism,
)
from quantos.research.turnover_control_closure_hypothesis5_readiness_artifacts import (
    TurnoverControlClosureHypothesis5ReadinessStore,
)
from quantos.research.turnover_control_closure_hypothesis5_readiness_models import (
    DEVELOPMENT_SNAPSHOT_HASH,
    VALIDATION_SNAPSHOT_HASH,
    Hypothesis5ContaminationStatus,
    Hypothesis5DatasetStatus,
)
from quantos.research.turnover_control_evidence_synthesis_artifacts import (
    TurnoverControlEvidenceSynthesisStore,
)

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M1_16_ROOT = RESEARCH_ROOT / "m1-16"
M1_17_ROOT = RESEARCH_ROOT / "m1-17"
M1_39_ROOT = RESEARCH_ROOT / "m1-39"
M1_40_ROOT = RESEARCH_ROOT / "m1-40"
M1_41_ROOT = RESEARCH_ROOT / "m1-41"
BASE_COMMIT = "d11ba470989e412862e7454c0ac2c2b8bd08c05c"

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
        if not path.is_relative_to(M1_41_ROOT)
        and not path.is_relative_to(RESEARCH_ROOT / "backtests")
    }


def _data_metadata() -> tuple[tuple[str, int, int], ...]:
    rows = []
    for path in DATA_ROOT.rglob("*"):
        if path.is_file() and not path.is_relative_to(M1_41_ROOT):
            stat = path.stat()
            rows.append(
                (path.relative_to(DATA_ROOT).as_posix(), stat.st_size, stat.st_mtime_ns)
            )
    return tuple(sorted(rows))


def _snapshot_count() -> int:
    return len(tuple((DATA_ROOT / "snapshots").glob("*/snapshot.json")))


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
    rows = (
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
        for interval, state, observed_by, implication in rows
    )


def _conditions() -> tuple[EconomicCarryReadinessCondition, ...]:
    rows = (
        ("EXACT_H5_IDENTITY_VERIFIED", "Exact H5 and authority hashes match."),
        (
            "ORIGINAL_LEDGER_TEXT_PRESERVED",
            "The statement and falsifiable prediction are preserved verbatim.",
        ),
        (
            "EXIT_ONLY_CONTINUITY_GRACE_EXPLICIT",
            "The mechanism is an exit-only continuity grace.",
        ),
        (
            "SINGLE_VARIABLE_EXPLICIT",
            "exit_continuity_grace_bars is the sole changed dimension.",
        ),
        ("BASELINE_ZERO_EXPLICIT", "The semantic baseline is exactly zero bars."),
        ("ENTRY_UNCHANGED", "RAW_ON enters immediately from OFF."),
        (
            "EXIT_RULE_EXPLICIT",
            "Exit occurs only when consecutive RAW_OFF count exceeds grace.",
        ),
        (
            "RESET_SEMANTICS_EXPLICIT",
            "RAW_ON and completed exits reset the RAW_OFF counter.",
        ),
        ("TARGET_MAPPING_UNCHANGED", "ON maps to one and OFF maps to zero."),
        (
            "H1_INDEPENDENCE_EXPLICIT",
            "No Signal Persistence runtime or entry confirmation is used.",
        ),
        (
            "H2_INDEPENDENCE_EXPLICIT",
            "No position age or minimum holding period is used.",
        ),
        (
            "H3_INDEPENDENCE_EXPLICIT",
            "No partial exposure floor is used.",
        ),
        (
            "H4_INDEPENDENCE_EXPLICIT",
            "No hysteresis threshold or 25 bps band is used.",
        ),
        (
            "CORPORATE_ACTIONS_ABSENT_FROM_RUNTIME",
            "All dividend and corporate-action facts are forbidden runtime inputs.",
        ),
        (
            "ENTITLEMENT_ACCOUNTING_POST_STRATEGY_ONLY",
            "Accounting begins only after the strategy and position path is frozen.",
        ),
        (
            "PRIMARY_ENTITLEMENT_METRIC_EXPLICIT",
            "Strictly increased entitlement-event count is the primary criterion.",
        ),
        (
            "POINT_IN_TIME_PROTECTION_EXPLICIT",
            "Decisions use only information visible at the current bar.",
        ),
        (
            "CANDIDATE_VALUES_NOT_SELECTED",
            "M1-41 selects no positive grace value.",
        ),
        (
            "FROZEN_CORPORATE_ACTION_IDENTITY_CONFIRMED",
            "M1-17 qualification and binding identities validate offline.",
        ),
        (
            "NO_REAL_RESEARCH_EXECUTION",
            "No Strategy, Benchmark, Backtest, Replay, Metrics, or Provider ran.",
        ),
        (
            "FUTURE_2027_UNTOUCHED",
            "2027 remains not fetched and not observed with zero metadata.",
        ),
    )
    return tuple(
        EconomicCarryReadinessCondition(
            condition=cast(Any, name), satisfied=True, evidence=evidence
        )
        for name, evidence in rows
    )


def _corporate_action_sources(
    qualification: Any,
) -> tuple[
    CorporateActionSourceIdentity,
    CorporateActionSourceIdentity,
    CorporateActionSourceIdentity,
]:
    values = tuple(
        CorporateActionSourceIdentity(
            symbol=item.instrument.symbol,
            exchange=item.instrument.exchange,
            source=item.source,
            content_hash=item.content_hash,
            accounting_expressible=item.accounting_expressible,
        )
        for item in qualification.corporate_actions
    )
    if len(values) != 3:
        raise RuntimeError("Corporate Action source identity is incomplete.")
    return values


def _specification(
    hypothesis: Any,
    qualification: Any,
    *,
    code_provenance: str,
) -> Any:
    development, validation = _datasets()
    return finalize_specification(
        {
            "hypothesis_name": hypothesis.mechanism.value,
            "hypothesis_hash": hypothesis.hypothesis_hash,
            "ledger_hash": LEDGER_HASH,
            "ledger_status": hypothesis.status.value,
            "original_priority": 5,
            "original_ledger_statement": hypothesis.statement,
            "original_falsifiable_prediction": hypothesis.falsifiable_prediction,
            "semantic_supplement_provenance": SEMANTIC_SUPPLEMENT_PROVENANCE,
            "previous_readiness_hash": M1_40_READINESS_HASH,
            "previous_readiness_state": "NOT_READY",
            "h4_closure_hash": M1_40_H4_CLOSURE_HASH,
            "h4_synthesis_hash": M1_39_SYNTHESIS_HASH,
            "mechanism_type": MECHANISM_TYPE,
            "changed_dimension": CHANGED_DIMENSION,
            "variable_type": "NON_NEGATIVE_INTEGER",
            "baseline_value_bars": 0,
            "baseline_identity": BASELINE_IDENTITY,
            "sma_period": 5,
            "raw_regime_definition": RAW_REGIME_DEFINITION,
            "controlled_layer": CONTROLLED_LAYER,
            "initial_strategy_state": "OFF",
            "initial_consecutive_raw_off_count": 0,
            "entry_semantics": ENTRY_SEMANTICS,
            "exit_semantics": EXIT_SEMANTICS,
            "raw_on_semantics": "RESET_COUNT_TO_ZERO_AND_KEEP_ON",
            "raw_off_semantics": "INCREMENT_COUNT_BY_ONE",
            "exit_condition": (
                "consecutive_raw_off_count > exit_continuity_grace_bars"
            ),
            "non_exit_semantics": "KEEP_ON_WHILE_COUNT_DOES_NOT_EXCEED_GRACE",
            "exit_reset_semantics": "SET_OFF_AND_RESET_COUNT_TO_ZERO",
            "baseline_equivalence": BASELINE_EQUIVALENCE,
            "target_mapping": TARGET_MAPPING,
            "on_target_percent": 1,
            "off_target_percent": 0,
            "allowed_strategy_states": ("ON", "OFF"),
            "allowed_additional_state": ("consecutive_raw_off_count",),
            "explicit_time_dependence": TIME_DEPENDENCE,
            "holding_age_dependency": "NONE",
            "entry_confirmation": "DISABLED",
            "signal_persistence_runtime": "DISABLED",
            "minimum_holding_period": "DISABLED",
            "hysteresis_band": "DISABLED",
            "partial_exposure_floor": "DISABLED",
            "independent_from_signal_persistence": True,
            "independent_from_holding_constraint": True,
            "independent_from_exposure_control": True,
            "independent_from_turnover_control": True,
            "combination_authorized": False,
            "runtime_allowed_inputs": RUNTIME_ALLOWED_INPUTS,
            "forbidden_corporate_action_inputs": FORBIDDEN_CORPORATE_ACTION_INPUTS,
            "point_in_time_rule": POINT_IN_TIME_RULE,
            "lookahead_protection": LOOKAHEAD_PROTECTION,
            "ex_date_targeting": "PROHIBITED",
            "dividend_aware_entry": "PROHIBITED",
            "dividend_aware_exit": "PROHIBITED",
            "dividend_aware_candidate_selection": "PROHIBITED",
            "accounting_dependency": ACCOUNTING_DEPENDENCY,
            "accounting_version": CORPORATE_ACTION_ACCOUNTING_VERSION,
            "accounting_sequence": ACCOUNTING_SEQUENCE,
            "entitlement_continuity_definition": (
                "Count of authoritative eligible dividend corporate-action events "
                "for which actual frozen position history satisfies Corporate "
                "Action Accounting v1 entitlement conditions."
            ),
            "primary_mechanism_metric": PRIMARY_MECHANISM_METRIC,
            "primary_mechanism_criterion": PRIMARY_MECHANISM_CRITERION,
            "equality_outcome": EQUALITY_OUTCOME,
            "additional_entitlement_metrics": ADDITIONAL_ENTITLEMENT_METRICS,
            "dividend_income_role": "DESCRIPTIVE_ONLY",
            "continuity_diagnostics": CONTINUITY_DIAGNOSTICS,
            "economic_metrics": ECONOMIC_METRICS,
            "economic_metrics_can_override_mechanism": False,
            "future_candidate_constraints": FUTURE_CANDIDATE_CONSTRAINTS,
            "candidate_values_selected": False,
            "candidate_values_frozen": False,
            "candidate_values": (),
            "development_dataset": development,
            "validation_dataset": validation,
            "corporate_action_qualification_hash": (qualification.qualification_hash),
            "corporate_action_binding_hash": CORPORATE_ACTION_BINDING_HASH,
            "corporate_action_sources": _corporate_action_sources(qualification),
            "contamination_map": _contamination(),
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "provider_calls": 0,
            "formal_runtime_created": False,
            "code_provenance": code_provenance,
        }
    )


def _amendment(specification: Any, *, code_provenance: str) -> Any:
    resolved = tuple(
        ResolvedEconomicCarrySemanticField(
            field_name=cast(Any, name), resolved_value=value
        )
        for name, value in RESOLVED_SEMANTIC_FIELDS
    )
    return finalize_amendment(
        {
            "hypothesis_hash": HYPOTHESIS_5_HASH,
            "ledger_hash": LEDGER_HASH,
            "previous_readiness_hash": M1_40_READINESS_HASH,
            "previous_readiness_state": "NOT_READY",
            "historical_readiness_preserved": True,
            "semantic_specification_hash": specification.specification_hash,
            "resolved_semantic_fields": resolved,
            "unresolved_semantic_fields": (),
            "independent_from_signal_persistence": True,
            "independent_from_holding_constraint": True,
            "independent_from_exposure_control": True,
            "independent_from_turnover_control": True,
            "combination_authorized": False,
            "candidate_values_selected": False,
            "candidate_values_frozen": False,
            "candidate_values": (),
            "frozen_corporate_action_identity_confirmed": True,
            "corporate_action_qualification_hash": (
                specification.corporate_action_qualification_hash
            ),
            "corporate_action_binding_hash": (
                specification.corporate_action_binding_hash
            ),
            "real_research_executed": False,
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "readiness_conditions": _conditions(),
            "side_effects": M141SideEffects(),
            "readiness_rationale": (
                "M1-40 NOT_READY remains immutable historical evidence.",
                (
                    "The architecture-approved supplement resolves exit-only "
                    "continuity semantics."
                ),
                "Runtime is blind to dividends and every corporate-action fact.",
                "Entitlement is measured only after the strategy path is frozen.",
                "No positive candidate was selected and no research was executed.",
                (
                    "The frozen Corporate Action identity validates and 2027 "
                    "remains untouched."
                ),
            ),
            "code_provenance": code_provenance,
        }
    )


def _load_authority() -> tuple[Any, Any]:
    m1_40 = TurnoverControlClosureHypothesis5ReadinessStore(M1_40_ROOT)
    historical_readiness = m1_40.load_readiness()
    h4_closure = m1_40.load_closure()
    synthesis = TurnoverControlEvidenceSynthesisStore(M1_39_ROOT).load()
    ledger = ResearchHypothesisArtifactStore(M1_16_ROOT).load()
    foundation = IndependentResearchDatasetArtifactStore(M1_17_ROOT)
    qualification = foundation.load_qualification()
    binding = foundation.load_binding()
    if (
        historical_readiness.readiness_hash != M1_40_READINESS_HASH
        or historical_readiness.readiness_state != "NOT_READY"
        or h4_closure.closure_hash != M1_40_H4_CLOSURE_HASH
        or synthesis.synthesis_hash != M1_39_SYNTHESIS_HASH
        or ledger.ledger_hash != LEDGER_HASH
        or qualification.qualification_hash != CORPORATE_ACTION_QUALIFICATION_HASH
        or binding.binding_hash != CORPORATE_ACTION_BINDING_HASH
        or binding.qualification_hash != qualification.qualification_hash
        or binding.development_snapshot_hash != DEVELOPMENT_SNAPSHOT_HASH
        or binding.validation_snapshot_hash != VALIDATION_SNAPSHOT_HASH
        or qualification.development_snapshot.snapshot_hash != DEVELOPMENT_SNAPSHOT_HASH
        or qualification.validation_snapshot.snapshot_hash != VALIDATION_SNAPSHOT_HASH
        or CORPORATE_ACTION_ACCOUNTING_VERSION != 1
        or not all(
            item.accounting_expressible and item.source == "tiingo:eod:v1"
            for item in qualification.corporate_actions
        )
    ):
        raise RuntimeError("M1-41 authority or Corporate Action identity mismatch.")
    if len(ledger.hypotheses) < 5 or len(ledger.experiments) < 5:
        raise RuntimeError("M1-16 Ledger does not contain Hypothesis 5.")
    hypothesis = ledger.hypotheses[4]
    experiment = ledger.experiments[4]
    if (
        hypothesis.mechanism is not ResearchMechanism.ECONOMIC_CARRY
        or hypothesis.hypothesis_hash != HYPOTHESIS_5_HASH
        or hypothesis.status is not HypothesisStatus.PROPOSED
        or hypothesis.statement != ORIGINAL_HYPOTHESIS_STATEMENT
        or hypothesis.falsifiable_prediction != ORIGINAL_FALSIFIABLE_PREDICTION
        or ledger.future_sequence[4] is not ResearchMechanism.ECONOMIC_CARRY
        or experiment.hypothesis_hash != HYPOTHESIS_5_HASH
        or experiment.independent_variable is not ResearchMechanism.ECONOMIC_CARRY
        or not any(
            "baseline SimpleTrendFilterTargetPercent behavior remains fixed" in item
            for item in experiment.fixed_variables
        )
    ):
        raise RuntimeError("Ledger Hypothesis 5 identity differs.")
    return hypothesis, qualification


async def freeze_offline() -> dict[str, object]:
    for credential in (
        "QUANTOS_TIINGO_API_TOKEN",
        "QUANTOS_ALPHA_VANTAGE_API_KEY",
    ):
        os.environ.pop(credential, None)
    store = EconomicCarrySemanticArtifactStore(M1_41_ROOT)
    if not store.is_empty():
        raise RuntimeError("M1-41 artifacts already exist; replacement is prohibited.")
    if _year_2027_metadata_count() != 0:
        raise RuntimeError("2027 local price metadata exists; fail closed.")
    historical_before = _historical_hashes()
    metadata_before = _data_metadata()
    snapshots_before = _snapshot_count()
    hypothesis, qualification = _load_authority()
    source_hashes = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (
            ROOT / "quantos/research/economic_carry_semantic_models.py",
            ROOT / "quantos/research/economic_carry_semantic_artifacts.py",
            ROOT / "scripts/amend_economic_carry_readiness.py",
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

        specification = _specification(
            hypothesis, qualification, code_provenance=code_provenance
        )
        store.write_specification(specification)
        if store.load_specification() != specification:
            raise RuntimeError("M1-41 specification disk reload differs.")
        amendment = _amendment(specification, code_provenance=code_provenance)
        store.write_amendment(amendment)
        if store.load_amendment() != amendment:
            raise RuntimeError("M1-41 amendment disk reload differs.")

        production_after = await _counts(resources.session_factory, PRODUCTION_MODELS)
        research_after = await _counts(resources.session_factory, RESEARCH_MODELS)
        governance_after = await _counts(resources.session_factory, GOVERNANCE_MODELS)
        if (
            production_after != production_before
            or research_after != research_before
            or governance_after != governance_before
        ):
            raise RuntimeError("M1-41 database side-effect gate failed.")
    finally:
        await resources.engine.dispose()

    if (
        _historical_hashes() != historical_before
        or _data_metadata() != metadata_before
        or _snapshot_count() != snapshots_before
        or _year_2027_metadata_count() != 0
    ):
        raise RuntimeError("M1-41 historical or data-integrity gate failed.")
    specification = store.load_specification()
    amendment = store.load_amendment()
    return {
        "status": "succeeded",
        "previous_readiness_hash": M1_40_READINESS_HASH,
        "previous_readiness_state": "NOT_READY",
        "specification_hash": specification.specification_hash,
        "amendment_hash": amendment.amendment_hash,
        "new_readiness_state": amendment.new_readiness_state,
        "corporate_action_qualification_hash": (
            specification.corporate_action_qualification_hash
        ),
        "candidate_values": [],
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
