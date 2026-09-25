"""Immutable M2-02 strategy-assembly development protocol contracts."""

from __future__ import annotations

import hashlib
from typing import Any, Literal, Self, TypeAlias, cast
from uuid import UUID, uuid5

from pydantic import model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.m1_engineering_closure_models import (
    ExecutionAssumptions,
    M1ToM2Handoff,
)
from quantos.research.strategy_assembly_architecture_models import (
    StrategyAssemblyArchitectureDecision,
    StrategyAssemblySemanticSpecification,
)

PROTOCOL_NAMESPACE = UUID("0948a271-878b-58ec-8f0e-a8165c043507")
HANDOFF_HASH = "cc6cb1631309d016546d15c848bbb7e012625361b08ff6e7ab55ac9ed05fc118"
DECISION_HASH = "3c7bda7df841a0738644166f2be33e66d3964dadebdf1f05647c83a83ff1b6b7"
SPECIFICATION_HASH = "6495a87f912be8e8259e57b2cba81ec6ea9a41c7ff6bfa51874b656a452653bc"
DEVELOPMENT_SNAPSHOT_HASH = (
    "9d6fb8c1a13b7e4c8785ec3da1e75d2ec6d35dddf676020a3d2a7fcf6dba0f60"
)
VALIDATION_SNAPSHOT_HASH = (
    "1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6"
)

ConfigurationCode = Literal["C0", "C1", "C2", "C3", "C4"]
AssessmentCode = Literal["C2", "C3", "C4"]
SelectionOutcome = Literal["C2", "C3", "C4", "NONE", "ASSEMBLY_REDESIGN_REQUIRED"]
ConfigurationDefinition: TypeAlias = tuple[
    str,
    tuple[str, ...],
    Literal[2] | None,
    Literal[2] | None,
    Literal[25] | None,
]


class AssemblyConfiguration(DomainModel):
    code: ConfigurationCode
    name: str
    architecture_version: Literal["ASSEMBLY_ARCHITECTURE_V1"]
    selected_architecture: Literal["H4_THEN_H1_THEN_H2"]
    enabled_mechanisms: tuple[str, ...]
    h1_confirmation_bars: Literal[2] | None
    h2_minimum_holding_bars: Literal[2] | None
    h4_hysteresis_band_bps: Literal[25] | None
    layer_order: tuple[Literal["H4"], Literal["H1"], Literal["H2"]]
    baseline_identity: Literal["simple_trend_filter_target_percent@1.0.0"]
    execution_assumptions: ExecutionAssumptions
    configuration_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        code: ConfigurationCode,
        execution_assumptions: ExecutionAssumptions,
    ) -> AssemblyConfiguration:
        name, enabled, h1, h2, h4 = configuration_definitions()[code]
        values: dict[str, Any] = {
            "code": code,
            "name": name,
            "architecture_version": "ASSEMBLY_ARCHITECTURE_V1",
            "selected_architecture": "H4_THEN_H1_THEN_H2",
            "enabled_mechanisms": enabled,
            "h1_confirmation_bars": h1,
            "h2_minimum_holding_bars": h2,
            "h4_hysteresis_band_bps": h4,
            "layer_order": ("H4", "H1", "H2"),
            "baseline_identity": "simple_trend_filter_target_percent@1.0.0",
            "execution_assumptions": execution_assumptions,
        }
        provisional = cls.model_construct(**values, configuration_hash="0" * 64)
        return cls.model_validate(
            {**values, "configuration_hash": compute_configuration_hash(provisional)}
        )

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        expected = configuration_definitions()[self.code]
        if (
            self.name,
            self.enabled_mechanisms,
            self.h1_confirmation_bars,
            self.h2_minimum_holding_bars,
            self.h4_hysteresis_band_bps,
        ) != expected or self.configuration_hash != compute_configuration_hash(self):
            raise ValueError("Assembly configuration identity changed.")
        return self


class InteractionQuestion(DomainModel):
    question_id: Literal["Q1", "Q2", "Q3", "Q4"]
    name: str
    comparisons: tuple[str, ...]
    question: str


class ConfigurationComparison(DomainModel):
    candidate: ConfigurationCode
    comparator: ConfigurationCode


class DatasetBinding(DomainModel):
    role: Literal["ASSEMBLY_DEVELOPMENT", "FUTURE_ASSEMBLY_VALIDATION"]
    period: str
    snapshot_hash: Sha256Hex
    classification: str
    access_authorized_in_m2_02: Literal[False]


