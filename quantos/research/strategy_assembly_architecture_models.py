"""Immutable M2-01 strategy-assembly architecture contracts."""

from __future__ import annotations

import hashlib
from typing import Any, Literal, Self, TypeVar
from uuid import UUID, uuid5

from pydantic import model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.exceptions import ResearchProtocolError
from quantos.research.m1_engineering_closure_models import M1ToM2Handoff
from quantos.research.m1_program_closure_models import DatasetGovernanceRecord

DECISION_VERSION: Literal[1] = 1
SPECIFICATION_VERSION: Literal[1] = 1
DECISION_NAMESPACE = UUID("3012d45e-d09e-578b-8296-1d61db9f9453")
SPECIFICATION_NAMESPACE = UUID("c86b54b5-6a42-50cb-8764-7627a6c2108e")
M1_TO_M2_HANDOFF_HASH = (
    "cc6cb1631309d016546d15c848bbb7e012625361b08ff6e7ab55ac9ed05fc118"
)
BASELINE_IDENTITY = "simple_trend_filter_target_percent@1.0.0"
SELECTED_ARCHITECTURE = "H4_THEN_H1_THEN_H2"

MechanismCode = Literal["H1", "H2", "H4"]
ArchitectureCode = Literal["A", "B", "C"]
_ArtifactModel = TypeVar("_ArtifactModel", bound=DomainModel)


class ArchitectureAlternative(DomainModel):
    code: ArchitectureCode
    name: str
    layer_order: tuple[str, ...]
    semantic_pros: tuple[str, ...]
    semantic_cons: tuple[str, ...]
    conflict_analysis: str
    preserves_validated_meaning: bool
    deterministic_state_semantics: bool
    conflict_free_state_ownership: bool
    avoids_duplicated_filters: bool
    minimal_architectural_complexity: bool
    no_information_leakage: bool

    @property
    def qualifies(self) -> bool:
        return all(
            (
                self.preserves_validated_meaning,
                self.deterministic_state_semantics,
                self.conflict_free_state_ownership,
                self.avoids_duplicated_filters,
                self.minimal_architectural_complexity,
                self.no_information_leakage,
            )
        )


class StateOwnershipRecord(DomainModel):
    owner: Literal["H4", "H1", "H2", "ASSEMBLY"]
    states: tuple[str, ...]
    forbidden_reads_or_writes: tuple[str, ...]


class InteractionRisk(DomainModel):
    risk_id: str
    description: str
    required_control: str


class InteractionInvariant(DomainModel):
    invariant_id: str
    statement: str


class AssemblyFeatureFlagContract(DomainModel):
    independently_switchable: tuple[MechanismCode, MechanismCode, MechanismCode]
    fixed_h1_confirmation_bars: Literal[2]
    fixed_h2_minimum_holding_bars: Literal[2]
    fixed_h4_hysteresis_band_bps: Literal[25]
    arbitrary_experiment_combinations_authorized: Literal[False]
    preregistration_required: Literal[True]


class StrategyAssemblyArchitectureDecision(DomainModel):
    decision_version: Literal[1] = DECISION_VERSION
    decision_id: UUID
    alternatives: tuple[
        ArchitectureAlternative,
        ArchitectureAlternative,
        ArchitectureAlternative,
    ]
    semantic_selection_criteria: tuple[str, str, str, str, str, str]
    performance_selection_inputs: tuple[()] = ()
    selected_architecture: Literal["H4_THEN_H1_THEN_H2"]
    selection_rationale: tuple[str, ...]
    no_performance_selection_statement: Literal[
        "ARCHITECTURE_SELECTED_WITHOUT_RETURN_SHARPE_TURNOVER_COST_"
        "ENTITLEMENT_OR_BENCHMARK_INPUT"
    ]
    decision_hash: Sha256Hex

    @classmethod
    def create(cls) -> StrategyAssemblyArchitectureDecision:
        alternatives = architecture_alternatives()
        selected = select_architecture(alternatives)
        values: dict[str, object] = {
            "alternatives": alternatives,
            "semantic_selection_criteria": semantic_selection_criteria(),
            "performance_selection_inputs": (),
            "selected_architecture": selected,
            "selection_rationale": (
                "H4 alone owns price-distance hysteresis and emits one regime request.",
                "H1 confirms the H4 request instead of independently voting.",
                "H2 gates confirmed exits only and never changes entry semantics.",
                "Each mutable state has one owner and no portfolio quantity input.",
                (
                    "The order is deterministic, minimal, and uses visible "
                    "information only."
                ),
            ),
            "no_performance_selection_statement": (
                "ARCHITECTURE_SELECTED_WITHOUT_RETURN_SHARPE_TURNOVER_COST_"
                "ENTITLEMENT_OR_BENCHMARK_INPUT"
            ),
        }
        return _finalize(cls, values, "decision")

    @model_validator(mode="after")
    def validate_decision(self) -> Self:
        expected_hash = compute_decision_hash(self)
        if (
            self.alternatives != architecture_alternatives()
            or self.semantic_selection_criteria != semantic_selection_criteria()
            or self.performance_selection_inputs
            or self.selected_architecture != select_architecture(self.alternatives)
            or self.decision_hash != expected_hash
            or self.decision_id != uuid5(DECISION_NAMESPACE, expected_hash)
        ):
            raise ValueError("Strategy assembly architecture decision changed.")
        return self


