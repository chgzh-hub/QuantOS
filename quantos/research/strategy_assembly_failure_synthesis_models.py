"""Immutable M2-06 failed-cycle synthesis and new research design."""

from __future__ import annotations

import hashlib
from typing import Any, Literal, Self, TypeVar
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import GitCommitHex, Sha256Hex
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.strategy_assembly_development_failure_models import (
    StrategyAssemblyDevelopmentExposureAudit,
    StrategyAssemblyDevelopmentFailedAttempt,
    StrategyAssemblyDevelopmentRecoveryDecision,
)

SYNTHESIS_NAMESPACE = UUID("227b291c-5fde-51a2-9f55-292681222cb2")
DESIGN_NAMESPACE = UUID("8567bb4d-67a0-5243-9a30-7b65a0f336ed")

BASE_GIT_HEAD = "8840b5afb69735876a1072b67862a390c26fe6a2"
HANDOFF_HASH = "cc6cb1631309d016546d15c848bbb7e012625361b08ff6e7ab55ac9ed05fc118"
ARCHITECTURE_DECISION_HASH = (
    "3c7bda7df841a0738644166f2be33e66d3964dadebdf1f05647c83a83ff1b6b7"
)
SEMANTIC_SPECIFICATION_HASH = (
    "6495a87f912be8e8259e57b2cba81ec6ea9a41c7ff6bfa51874b656a452653bc"
)
ORIGINAL_PROTOCOL_HASH = (
    "a873246a549ffccb0703a1837acb2633ee2e3548c915044fba75a4c85a172ac0"
)
AMENDMENT_HASH = "04a5553451ba5238ca64e5112a29d3a121f604503a835bd0be84185ef9b9cac9"
EFFECTIVE_PROTOCOL_HASH = (
    "5841f7a389601933e97e5f96f76b07c65e4c190c4cf8a85b3dca8cd5e0199474"
)
M2_05_CODE_PROVENANCE_HASH = (
    "d27d01fb27cbc63b516545f86e1a2ee3459d7ef2982b451041a85f29daaf1ef9"
)
FAILED_ATTEMPT_HASH = (
    "f2f11e289cc2acded2bb1acf2c71487fc67dcfe9c3eccb7c6fb16de39e132675"
)
EXPOSURE_AUDIT_HASH = (
    "5285a3f8486be400391084155d933fa677a8a71e695444365150453fb8317bf1"
)
RECOVERY_DECISION_HASH = (
    "65fd48b1af99d35f481e5f44ca3e2383d2259a18398c2ab3051347b5ad17ffae"
)

Configuration = Literal["C0", "C1", "C2", "C3", "C4"]
ResearchState = Literal[
    "NOT_A_CANDIDATE",
    "NOT_SELECTED",
    "NOT_EVALUATED_VALIDLY",
]
EngineeringState = Literal[
    "BASELINE_REFERENCE",
    "H4_REFERENCE",
    "COMPONENT_REFERENCE",
    "ENGINEERING_REFERENCE_ONLY",
]
_ArtifactModel = TypeVar("_ArtifactModel", bound=DomainModel)


class AssemblyDatasetGovernance(DomainModel):
    period: str = Field(min_length=4)
    authoritative_state: str = Field(min_length=1)
    assembly_state: str = Field(min_length=1)
    engineering_role: str = Field(min_length=1)
    engineering_use_allowed: bool
    clean_assembly_research_allowed: Literal[False]
    holdout_relabel_allowed: Literal[False]
    m2_06_performance_access_allowed: Literal[False]


class AssemblyCandidateRegistryEntry(DomainModel):
    configuration: Configuration
    research_state: ResearchState
    engineering_state: EngineeringState
    research_supported: Literal[False]
    performance_justification_allowed: Literal[False]


class ZeroExecutionAudit(DomainModel):
    strategy_runs: Literal[0]
    backtests: Literal[0]
    metrics: Literal[0]
    replay_runs: Literal[0]
    provider_calls: Literal[0]
    snapshot_delta: Literal[0]
    approval_delta: Literal[0]
    paper_live_actions: Literal[0]
    validation_performance_accesses: Literal[0]
    future_2027_accesses: Literal[0]