class AssemblyCandidateAssessment(DomainModel):
    configuration: AssessmentCode
    interaction_acceptable: bool


class StrategyAssemblyDevelopmentProtocol(DomainModel):
    protocol_version: Literal[1] = 1
    protocol_id: UUID
    m1_to_m2_handoff_hash: Sha256Hex
    architecture_decision_hash: Sha256Hex
    semantic_specification_hash: Sha256Hex
    selected_architecture: Literal["H4_THEN_H1_THEN_H2"]
    eligible_mechanisms: tuple[str, str, str]
    excluded_mechanisms: tuple[str, str]
    configurations: tuple[AssemblyConfiguration, ...]
    h4_anchor_rationale: tuple[str, ...]
    excluded_conceptual_combinations: tuple[str, str, str]
    interaction_questions: tuple[InteractionQuestion, ...]
    primary_diagnostics: tuple[str, ...]
    integrity_metrics: tuple[str, ...]
    integrity_anomaly_required_value: Literal[0]
    economic_metrics: tuple[str, ...]
    economic_metrics_classification: Literal["DESCRIPTIVE_ONLY"]
    interaction_safety_criterion: tuple[str, ...]
    allowed_research_claims: tuple[str, str]
    invalid_candidate_state: Literal["ASSEMBLY_CANDIDATE_INVALID"]
    selection_priority: tuple[str, ...]
    selection_rule: tuple[str, ...]
    redundancy_warnings: tuple[str, str, str, str]
    development_dataset: DatasetBinding
    validation_dataset: DatasetBinding
    instruments: tuple[Literal["SPY"], Literal["QQQ"], Literal["IWM"]]
    formal_configuration_count: Literal[5]
    future_formal_strategy_runs: Literal[15]
    future_replay_runs: Literal[15]
    future_expected_backtest_delta: Literal[30]
    future_new_benchmark_runs: Literal[0]
    comparison_matrix: tuple[ConfigurationComparison, ...]
    benchmark_policy: str
    replay_model: str
    no_grid_search_rule: Literal[True]
    no_rescue_rule: Literal[True]
    architecture_reorder_allowed: Literal[False]
    parameter_tuning_allowed: Literal[False]
    result_driven_comparators_allowed: Literal[False]
    protocol_state: Literal["ASSEMBLY_DEVELOPMENT_RESERVED"]
    strategy_runs: Literal[0]
    backtests: Literal[0]
    replay_runs: Literal[0]
    metrics_runs: Literal[0]
    provider_calls: Literal[0]
    snapshot_delta: Literal[0]
    approval_delta: Literal[0]
    paper_live_delta: Literal[0]
    future_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    future_2027_access: Literal[0]
    next_milestone: Literal["M2-03 Strategy Assembly Development Execution"]
    protocol_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        handoff: M1ToM2Handoff,
        decision: StrategyAssemblyArchitectureDecision,
        specification: StrategyAssemblySemanticSpecification,
    ) -> StrategyAssemblyDevelopmentProtocol:
        if (
            handoff.handoff_hash != HANDOFF_HASH
            or decision.decision_hash != DECISION_HASH
            or specification.specification_hash != SPECIFICATION_HASH
            or decision.selected_architecture != "H4_THEN_H1_THEN_H2"
        ):
            raise ValueError("M2-02 authority differs from M2-01.")
        values: dict[str, Any] = {
            "m1_to_m2_handoff_hash": handoff.handoff_hash,
            "architecture_decision_hash": decision.decision_hash,
            "semantic_specification_hash": specification.specification_hash,
            "selected_architecture": "H4_THEN_H1_THEN_H2",
            "eligible_mechanisms": (
                handoff.assembly_input_registry.default_active_candidates
            ),
            "excluded_mechanisms": (
                "H3 Exposure Control / INELIGIBLE_FOR_ASSEMBLY",
                "H5 Economic Carry / RESEARCH_ONLY_NOT_VALIDATED",
            ),
            "configurations": formal_configurations(handoff.execution_assumptions),
            "h4_anchor_rationale": (
                "H4 mechanism replicated in M1.",
                "H4 baseline-relative economics were positive.",
                "H4 directly addresses transition and turnover noise.",
                "Anchor status is not a best-mechanism ranking.",
            ),
            "excluded_conceptual_combinations": (
                "H1_ONLY / historical M1 authority; no duplicate formal run",
                "H2_ONLY / historical M1 authority; no duplicate formal run",
                "H1_PLUS_H2_WITHOUT_H4 / outside frozen first-round path",
            ),
            "interaction_questions": interaction_questions(),
            "primary_diagnostics": primary_diagnostics(),
            "integrity_metrics": integrity_metrics(),
            "integrity_anomaly_required_value": 0,
            "economic_metrics": economic_metrics(),
            "economic_metrics_classification": "DESCRIPTIVE_ONLY",
            "interaction_safety_criterion": (
                "state integrity anomalies equal zero",
                "baseline and feature-flag contract respected",
                "no future information",
                "no H3 or H5 dependency",
                "target derives only from final strategy state",
            ),
            "allowed_research_claims": (
                "ASSEMBLY_INTERACTION_ACCEPTABLE",
                "ASSEMBLY_INTERACTION_NOT_ACCEPTABLE",
            ),
            "invalid_candidate_state": "ASSEMBLY_CANDIDATE_INVALID",
            "selection_priority": (
                "interaction acceptable is mandatory",
                "minimal complexity",
                "preserve M1 mechanism meaning",
                "avoid redundant statefulness",
                "transition and cost burden is secondary structural evidence",
                "economic metrics are descriptive only",
            ),
            "selection_rule": (
                "acceptable C4 without redundancy warning selects C4",
                "invalid C4 with acceptable C2 and C3 requires redesign",
                "only acceptable C2 selects C2",
                "only acceptable C3 selects C3",
                "no acceptable candidate selects NONE",
            ),
            "redundancy_warnings": (
                "excessive latch dependence",
                "duplicate suppression",
                "near-duplicate H1/H4 behavior",
                "pathological holding extension",
            ),
            "development_dataset": DatasetBinding(
                role="ASSEMBLY_DEVELOPMENT",
                period="2010-2017",
                snapshot_hash=DEVELOPMENT_SNAPSHOT_HASH,
                classification="MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET",
                access_authorized_in_m2_02=False,
            ),
            "validation_dataset": DatasetBinding(
                role="FUTURE_ASSEMBLY_VALIDATION",
                period="2018-2021",
                snapshot_hash=VALIDATION_SNAPSHOT_HASH,
                classification="MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET",
                access_authorized_in_m2_02=False,
            ),
            "instruments": ("SPY", "QQQ", "IWM"),
            "formal_configuration_count": 5,
            "future_formal_strategy_runs": 15,
            "future_replay_runs": 15,
            "future_expected_backtest_delta": 30,
            "future_new_benchmark_runs": 0,
            "comparison_matrix": comparison_matrix(),
            "benchmark_policy": (
                "No new Benchmark runs; compare interaction to baseline and H4 anchor."
            ),
            "replay_model": "15 formal Strategy runs plus 15 deterministic replays.",
            "no_grid_search_rule": True,
            "no_rescue_rule": True,
            "architecture_reorder_allowed": False,
            "parameter_tuning_allowed": False,
            "result_driven_comparators_allowed": False,
            "protocol_state": "ASSEMBLY_DEVELOPMENT_RESERVED",
            "strategy_runs": 0,
            "backtests": 0,
            "replay_runs": 0,
            "metrics_runs": 0,
            "provider_calls": 0,
            "snapshot_delta": 0,
            "approval_delta": 0,
            "paper_live_delta": 0,
            "future_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "future_2027_access": 0,
            "next_milestone": "M2-03 Strategy Assembly Development Execution",
        }
        return _finalize(values)

    @model_validator(mode="after")
    def validate_protocol(self) -> Self:
        if (
            self.m1_to_m2_handoff_hash != HANDOFF_HASH
            or self.architecture_decision_hash != DECISION_HASH
            or self.semantic_specification_hash != SPECIFICATION_HASH
            or self.selected_architecture != "H4_THEN_H1_THEN_H2"
            or tuple(item.code for item in self.configurations)
            != ("C0", "C1", "C2", "C3", "C4")
            or self.interaction_questions != interaction_questions()
            or self.comparison_matrix != comparison_matrix()
            or self.protocol_hash != compute_protocol_hash(self)
            or self.protocol_id != uuid5(PROTOCOL_NAMESPACE, self.protocol_hash)
        ):
            raise ValueError("Strategy assembly development protocol changed.")
        return self


