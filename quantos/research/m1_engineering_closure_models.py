"""Immutable M1-48 engineering closure and M2 handoff contracts."""

from __future__ import annotations

import hashlib
from typing import Any, Literal, Self, TypeVar
from uuid import UUID, uuid5

from pydantic import model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.m1_program_closure_models import (
    ACCOUNTING_MODEL,
    ANTI_COMBINATION_RULE,
    BASELINE_IDENTITY,
    EXECUTION_COST_HASH,
    LEDGER_HASH,
    DatasetGovernanceRecord,
    HypothesisAuthorityRecord,
    InvalidatedAttemptRecord,
    M1ResearchProgramClosure,
    M1ResearchProgramSynthesis,
    authority_records,
    dataset_governance_matrix,
    invalidated_attempt_registry,
)

HANDOFF_VERSION: Literal[1] = 1
ENGINEERING_CLOSURE_VERSION: Literal[1] = 1
HANDOFF_NAMESPACE = UUID("b92384b2-5667-5bca-8834-f364253df926")
ENGINEERING_CLOSURE_NAMESPACE = UUID("804d36b0-71e2-5d2a-859c-75bcc0434bb9")

PROGRAM_SYNTHESIS_HASH = (
    "741b831e347086e1b8103ccec7a483d092117838e70a59e6bc41cd8280974f5c"
)
PROGRAM_CLOSURE_HASH = (
    "a169c87c02b58f7856a4e28f764ea931c7d2193eec6201e69200d6856049dca9"
)
M2_OBJECTIVE = (
    "ASSEMBLE_AND_CHARACTERIZE_INTERACTIONS_AMONG_REPLICATED_"
    "MECHANISMS_WITHOUT_OVERFITTING"
)

_ArtifactModel = TypeVar("_ArtifactModel", bound=DomainModel)


class TypeDebtRepairRecord(DomainModel):
    path: str
    original_file_hash: Sha256Hex
    repaired_file_hash: Sha256Hex
    issue_count: int
    repair_summary: str
    repair_classification: Literal["NON_BEHAVIORAL_ENGINEERING_REPAIR"]
    behavioral_logic_changed: Literal[False]


class ExecutionAssumptions(DomainModel):
    execution: Literal["NEXT_BAR_CLOSE"]
    sizing: Literal["TARGET_PERCENT v1"]
    commission: Literal["0.001 proportional"]
    slippage: Literal["5 bps adverse"]
    cost_hash: Sha256Hex
    adjustment: Literal["NONE"]
    corporate_action_accounting: Literal["corporate_action_accounting_v1"]
    constraints: tuple[
        Literal["long-only"],
        Literal["cash-only"],
        Literal["no leverage"],
        Literal["no short"],
    ]
    changes_require_new_protocol: Literal[True]


class M2AssemblyInputRegistry(DomainModel):
    default_active_candidates: tuple[str, str, str]
    excluded: tuple[Literal["H3 Exposure Control"], ...]
    research_only_reference: tuple[Literal["H5 Economic Carry"], ...]
    automatic_full_combination_allowed: Literal[False]
    broad_combination_grid_search_allowed: Literal[False]
    assembly_design_required: Literal[True]