def dataset_governance() -> tuple[AssemblyDatasetGovernance, ...]:
    rows = (
        (
            "2010-2017",
            "MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET",
            "ASSEMBLY_FAILED_ATTEMPT_EXPOSED_OR_UNCERTAIN",
            "ENGINEERING_ONLY_OBSERVED_DATA",
            True,
        ),
        (
            "2018-2021",
            "MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET",
            "NO_CLEAN_ASSEMBLY_VALIDATION",
            "ENGINEERING_ONLY_OBSERVED_DATA",
            True,
        ),
        (
            "2022",
            "OBSERVED / DEVELOPMENT",
            "OBSERVED_NOT_CLEAN_FOR_ASSEMBLY_SELECTION",
            "ENGINEERING_ONLY_OBSERVED_DATA",
            True,
        ),
        (
            "2023",
            "OBSERVED / VALIDATION",
            "OBSERVED_NOT_CLEAN_FOR_ASSEMBLY_SELECTION",
            "ENGINEERING_ONLY_OBSERVED_DATA",
            True,
        ),
        (
            "2024",
            "OBSERVED / OOS",
            "OBSERVED_NOT_CLEAN_FOR_ASSEMBLY_SELECTION",
            "ENGINEERING_ONLY_OBSERVED_DATA",
            True,
        ),
        (
            "2025",
            "EVALUATED / STRICT_HOLDOUT_CONSUMED",
            "CONSUMED_NOT_CLEAN_FOR_ASSEMBLY_SELECTION",
            "ENGINEERING_ONLY_OBSERVED_DATA",
            True,
        ),
        (
            "2026",
            "CONTAMINATED / PARTIALLY_EVALUATED",
            "CONTAMINATED_NOT_CLEAN_FOR_ASSEMBLY_SELECTION",
            "ENGINEERING_ONLY_OBSERVED_DATA",
            True,
        ),
        (
            "2027",
            "NOT_FETCHED / NOT_OBSERVED",
            "PROTECTED_FUTURE_STRATEGY_LEVEL_EVALUATION",
            "NOT_AVAILABLE_FOR_M2_05_ENGINEERING_REPAIR",
            False,
        ),
    )
    return tuple(
        AssemblyDatasetGovernance(
            period=period,
            authoritative_state=authoritative_state,
            assembly_state=assembly_state,
            engineering_role=engineering_role,
            engineering_use_allowed=engineering_use_allowed,
            clean_assembly_research_allowed=False,
            holdout_relabel_allowed=False,
            m2_06_performance_access_allowed=False,
        )
        for (
            period,
            authoritative_state,
            assembly_state,
            engineering_role,
            engineering_use_allowed,
        ) in rows
    )


def candidate_registry() -> tuple[AssemblyCandidateRegistryEntry, ...]:
    return (
        AssemblyCandidateRegistryEntry(
            configuration="C0",
            research_state="NOT_A_CANDIDATE",
            engineering_state="BASELINE_REFERENCE",
            research_supported=False,
            performance_justification_allowed=False,
        ),
        AssemblyCandidateRegistryEntry(
            configuration="C1",
            research_state="NOT_SELECTED",
            engineering_state="H4_REFERENCE",
            research_supported=False,
            performance_justification_allowed=False,
        ),
        AssemblyCandidateRegistryEntry(
            configuration="C2",
            research_state="NOT_EVALUATED_VALIDLY",
            engineering_state="COMPONENT_REFERENCE",
            research_supported=False,
            performance_justification_allowed=False,
        ),
        AssemblyCandidateRegistryEntry(
            configuration="C3",
            research_state="NOT_EVALUATED_VALIDLY",
            engineering_state="COMPONENT_REFERENCE",
            research_supported=False,
            performance_justification_allowed=False,
        ),
        AssemblyCandidateRegistryEntry(
            configuration="C4",
            research_state="NOT_EVALUATED_VALIDLY",
            engineering_state="ENGINEERING_REFERENCE_ONLY",
            research_supported=False,
            performance_justification_allowed=False,
        ),
    )


def engineering_only_use_can_create_research_support(
    *, engineering_only: bool, new_preregistered_evidence: bool
) -> bool:
    return not engineering_only and new_preregistered_evidence