def configuration_definitions() -> dict[ConfigurationCode, ConfigurationDefinition]:
    return {
        "C0": ("BASELINE", (), None, None, None),
        "C1": ("H4_ONLY", ("H4",), None, None, 25),
        "C2": ("H4_PLUS_H1", ("H4", "H1"), 2, None, 25),
        "C3": ("H4_PLUS_H2", ("H4", "H2"), None, 2, 25),
        "C4": ("H4_PLUS_H1_PLUS_H2", ("H4", "H1", "H2"), 2, 2, 25),
    }


def formal_configurations(
    assumptions: ExecutionAssumptions,
) -> tuple[AssemblyConfiguration, ...]:
    return tuple(
        AssemblyConfiguration.create(code, assumptions)
        for code in configuration_definitions()
    )


def interaction_questions() -> tuple[InteractionQuestion, ...]:
    return (
        InteractionQuestion(
            question_id="Q1",
            name="H1 incremental interaction",
            comparisons=("C2_vs_C1",),
            question="Does H1 reduce transition noise without state inconsistency?",
        ),
        InteractionQuestion(
            question_id="Q2",
            name="H2 incremental interaction",
            comparisons=("C3_vs_C1",),
            question="Does H2 reduce exit churn without changing entry?",
        ),
        InteractionQuestion(
            question_id="Q3",
            name="Combined interaction",
            comparisons=("C4_vs_C1",),
            question="Is the complete state machine stable and anomaly-free?",
        ),
        InteractionQuestion(
            question_id="Q4",
            name="Non-additivity",
            comparisons=("C4_vs_C2", "C4_vs_C3"),
            question="Does C4 show non-additive interaction effects?",
        ),
    )