class StrategyAssemblySemanticSpecification(DomainModel):
    specification_version: Literal[1] = SPECIFICATION_VERSION
    specification_id: UUID
    m1_to_m2_handoff_hash: Sha256Hex
    architecture_decision_hash: Sha256Hex
    eligible_mechanisms: tuple[str, str, str]
    excluded_mechanisms: tuple[str, str]
    baseline: Literal["simple_trend_filter_target_percent@1.0.0"]
    raw_regime_rule: Literal["close>SMA5=>RAW_ON;close<=SMA5=>RAW_OFF"]
    selected_architecture: Literal["H4_THEN_H1_THEN_H2"]
    layer_order: tuple[str, str, str, str, str, str, str, str]
    state_ownership: tuple[
        StateOwnershipRecord,
        StateOwnershipRecord,
        StateOwnershipRecord,
        StateOwnershipRecord,
    ]
    h4_semantics: tuple[str, ...]
    h1_semantics: tuple[str, ...]
    h2_semantics: tuple[str, ...]
    latch_behavior: str
    cancellation_behavior: str
    entry_semantics: str
    exit_semantics: str
    warmup_semantics: tuple[str, ...]
    equality_semantics: tuple[str, str, str, str]
    target_mapping: tuple[
        Literal["FINAL_ON=>TARGET_PERCENT_1"], Literal["FINAL_OFF=>TARGET_PERCENT_0"]
    ]
    invariants: tuple[InteractionInvariant, ...]
    interaction_risks: tuple[InteractionRisk, ...]
    feature_flag_contract: AssemblyFeatureFlagContract
    maximum_conceptual_assembly_space: tuple[str, str, str, str, str, str, str, str]
    final_experiment_set_frozen: Literal[False]
    no_grid_search_rule: Literal[True]
    parameter_tuning_allowed: Literal[False]
    automatic_order_permutation_allowed: Literal[False]
    dataset_governance: tuple[DatasetGovernanceRecord, ...]
    performance_access: Literal[0]
    strategy_runs: Literal[0]
    backtests: Literal[0]
    replay_runs: Literal[0]
    metrics_runs: Literal[0]
    provider_calls: Literal[0]
    snapshot_delta: Literal[0]
    approval_delta: Literal[0]
    production_side_effects: Literal[0]
    future_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    future_2027_policy: Literal["SCARCE_FUTURE_STRATEGY_LEVEL_HOLDOUT_CANDIDATE"]
    next_milestone: Literal[
        "M2-02 Strategy Assembly Experiment Design & Preregistration"
    ]
    specification_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        handoff: M1ToM2Handoff,
        decision: StrategyAssemblyArchitectureDecision,
    ) -> StrategyAssemblySemanticSpecification:
        if (
            handoff.handoff_hash != M1_TO_M2_HANDOFF_HASH
            or decision.selected_architecture != SELECTED_ARCHITECTURE
        ):
            raise ValueError("M2-01 authority or semantic decision differs.")
        values: dict[str, object] = {
            "m1_to_m2_handoff_hash": handoff.handoff_hash,
            "architecture_decision_hash": decision.decision_hash,
            "eligible_mechanisms": (
                handoff.assembly_input_registry.default_active_candidates
            ),
            "excluded_mechanisms": (
                "H3 Exposure Control / INELIGIBLE_FOR_ASSEMBLY",
                "H5 Economic Carry / RESEARCH_ONLY_NOT_VALIDATED",
            ),
            "baseline": BASELINE_IDENTITY,
            "raw_regime_rule": "close>SMA5=>RAW_ON;close<=SMA5=>RAW_OFF",
            "selected_architecture": decision.selected_architecture,
            "layer_order": (
                "MARKET_BARS",
                "RAW_SMA5_REGIME",
                "H4_PRICE_DISTANCE_HYSTERESIS",
                "H1_SIGNAL_PERSISTENCE",
                "H2_HOLDING_ELIGIBILITY",
                "FINAL_STRATEGY_STATE",
                "TARGET_PERCENT",
                "EXECUTION",
            ),
            "state_ownership": state_ownership(),
            "h4_semantics": (
                "OFF becomes ON only when close is strictly above SMA5*(1+25/10000).",
                "ON becomes OFF when close is at or below SMA5*(1-25/10000).",
                "H4 reads only visible close, visible SMA5, and previous H4 regime.",
            ),
            "h1_semantics": (
                "H1 consumes the H4 regime request, never raw close or SMA5.",
                "A changed candidate must repeat on two consecutive valid bars.",
                "Candidate changes reset the pending state and count to one.",
                "Candidate equal to final state clears pending confirmation.",
            ),
            "h2_semantics": (
                "H2 gates only confirmed ON-to-OFF requests.",
                "Entry state bar is holding age one.",
                "Eligibility uses holding age entering the evaluation bar.",
                "An ON state that remains after evaluation increments age by one.",
            ),
            "latch_behavior": (
                "A confirmed exit blocked only by H2 is latched until eligible."
            ),
            "cancellation_behavior": (
                "A renewed H4 ON candidate pauses stale-exit execution while H1 "
                "confirms it; confirmed ON cancels the latch."
            ),
            "entry_semantics": (
                "OFF-to-ON requires H4 then H1; H2 never delays entry."
            ),
            "exit_semantics": (
                "ON-to-OFF requires H4 OFF, H1 confirmation, and H2 eligibility."
            ),
            "warmup_semantics": (
                "No layer state advances while visible SMA5 is unavailable.",
                "Warmup emits no target.",
                "The first valid bar initializes raw, H4, and final state from raw.",
                "Initialization is not counted as a transition.",
            ),
            "equality_semantics": (
                "Raw close equal to SMA5 is OFF.",
                "H4 upper equality keeps OFF.",
                "H4 lower equality changes ON to OFF.",
                (
                    "H1 counts identical consecutive candidates; "
                    "H2 reads confirmed requests."
                ),
            ),
            "target_mapping": (
                "FINAL_ON=>TARGET_PERCENT_1",
                "FINAL_OFF=>TARGET_PERCENT_0",
            ),
            "invariants": interaction_invariants(),
            "interaction_risks": interaction_risks(),
            "feature_flag_contract": feature_flag_contract(),
            "maximum_conceptual_assembly_space": (
                "BASELINE",
                "H1",
                "H2",
                "H4",
                "H1+H2",
                "H1+H4",
                "H2+H4",
                "H1+H2+H4",
            ),
            "final_experiment_set_frozen": False,
            "no_grid_search_rule": True,
            "parameter_tuning_allowed": False,
            "automatic_order_permutation_allowed": False,
            "dataset_governance": handoff.dataset_governance,
            "performance_access": 0,
            "strategy_runs": 0,
            "backtests": 0,
            "replay_runs": 0,
            "metrics_runs": 0,
            "provider_calls": 0,
            "snapshot_delta": 0,
            "approval_delta": 0,
            "production_side_effects": 0,
            "future_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "future_2027_policy": ("SCARCE_FUTURE_STRATEGY_LEVEL_HOLDOUT_CANDIDATE"),
            "next_milestone": (
                "M2-02 Strategy Assembly Experiment Design & Preregistration"
            ),
        }
        return _finalize(cls, values, "specification")

    @model_validator(mode="after")
    def validate_specification(self) -> Self:
        expected_hash = compute_specification_hash(self)
        if (
            self.m1_to_m2_handoff_hash != M1_TO_M2_HANDOFF_HASH
            or self.selected_architecture != SELECTED_ARCHITECTURE
            or self.state_ownership != state_ownership()
            or self.invariants != interaction_invariants()
            or self.interaction_risks != interaction_risks()
            or self.feature_flag_contract != feature_flag_contract()
            or self.performance_access != 0
            or self.specification_hash != expected_hash
            or self.specification_id != uuid5(SPECIFICATION_NAMESPACE, expected_hash)
        ):
            raise ValueError("Strategy assembly semantic specification changed.")
        return self