class StrategyAssemblyDevelopmentFailureSynthesis(DomainModel):
    synthesis_version: Literal[1] = 1
    synthesis_id: UUID
    base_git_head: GitCommitHex
    m1_to_m2_handoff_hash: Sha256Hex
    architecture_decision_hash: Sha256Hex
    semantic_specification_hash: Sha256Hex
    original_protocol_hash: Sha256Hex
    amendment_hash: Sha256Hex
    effective_protocol_hash: Sha256Hex
    m2_05_code_provenance_hash: Sha256Hex
    failed_attempt_hash: Sha256Hex
    exposure_audit_hash: Sha256Hex
    recovery_decision_hash: Sha256Hex
    m2_05_state: Literal["FAILED_CLOSED"]
    m2_05_type_error_state: Literal["UNRESOLVED_ENGINEERING_DEFECT"]
    exposure_classification: Literal[
        "ASSEMBLY_DEVELOPMENT_EXPOSURE_UNCERTAIN"
    ]
    logical_observation_state: Literal["ASSEMBLY_DEVELOPMENT_ATTEMPT_EXPOSED"]
    clean_retry_state: Literal["NOT_ELIGIBLE_FOR_CLEAN_RETRY"]
    empirical_evidence_state: Literal[
        "ASSEMBLY_DEVELOPMENT_EMPIRICAL_EVIDENCE_INVALIDATED_BY_UNCERTAIN_EXPOSURE"
    ]
    current_cycle_closure: Literal[
        "M2_ASSEMBLY_DEVELOPMENT_CYCLE_1_CLOSED_WITHOUT_VALID_EMPIRICAL_SELECTION"
    ]
    empirically_selected_assembly_candidate: Literal["NONE"]
    architecture: Literal["H4_THEN_H1_THEN_H2"]
    architecture_evidence_role: Literal["ARCHITECTURE_SEMANTIC_DECISION"]
    assembled_architecture_empirically_validated: Literal[False]
    individually_replicated_mechanisms: tuple[
        Literal["H1"], Literal["H2"], Literal["H4"]
    ]
    individual_evidence_combination_rule: Literal[
        "VALIDATED_COMPONENTS_DO_NOT_IMPLY_VALIDATED_ASSEMBLY"
    ]
    research_track_state: Literal[
        "BLOCKED_PENDING_NEW_PREREGISTERED_EVIDENCE_OPPORTUNITY"
    ]
    engineering_track_state: Literal["MAY_CONTINUE_WITHOUT_PERFORMANCE_EVIDENCE"]
    datasets: tuple[AssemblyDatasetGovernance, ...] = Field(
        min_length=8, max_length=8
    )
    clean_existing_dataset_assessment: Literal[
        "NO_CLEAN_EXISTING_DATASET_AVAILABLE_FOR_NEW_ASSEMBLY_EMPIRICAL_SELECTION"
    ]
    holdout_manufacturing_prohibited: Literal[True]
    year_2027_decision: Literal[
        "DO_NOT_CONSUME_2027_TO_REPAIR_M2-05_ENGINEERING_FAILURE"
    ]
    candidate_registry: tuple[AssemblyCandidateRegistryEntry, ...] = Field(
        min_length=5, max_length=5
    )
    no_research_ranking: Literal[True]
    hidden_result_recovery: Literal["PROHIBITED_AND_NOT_PERFORMED"]
    strategy_version_provenance: Literal[
        "FAILED_DEVELOPMENT_ATTEMPT_PROVENANCE"
    ]
    strategy_version_status: Literal["TESTING"]
    zero_execution: ZeroExecutionAudit
    synthesis_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        failed: StrategyAssemblyDevelopmentFailedAttempt,
        exposure: StrategyAssemblyDevelopmentExposureAudit,
        recovery: StrategyAssemblyDevelopmentRecoveryDecision,
    ) -> StrategyAssemblyDevelopmentFailureSynthesis:
        values: dict[str, object] = {
            "base_git_head": BASE_GIT_HEAD,
            "m1_to_m2_handoff_hash": HANDOFF_HASH,
            "architecture_decision_hash": ARCHITECTURE_DECISION_HASH,
            "semantic_specification_hash": SEMANTIC_SPECIFICATION_HASH,
            "original_protocol_hash": ORIGINAL_PROTOCOL_HASH,
            "amendment_hash": AMENDMENT_HASH,
            "effective_protocol_hash": EFFECTIVE_PROTOCOL_HASH,
            "m2_05_code_provenance_hash": M2_05_CODE_PROVENANCE_HASH,
            "failed_attempt_hash": failed.failed_attempt_hash,
            "exposure_audit_hash": exposure.exposure_audit_hash,
            "recovery_decision_hash": recovery.recovery_decision_hash,
            "m2_05_state": "FAILED_CLOSED",
            "m2_05_type_error_state": "UNRESOLVED_ENGINEERING_DEFECT",
            "exposure_classification": exposure.exposure_classification,
            "logical_observation_state": exposure.logical_observation_state,
            "clean_retry_state": recovery.recovery_eligibility,
            "empirical_evidence_state": (
                "ASSEMBLY_DEVELOPMENT_EMPIRICAL_EVIDENCE_"
                "INVALIDATED_BY_UNCERTAIN_EXPOSURE"
            ),
            "current_cycle_closure": (
                "M2_ASSEMBLY_DEVELOPMENT_CYCLE_1_"
                "CLOSED_WITHOUT_VALID_EMPIRICAL_SELECTION"
            ),
            "empirically_selected_assembly_candidate": "NONE",
            "architecture": "H4_THEN_H1_THEN_H2",
            "architecture_evidence_role": "ARCHITECTURE_SEMANTIC_DECISION",
            "assembled_architecture_empirically_validated": False,
            "individually_replicated_mechanisms": ("H1", "H2", "H4"),
            "individual_evidence_combination_rule": (
                "VALIDATED_COMPONENTS_DO_NOT_IMPLY_VALIDATED_ASSEMBLY"
            ),
            "research_track_state": (
                "BLOCKED_PENDING_NEW_PREREGISTERED_EVIDENCE_OPPORTUNITY"
            ),
            "engineering_track_state": "MAY_CONTINUE_WITHOUT_PERFORMANCE_EVIDENCE",
            "datasets": dataset_governance(),
            "clean_existing_dataset_assessment": (
                "NO_CLEAN_EXISTING_DATASET_AVAILABLE_FOR_NEW_"
                "ASSEMBLY_EMPIRICAL_SELECTION"
            ),
            "holdout_manufacturing_prohibited": True,
            "year_2027_decision": (
                "DO_NOT_CONSUME_2027_TO_REPAIR_M2-05_ENGINEERING_FAILURE"
            ),
            "candidate_registry": candidate_registry(),
            "no_research_ranking": True,
            "hidden_result_recovery": "PROHIBITED_AND_NOT_PERFORMED",
            "strategy_version_provenance": (
                "FAILED_DEVELOPMENT_ATTEMPT_PROVENANCE"
            ),
            "strategy_version_status": "TESTING",
            "zero_execution": ZeroExecutionAudit(
                strategy_runs=0,
                backtests=0,
                metrics=0,
                replay_runs=0,
                provider_calls=0,
                snapshot_delta=0,
                approval_delta=0,
                paper_live_actions=0,
                validation_performance_accesses=0,
                future_2027_accesses=0,
            ),
        }
        return _finalize(cls, values, "synthesis")

    @model_validator(mode="after")
    def validate_synthesis(self) -> Self:
        if (
            self.base_git_head != BASE_GIT_HEAD
            or self.m1_to_m2_handoff_hash != HANDOFF_HASH
            or self.architecture_decision_hash != ARCHITECTURE_DECISION_HASH
            or self.semantic_specification_hash != SEMANTIC_SPECIFICATION_HASH
            or self.original_protocol_hash != ORIGINAL_PROTOCOL_HASH
            or self.amendment_hash != AMENDMENT_HASH
            or self.effective_protocol_hash != EFFECTIVE_PROTOCOL_HASH
            or self.m2_05_code_provenance_hash != M2_05_CODE_PROVENANCE_HASH
            or self.failed_attempt_hash != FAILED_ATTEMPT_HASH
            or self.exposure_audit_hash != EXPOSURE_AUDIT_HASH
            or self.recovery_decision_hash != RECOVERY_DECISION_HASH
            or self.datasets != dataset_governance()
            or self.candidate_registry != candidate_registry()
            or self.synthesis_hash != compute_synthesis_hash(self)
            or self.synthesis_id != uuid5(SYNTHESIS_NAMESPACE, self.synthesis_hash)
        ):
            raise ValueError("M2-06 failure synthesis changed.")
        return self