def primary_diagnostics() -> tuple[str, ...]:
    return (
        "raw transition count",
        "H4 transition count",
        "H1 confirmed transition count",
        "H2 blocked exit count",
        "latched exit count",
        "cancelled latched exit count",
        "final strategy transition count",
        "average holding duration",
        "time invested",
        "turnover",
        "execution cost",
    )


def integrity_metrics() -> tuple[str, ...]:
    return (
        "impossible transition count",
        "stale latch count",
        "invalid holding-age transition count",
        "duplicate transition request count",
        "target/state desync count",
        "state reset anomaly count",
    )


def economic_metrics() -> tuple[str, ...]:
    return (
        "total return",
        "CAGR",
        "max drawdown",
        "annualized volatility",
        "Sharpe",
        "ending equity",
        "dividend income",
    )


def comparison_matrix() -> tuple[ConfigurationComparison, ...]:
    pairs = (
        ("C1", "C0"),
        ("C2", "C1"),
        ("C3", "C1"),
        ("C4", "C1"),
        ("C4", "C2"),
        ("C4", "C3"),
    )
    return tuple(
        ConfigurationComparison(
            candidate=cast(ConfigurationCode, candidate),
            comparator=cast(ConfigurationCode, comparator),
        )
        for candidate, comparator in pairs
    )


def select_next_stage_candidate(
    assessments: tuple[AssemblyCandidateAssessment, ...],
    *,
    c4_redundancy_warning: bool,
) -> SelectionOutcome:
    by_code = {item.configuration: item.interaction_acceptable for item in assessments}
    if set(by_code) != {"C2", "C3", "C4"} or len(assessments) != 3:
        raise ValueError("Selection requires exactly C2, C3, and C4 assessments.")
    if by_code["C4"]:
        return "ASSEMBLY_REDESIGN_REQUIRED" if c4_redundancy_warning else "C4"
    if by_code["C2"] and by_code["C3"]:
        return "ASSEMBLY_REDESIGN_REQUIRED"
    if by_code["C2"]:
        return "C2"
    if by_code["C3"]:
        return "C3"
    return "NONE"


def compute_configuration_hash(value: AssemblyConfiguration) -> str:
    payload = value.model_dump(mode="json", exclude={"configuration_hash"})
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


def compute_protocol_hash(value: StrategyAssemblyDevelopmentProtocol) -> str:
    payload = value.model_dump(mode="json", exclude={"protocol_id", "protocol_hash"})
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


def _finalize(values: dict[str, object]) -> StrategyAssemblyDevelopmentProtocol:
    provisional_values: dict[str, Any] = {
        **values,
        "protocol_id": UUID(int=0),
        "protocol_hash": "0" * 64,
    }
    provisional = StrategyAssemblyDevelopmentProtocol.model_construct(
        **provisional_values
    )
    value_hash = compute_protocol_hash(provisional)
    return StrategyAssemblyDevelopmentProtocol.model_validate(
        {
            **values,
            "protocol_id": uuid5(PROTOCOL_NAMESPACE, value_hash),
            "protocol_hash": value_hash,
        }
    )