class M1ToM2Handoff(DomainModel):
    handoff_version: Literal[1] = HANDOFF_VERSION
    handoff_id: UUID
    program_synthesis_hash: Sha256Hex
    program_closure_hash: Sha256Hex
    research_ledger_hash: Sha256Hex
    h1_h5_final_registry: tuple[
        HypothesisAuthorityRecord,
        HypothesisAuthorityRecord,
        HypothesisAuthorityRecord,
        HypothesisAuthorityRecord,
        HypothesisAuthorityRecord,
    ]
    assembly_input_registry: M2AssemblyInputRegistry
    original_baseline: Literal["simple_trend_filter_target_percent@1.0.0"]
    execution_assumptions: ExecutionAssumptions
    dataset_governance: tuple[DatasetGovernanceRecord, ...]
    invalidated_h5_attempts: tuple[InvalidatedAttemptRecord, ...]
    anti_combination_rule: Literal[
        "validated(H1)+validated(H2)+validated(H4)!=validated(H1+H2+H4)"
    ]
    interaction_dimensions: tuple[str, str, str, str, str, str, str]
    no_grid_search_principle: Literal[True]
    future_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    future_2027_classification: Literal[
        "SCARCE_FUTURE_STRATEGY_LEVEL_HOLDOUT_CANDIDATE"
    ]
    future_2027_automatic_next_test_set: Literal[False]
    aspirational_target: Literal["15_PERCENT_ANNUALIZED_RETURN = ASPIRATIONAL_ONLY"]
    m2_research_objective: Literal[
        "ASSEMBLE_AND_CHARACTERIZE_INTERACTIONS_AMONG_REPLICATED_"
        "MECHANISMS_WITHOUT_OVERFITTING"
    ]
    m2_start_permissions: tuple[str, str, str]
    m2_prohibitions: tuple[str, ...]
    next_milestone: Literal[
        "M2-01 Strategy Assembly Architecture & Interaction Semantics"
    ]
    handoff_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        synthesis: M1ResearchProgramSynthesis,
        closure: M1ResearchProgramClosure,
    ) -> M1ToM2Handoff:
        if (
            synthesis.synthesis_hash != PROGRAM_SYNTHESIS_HASH
            or closure.closure_hash != PROGRAM_CLOSURE_HASH
            or closure.synthesis_hash != synthesis.synthesis_hash
            or closure.m1_program_state != "M1_RESEARCH_PROGRAM_COMPLETE"
            or closure.active_m1_hypotheses != 0
        ):
            raise ValueError("M1 authority is not eligible for M2 handoff.")
        values: dict[str, object] = {
            "program_synthesis_hash": synthesis.synthesis_hash,
            "program_closure_hash": closure.closure_hash,
            "research_ledger_hash": LEDGER_HASH,
            "h1_h5_final_registry": authority_records(),
            "assembly_input_registry": assembly_input_registry(),
            "original_baseline": BASELINE_IDENTITY,
            "execution_assumptions": execution_assumptions(),
            "dataset_governance": dataset_governance_matrix(),
            "invalidated_h5_attempts": invalidated_attempt_registry(),
            "anti_combination_rule": ANTI_COMBINATION_RULE,
            "interaction_dimensions": (
                "mechanism interaction",
                "state transition ordering",
                "conflicting delays",
                "turnover interaction",
                "cost interaction",
                "exposure effect",
                "risk effect",
            ),
            "no_grid_search_principle": True,
            "future_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "future_2027_classification": (
                "SCARCE_FUTURE_STRATEGY_LEVEL_HOLDOUT_CANDIDATE"
            ),
            "future_2027_automatic_next_test_set": False,
            "aspirational_target": (
                "15_PERCENT_ANNUALIZED_RETURN = ASPIRATIONAL_ONLY"
            ),
            "m2_research_objective": M2_OBJECTIVE,
            "m2_start_permissions": (
                "assembly design",
                "interaction analysis",
                "engineering verification",
            ),
            "m2_prohibitions": (
                "claim assembled combination is validated",
                "automatic H1+H2+H4 full combination",
                "broad combination grid search",
                "use H3 as an assembly input",
                "use H5 as a default assembly dimension",
                "call observed data globally unseen or strict holdout",
                "consume 2027 without separate preregistration",
                "use 15 percent as selection, approval, or rescue objective",
                "Strategy Approval",
                "PAPER authorization",
                "LIVE authorization",
            ),
            "next_milestone": (
                "M2-01 Strategy Assembly Architecture & Interaction Semantics"
            ),
        }
        return _finalize(cls, values, "handoff")

    @model_validator(mode="after")
    def validate_handoff(self) -> Self:
        expected_hash = compute_handoff_hash(self)
        if (
            self.program_synthesis_hash != PROGRAM_SYNTHESIS_HASH
            or self.program_closure_hash != PROGRAM_CLOSURE_HASH
            or self.research_ledger_hash != LEDGER_HASH
            or self.h1_h5_final_registry != authority_records()
            or self.assembly_input_registry != assembly_input_registry()
            or self.execution_assumptions != execution_assumptions()
            or self.dataset_governance != dataset_governance_matrix()
            or self.invalidated_h5_attempts != invalidated_attempt_registry()
            or self.handoff_hash != expected_hash
            or self.handoff_id != uuid5(HANDOFF_NAMESPACE, expected_hash)
        ):
            raise ValueError("M1-to-M2 handoff changed.")
        return self