class StrategyAssemblyNewResearchDesign(DomainModel):
    design_version: Literal[1] = 1
    design_id: UUID
    synthesis_hash: Sha256Hex
    research_cycle_state: Literal["M2_ASSEMBLY_RESEARCH_CYCLE_1_CLOSED"]
    engineering_cycle_state: Literal["M2_ASSEMBLY_ENGINEERING_CONTINUES"]
    research_track_state: Literal[
        "BLOCKED_PENDING_NEW_PREREGISTERED_EVIDENCE_OPPORTUNITY"
    ]
    engineering_track_state: Literal[
        "REPAIR_AND_HARDEN_WITHOUT_NEW_RESEARCH_CLAIMS"
    ]
    allowed_future_research_paths: tuple[str, str, str]
    future_preregistration_requirements: tuple[str, str, str, str, str, str]
    prohibited_data_reuse: tuple[str, ...] = Field(min_length=5)
    observed_data_engineering_role: Literal["ENGINEERING_ONLY_OBSERVED_DATA"]
    engineering_use_can_create_research_support: Literal[False]
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_decision: Literal[
        "DO_NOT_CONSUME_2027_TO_REPAIR_M2-05_ENGINEERING_FAILURE"
    ]
    engineering_continuation: Literal[
        "MAY_CONTINUE_WITHOUT_VALID_ASSEMBLY_EMPIRICAL_SELECTION"
    ]
    structural_engineering_reference: Literal["C4"]
    structural_reference_state: Literal["ENGINEERING_REFERENCE_ONLY"]
    structural_reference_basis: Literal[
        "MAXIMAL_INTEGRATION_SURFACE_REFERENCE"
    ]
    structural_reference_performance_basis: Literal[False]
    covered_integration_surfaces: tuple[str, ...] = Field(min_length=6)
    repair_governance_steps: tuple[str, str, str, str, str]
    strategy_version_change_decision: Literal["DEFERRED_TO_ENGINEERING_REPAIR"]
    promotion_requirement: Literal[
        "NEW_PREREGISTERED_EMPIRICAL_RESEARCH_CYCLE_REQUIRED"
    ]
    h3_h5_allowed: Literal[False]
    parameter_tuning_allowed: Literal[False]
    architecture_reorder_allowed: Literal[False]
    research_ranking_allowed: Literal[False]
    next_engineering_objective: Literal[
        "REPAIR_AND_HARDEN_ASSEMBLY_RUNTIME_WITHOUT_GENERATING_NEW_RESEARCH_CLAIMS"
    ]
    zero_execution: ZeroExecutionAudit
    design_hash: Sha256Hex

    @classmethod
    def create(
        cls, synthesis: StrategyAssemblyDevelopmentFailureSynthesis
    ) -> StrategyAssemblyNewResearchDesign:
        values: dict[str, object] = {
            "synthesis_hash": synthesis.synthesis_hash,
            "research_cycle_state": "M2_ASSEMBLY_RESEARCH_CYCLE_1_CLOSED",
            "engineering_cycle_state": "M2_ASSEMBLY_ENGINEERING_CONTINUES",
            "research_track_state": synthesis.research_track_state,
            "engineering_track_state": (
                "REPAIR_AND_HARDEN_WITHOUT_NEW_RESEARCH_CLAIMS"
            ),
            "allowed_future_research_paths": (
                "FUTURE_NATURALLY_ACCRUED_PREREGISTERED_UNOBSERVED_DATA",
                "NEW_PREREGISTERED_UNIVERSE_OR_MARKET_WITHOUT_RESULT_BASED_SELECTION",
                "FUTURE_STRATEGY_LEVEL_HOLDOUT",
            ),
            "future_preregistration_requirements": (
                "universe",
                "source",
                "period",
                "hypothesis",
                "candidate_identity",
                "evaluation_criterion",
            ),
            "prohibited_data_reuse": (
                "2010_2017_CANNOT_BE_RELABELLED_CLEAN_DEVELOPMENT",
                "2018_2021_CANNOT_BE_RELABELLED_CLEAN_VALIDATION",
                "2024_2026_CANNOT_BE_RELABELLED_STRICT_HOLDOUT",
                "INSTRUMENT_SUBSETTING_CANNOT_CREATE_UNSEEN_STATUS",
                "FAILED_RESULT_CANNOT_DRIVE_PERIOD_BOUNDARIES",
            ),
            "observed_data_engineering_role": "ENGINEERING_ONLY_OBSERVED_DATA",
            "engineering_use_can_create_research_support": False,
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_decision": synthesis.year_2027_decision,
            "engineering_continuation": (
                "MAY_CONTINUE_WITHOUT_VALID_ASSEMBLY_EMPIRICAL_SELECTION"
            ),
            "structural_engineering_reference": "C4",
            "structural_reference_state": "ENGINEERING_REFERENCE_ONLY",
            "structural_reference_basis": "MAXIMAL_INTEGRATION_SURFACE_REFERENCE",
            "structural_reference_performance_basis": False,
            "covered_integration_surfaces": (
                "H4_STATE",
                "H1_PENDING_CONFIRMATION",
                "H2_HOLDING_AGE",
                "EXIT_LATCH",
                "LATCH_CANCELLATION",
                "FINAL_TARGET_MAPPING",
            ),
            "repair_governance_steps": (
                "CAPTURE_EXACT_EXCEPTION_MESSAGE_AND_TRACEBACK_ON_SYNTHETIC_FIXTURE",
                "ADD_FAILING_SYNTHETIC_TEST",
                "REPAIR_MINIMUM_ROOT_CAUSE",
                "DECLARE_RUNTIME_SEMANTICS_IMPACT",
                "DO_NOT_TREAT_REAL_DATA_DEBUG_AS_RESEARCH_RERUN",
            ),
            "strategy_version_change_decision": "DEFERRED_TO_ENGINEERING_REPAIR",
            "promotion_requirement": (
                "NEW_PREREGISTERED_EMPIRICAL_RESEARCH_CYCLE_REQUIRED"
            ),
            "h3_h5_allowed": False,
            "parameter_tuning_allowed": False,
            "architecture_reorder_allowed": False,
            "research_ranking_allowed": False,
            "next_engineering_objective": (
                "REPAIR_AND_HARDEN_ASSEMBLY_RUNTIME_"
                "WITHOUT_GENERATING_NEW_RESEARCH_CLAIMS"
            ),
            "zero_execution": synthesis.zero_execution,
        }
        return _finalize(cls, values, "design")

    @model_validator(mode="after")
    def validate_design(self) -> Self:
        if (
            self.allowed_future_research_paths
            != (
                "FUTURE_NATURALLY_ACCRUED_PREREGISTERED_UNOBSERVED_DATA",
                "NEW_PREREGISTERED_UNIVERSE_OR_MARKET_WITHOUT_RESULT_BASED_SELECTION",
                "FUTURE_STRATEGY_LEVEL_HOLDOUT",
            )
            or self.future_preregistration_requirements
            != (
                "universe",
                "source",
                "period",
                "hypothesis",
                "candidate_identity",
                "evaluation_criterion",
            )
            or self.design_hash != compute_design_hash(self)
            or self.design_id != uuid5(DESIGN_NAMESPACE, self.design_hash)
        ):
            raise ValueError("M2-06 new research design changed.")
        return self


def compute_synthesis_hash(
    value: StrategyAssemblyDevelopmentFailureSynthesis,
) -> str:
    return _hash(value, "synthesis")


def compute_design_hash(value: StrategyAssemblyNewResearchDesign) -> str:
    return _hash(value, "design")


def _hash(value: DomainModel, prefix: str) -> str:
    return hashlib.sha256(
        canonical_json_bytes(
            value.model_dump(mode="json", exclude={f"{prefix}_id", f"{prefix}_hash"})
        )
    ).hexdigest()


def _finalize(
    model: type[_ArtifactModel], values: dict[str, object], prefix: str
) -> _ArtifactModel:
    namespace = {"synthesis": SYNTHESIS_NAMESPACE, "design": DESIGN_NAMESPACE}[prefix]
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