def require_eligible_mechanisms(mechanisms: tuple[str, ...]) -> None:
    allowed = {"H1", "H2", "H4"}
    rejected = tuple(item for item in mechanisms if item not in allowed)
    if rejected:
        raise ResearchProtocolError("Assembly registry rejected an excluded mechanism.")


def semantic_selection_criteria() -> tuple[str, str, str, str, str, str]:
    return (
        "preservation of each mechanism's validated meaning",
        "deterministic state semantics",
        "absence of conflicting ownership",
        "avoidance of duplicated filters",
        "minimal architectural complexity",
        "no information leakage",
    )


def architecture_alternatives() -> tuple[
    ArchitectureAlternative,
    ArchitectureAlternative,
    ArchitectureAlternative,
]:
    return (
        ArchitectureAlternative(
            code="A",
            name="H4_THEN_H1_THEN_H2",
            layer_order=("H4", "H1", "H2"),
            semantic_pros=(
                "H4 filters price-distance noise before persistence confirmation.",
                "H1 confirms one upstream request and H2 gates exits only.",
            ),
            semantic_cons=("Sequential exit gates may extend time in market.",),
            conflict_analysis="Distinct state ownership and one directed request path.",
            preserves_validated_meaning=True,
            deterministic_state_semantics=True,
            conflict_free_state_ownership=True,
            avoids_duplicated_filters=True,
            minimal_architectural_complexity=True,
            no_information_leakage=True,
        ),
        ArchitectureAlternative(
            code="B",
            name="H1_THEN_H4_THEN_H2",
            layer_order=("H1", "H4", "H2"),
            semantic_pros=("Deterministic sequential ordering is possible.",),
            semantic_cons=(
                "H1 would consume raw price regime instead of H4 requests.",
                "H4 could overwrite an already-confirmed persistence transition.",
            ),
            conflict_analysis="Changes H1 input meaning and duplicates suppression.",
            preserves_validated_meaning=False,
            deterministic_state_semantics=True,
            conflict_free_state_ownership=True,
            avoids_duplicated_filters=False,
            minimal_architectural_complexity=False,
            no_information_leakage=True,
        ),
        ArchitectureAlternative(
            code="C",
            name="PARALLEL_H1_H4_VOTING",
            layer_order=("H1||H4", "VOTE", "H2"),
            semantic_pros=("Both mechanism outputs remain observable.",),
            semantic_cons=(
                "Voting adds a new unvalidated mechanism.",
                "ON/OFF disagreement needs arbitrary conflict resolution.",
            ),
            conflict_analysis="Parallel filters compete for final-regime ownership.",
            preserves_validated_meaning=False,
            deterministic_state_semantics=False,
            conflict_free_state_ownership=False,
            avoids_duplicated_filters=False,
            minimal_architectural_complexity=False,
            no_information_leakage=True,
        ),
    )