class M1EngineeringClosure(DomainModel):
    closure_version: Literal[1] = ENGINEERING_CLOSURE_VERSION
    closure_id: UUID
    research_program_closure_hash: Sha256Hex
    historical_type_debt_before: Literal["24 issues / 5 scripts"]
    type_debt_resolution: tuple[
        TypeDebtRepairRecord,
        TypeDebtRepairRecord,
        TypeDebtRepairRecord,
        TypeDebtRepairRecord,
        TypeDebtRepairRecord,
    ]
    final_ruff_state: Literal["PASS"]
    final_mypy_state: Literal["PASS"]
    final_pytest_state: Literal["PASS"]
    git_diff_check_state: Literal["PASS"]
    secret_scan_state: Literal["PASS"]
    env_safety_state: Literal["PASS"]
    tracked_research_artifacts_state: Literal["NONE"]
    postgresql_state: Literal["HEALTHY"]
    redis_state: Literal["HEALTHY"]
    alembic_state: Literal["CONSISTENT"]
    strategy_runs: Literal[0]
    benchmark_runs: Literal[0]
    backtest_delta: Literal[0]
    metrics_delta: Literal[0]
    replay_runs: Literal[0]
    accounting_research_runs: Literal[0]
    provider_calls: Literal[0]
    snapshot_delta: Literal[0]
    strategy_version_delta: Literal[0]
    approval_delta: Literal[0]
    paper_live_delta: Literal[0]
    future_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    future_2027_access: Literal[0]
    m2_handoff_hash: Sha256Hex
    active_m1_hypotheses: Literal[0]
    all_h1_h5_closed: Literal[True]
    research_state: Literal["M1_RESEARCH_PROGRAM_COMPLETE"]
    engineering_state: Literal["M1_ENGINEERING_COMPLETE"]
    overall_state: Literal["M1_COMPLETE"]
    handoff_state: Literal["READY_FOR_M2_STRATEGY_ASSEMBLY"]
    m1_reopen_policy: Literal[
        "ONLY_CORRECTNESS_REPRODUCIBILITY_SECURITY_OR_DATA_INTEGRITY_DEFECT"
    ]
    closure_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        handoff: M1ToM2Handoff,
        repairs: tuple[
            TypeDebtRepairRecord,
            TypeDebtRepairRecord,
            TypeDebtRepairRecord,
            TypeDebtRepairRecord,
            TypeDebtRepairRecord,
        ],
    ) -> M1EngineeringClosure:
        if sum(item.issue_count for item in repairs) != 24 or any(
            item.behavioral_logic_changed for item in repairs
        ):
            raise ValueError("Type-debt repair audit is incomplete or behavioral.")
        values: dict[str, object] = {
            "research_program_closure_hash": PROGRAM_CLOSURE_HASH,
            "historical_type_debt_before": "24 issues / 5 scripts",
            "type_debt_resolution": repairs,
            "final_ruff_state": "PASS",
            "final_mypy_state": "PASS",
            "final_pytest_state": "PASS",
            "git_diff_check_state": "PASS",
            "secret_scan_state": "PASS",
            "env_safety_state": "PASS",
            "tracked_research_artifacts_state": "NONE",
            "postgresql_state": "HEALTHY",
            "redis_state": "HEALTHY",
            "alembic_state": "CONSISTENT",
            "strategy_runs": 0,
            "benchmark_runs": 0,
            "backtest_delta": 0,
            "metrics_delta": 0,
            "replay_runs": 0,
            "accounting_research_runs": 0,
            "provider_calls": 0,
            "snapshot_delta": 0,
            "strategy_version_delta": 0,
            "approval_delta": 0,
            "paper_live_delta": 0,
            "future_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "future_2027_access": 0,
            "m2_handoff_hash": handoff.handoff_hash,
            "active_m1_hypotheses": 0,
            "all_h1_h5_closed": True,
            "research_state": "M1_RESEARCH_PROGRAM_COMPLETE",
            "engineering_state": "M1_ENGINEERING_COMPLETE",
            "overall_state": "M1_COMPLETE",
            "handoff_state": "READY_FOR_M2_STRATEGY_ASSEMBLY",
            "m1_reopen_policy": (
                "ONLY_CORRECTNESS_REPRODUCIBILITY_SECURITY_OR_DATA_INTEGRITY_DEFECT"
            ),
        }
        return _finalize(cls, values, "closure")

    @model_validator(mode="after")
    def validate_closure(self) -> Self:
        expected_hash = compute_engineering_closure_hash(self)
        if (
            self.research_program_closure_hash != PROGRAM_CLOSURE_HASH
            or sum(item.issue_count for item in self.type_debt_resolution) != 24
            or any(item.behavioral_logic_changed for item in self.type_debt_resolution)
            or self.closure_hash != expected_hash
            or self.closure_id != uuid5(ENGINEERING_CLOSURE_NAMESPACE, expected_hash)
        ):
            raise ValueError("M1 engineering closure changed.")
        return self


def assembly_input_registry() -> M2AssemblyInputRegistry:
    return M2AssemblyInputRegistry(
        default_active_candidates=(
            "H1 Signal Persistence / confirmation_bars=2",
            "H2 Holding Constraint / minimum_holding_bars=2",
            "H4 Turnover Control / turnover_hysteresis_band_bps=25",
        ),
        excluded=("H3 Exposure Control",),
        research_only_reference=("H5 Economic Carry",),
        automatic_full_combination_allowed=False,
        broad_combination_grid_search_allowed=False,
        assembly_design_required=True,
    )


def execution_assumptions() -> ExecutionAssumptions:
    return ExecutionAssumptions(
        execution="NEXT_BAR_CLOSE",
        sizing="TARGET_PERCENT v1",
        commission="0.001 proportional",
        slippage="5 bps adverse",
        cost_hash=EXECUTION_COST_HASH,
        adjustment="NONE",
        corporate_action_accounting=ACCOUNTING_MODEL,
        constraints=("long-only", "cash-only", "no leverage", "no short"),
        changes_require_new_protocol=True,
    )


def compute_handoff_hash(value: M1ToM2Handoff) -> str:
    return _hash(value, "handoff")


def compute_engineering_closure_hash(value: M1EngineeringClosure) -> str:
    return _hash(value, "closure")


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
        "handoff": HANDOFF_NAMESPACE,
        "closure": ENGINEERING_CLOSURE_NAMESPACE,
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