def select_architecture(
    alternatives: tuple[
        ArchitectureAlternative,
        ArchitectureAlternative,
        ArchitectureAlternative,
    ],
) -> str:
    qualifying = tuple(item.name for item in alternatives if item.qualifies)
    if len(qualifying) != 1:
        raise ResearchProtocolError(
            "Semantic architecture selection requires exactly one qualifying option."
        )
    return qualifying[0]


def state_ownership() -> tuple[
    StateOwnershipRecord,
    StateOwnershipRecord,
    StateOwnershipRecord,
    StateOwnershipRecord,
]:
    return (
        StateOwnershipRecord(
            owner="H4",
            states=("hysteresis_regime",),
            forbidden_reads_or_writes=(
                "H1 confirmation counter",
                "H2 holding age",
                "PnL",
                "cost",
                "dividends",
            ),
        ),
        StateOwnershipRecord(
            owner="H1",
            states=("persistence_pending_state", "persistence_count"),
            forbidden_reads_or_writes=(
                "raw close/SMA5",
                "holding age",
                "position quantity",
            ),
        ),
        StateOwnershipRecord(
            owner="H2",
            states=("holding_age", "latched_exit_request"),
            forbidden_reads_or_writes=("H4 thresholds", "H1 confirmation count"),
        ),
        StateOwnershipRecord(
            owner="ASSEMBLY",
            states=("final_strategy_state",),
            forbidden_reads_or_writes=("portfolio position quantity",),
        ),
    )


def interaction_risks() -> tuple[InteractionRisk, ...]:
    rows = (
        ("R01", "H4/H1 duplicate transition suppression", "directed H4-to-H1 requests"),
        ("R02", "H1/H2 delayed exit stacking", "explicit exit-gate ordering"),
        ("R03", "stale latched exit", "confirmed-ON latch cancellation"),
        ("R04", "holding clock off-by-one", "entry bar equals age one"),
        ("R05", "initial-state divergence", "raw-regime initialization"),
        ("R06", "equality divergence", "explicit equality contract"),
        ("R07", "state reset after exit", "clear H1 and H2 transient state"),
        ("R08", "state reset after re-entry", "new holding age starts at one"),
        ("R09", "warmup contamination", "no state or target before visible SMA5"),
        (
            "R10",
            "target/execution state desync",
            "target derives only from final state",
        ),
        ("R11", "transition count inflation", "one assembly-owned transition path"),
        (
            "R12",
            "excessive implicit time-in-market increase",
            "future interaction audit",
        ),
    )
    return tuple(
        InteractionRisk(risk_id=key, description=description, required_control=control)
        for key, description, control in rows
    )


def interaction_invariants() -> tuple[InteractionInvariant, ...]:
    rows = (
        ("I01", "After initialization final state is only ON or OFF."),
        ("I02", "OFF-to-ON is never restricted by H2."),
        ("I03", "ON-to-OFF satisfies every enabled exit gate."),
        ("I04", "H2 cannot create an entry."),
        ("I05", "H1 and H4 cannot change portfolio position quantity."),
        ("I06", "No layer reads future information."),
        ("I07", "A renewed confirmed ON cancels a stale exit."),
        ("I08", "Target is strictly derived from final state."),
    )
    return tuple(
        InteractionInvariant(invariant_id=key, statement=statement)
        for key, statement in rows
    )


def feature_flag_contract() -> AssemblyFeatureFlagContract:
    return AssemblyFeatureFlagContract(
        independently_switchable=("H1", "H2", "H4"),
        fixed_h1_confirmation_bars=2,
        fixed_h2_minimum_holding_bars=2,
        fixed_h4_hysteresis_band_bps=25,
        arbitrary_experiment_combinations_authorized=False,
        preregistration_required=True,
    )


def compute_decision_hash(value: StrategyAssemblyArchitectureDecision) -> str:
    return _hash(value, "decision")


def compute_specification_hash(value: StrategyAssemblySemanticSpecification) -> str:
    return _hash(value, "specification")


def _hash(value: DomainModel, prefix: str) -> str:
    return hashlib.sha256(
        canonical_json_bytes(
            value.model_dump(mode="json", exclude={f"{prefix}_id", f"{prefix}_hash"})
        )
    ).hexdigest()


def _finalize(
    model: type[_ArtifactModel], values: dict[str, object], prefix: str
) -> _ArtifactModel:
    namespace = {
        "decision": DECISION_NAMESPACE,
        "specification": SPECIFICATION_NAMESPACE,
    }[prefix]
    provisional_values: dict[str, Any] = {
        **values,
        f"{prefix}_id": UUID(int=0),
        f"{prefix}_hash": "0" * 64,
    }
    provisional = model.model_construct(**provisional_values)
    value_hash = _hash(provisional, prefix)
    return model.model_validate(
        {
            **values,
            f"{prefix}_id": uuid5(namespace, value_hash),
            f"{prefix}_hash": value_hash,
        }
    )
