"""Immutable M1-47 research-program synthesis and closure contracts."""

from __future__ import annotations

import hashlib
from typing import Any, Literal, Self, TypeVar
from uuid import UUID, uuid5

from pydantic import model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.data.snapshot.hashing import canonical_json_bytes

SYNTHESIS_VERSION: Literal[1] = 1
CLOSURE_VERSION: Literal[1] = 1
SYNTHESIS_NAMESPACE = UUID("b226015d-c99b-58fe-9012-e22a892a78ec")
CLOSURE_NAMESPACE = UUID("60d10d55-8080-5529-bf6a-1b0292c3e727")

LEDGER_HASH = "5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb"
BASELINE_IDENTITY: Literal["simple_trend_filter_target_percent@1.0.0"] = (
    "simple_trend_filter_target_percent@1.0.0"
)
EXECUTION_COST_HASH = "62610d477ccd0d90910d7a69837a8f4c1257a252685900814f417d9e7a8cd133"
ACCOUNTING_MODEL: Literal["corporate_action_accounting_v1"] = (
    "corporate_action_accounting_v1"
)
ANTI_COMBINATION_RULE = "validated(H1)+validated(H2)+validated(H4)!=validated(H1+H2+H4)"

EvidenceClass = Literal[
    "REPLICATED_ACROSS_DEVELOPMENT_AND_HYPOTHESIS_SPECIFIC_VALIDATION",
    "DEVELOPMENT_SUPPORTED_ONLY",
    "DEVELOPMENT_EVIDENCE_INSUFFICIENT_FOR_VALIDATION",
    "VALIDATION_INVALIDATED",
    "UNSUPPORTED",
]
AssemblyStatus = Literal[
    "ELIGIBLE_FOR_ASSEMBLY_CONSIDERATION",
    "INELIGIBLE_FOR_ASSEMBLY",
    "RESEARCH_ONLY_NOT_VALIDATED",
]
HypothesisCode = Literal["H1", "H2", "H3", "H4", "H5"]
HashOrNotApplicable = Sha256Hex | Literal["NOT_APPLICABLE"]
_ArtifactModel = TypeVar("_ArtifactModel", bound=DomainModel)


class EvidenceTaxonomyEntry(DomainModel):
    evidence_class: EvidenceClass
    definition: str


class HypothesisAuthorityRecord(DomainModel):
    hypothesis: HypothesisCode
    name: str
    hypothesis_hash: Sha256Hex
    semantic_specification_hash: HashOrNotApplicable
    development_protocol_hash: Sha256Hex
    development_evaluation_hash: Sha256Hex
    validation_protocol_hash: HashOrNotApplicable
    validation_evaluation_hash: HashOrNotApplicable
    synthesis_hash: HashOrNotApplicable
    closure_hash: Sha256Hex
    final_research_state: str
    frozen_candidate: str
    development_evidence: str
    validation_evidence: str
    validation_classification: str
    primary_evidence_class: EvidenceClass
    additional_evidence_classes: tuple[EvidenceClass, ...]
    assembly_status: AssemblyStatus
    future_holdout_decision: str


class EconomicEvidenceRecord(DomainModel):
    hypothesis: HypothesisCode
    economic_evidence_state: str
    benchmark_context: str
    risk_context: str
    cost_context: str


class DatasetGovernanceRecord(DomainModel):
    period: str
    role: str
    current_state: str
    observed_by: tuple[str, ...]


class InvalidatedAttemptRecord(DomainModel):
    hypothesis: Literal["H5"]
    failed_attempt_hash: Sha256Hex
    exposure_audit_hash: Sha256Hex
    recovery_decision_hash: Sha256Hex
    exposure_classification: Literal["RESULT_BEARING_VALIDATION_EXPOSURE_OCCURRED"]
    research_conclusion: Literal["NONE"]
    clean_retry_allowed: Literal[False]


class M2InputRegistry(DomainModel):
    eligible_mechanisms: tuple[str, str, str]
    ineligible_mechanisms: tuple[Literal["H3 Exposure Control"], ...]
    research_only_mechanisms: tuple[Literal["H5 Economic Carry"], ...]
    original_baseline: Literal["simple_trend_filter_target_percent@1.0.0"]
    execution_cost_hash: Sha256Hex
    accounting_model: Literal["corporate_action_accounting_v1"]
    dataset_contamination_registry_required: Literal[True]
    future_holdout_restrictions_required: Literal[True]
    assembly_protocol_required_before_combination: Literal[True]


class M1ResearchProgramSynthesis(DomainModel):
    synthesis_version: Literal[1] = SYNTHESIS_VERSION
    synthesis_id: UUID
    ledger_hash: Sha256Hex
    hypotheses: tuple[
        HypothesisAuthorityRecord,
        HypothesisAuthorityRecord,
        HypothesisAuthorityRecord,
        HypothesisAuthorityRecord,
        HypothesisAuthorityRecord,
    ]
    evidence_taxonomy: tuple[
        EvidenceTaxonomyEntry,
        EvidenceTaxonomyEntry,
        EvidenceTaxonomyEntry,
        EvidenceTaxonomyEntry,
        EvidenceTaxonomyEntry,
    ]
    economic_evidence_matrix: tuple[
        EconomicEvidenceRecord,
        EconomicEvidenceRecord,
        EconomicEvidenceRecord,
        EconomicEvidenceRecord,
        EconomicEvidenceRecord,
    ]
    dataset_governance_matrix: tuple[DatasetGovernanceRecord, ...]
    invalidated_attempt_registry: tuple[InvalidatedAttemptRecord, ...]
    m2_input_registry: M2InputRegistry
    aspirational_target_classification: Literal["ASPIRATIONAL_RESEARCH_TARGET"]
    anti_combination_rule: Literal[
        "validated(H1)+validated(H2)+validated(H4)!=validated(H1+H2+H4)"
    ]
    additive_evidence_assumption_allowed: Literal[False]
    holdout_scarcity_principle: Literal["SCARCE_RESEARCH_RESOURCE"]
    future_2027_policy: Literal[
        "PRESERVE_2027_FOR_FUTURE_PREREGISTERED_STRATEGY_LEVEL_EVALUATION"
    ]
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    active_m1_hypotheses: Literal[0]
    strategy_runs: Literal[0]
    benchmark_runs: Literal[0]
    backtests: Literal[0]
    replay_runs: Literal[0]
    accounting_runs: Literal[0]
    metrics_runs: Literal[0]
    provider_calls: Literal[0]
    snapshot_delta: Literal[0]
    strategy_version_delta: Literal[0]
    approval_delta: Literal[0]
    production_side_effects: Literal[0]
    synthesis_hash: Sha256Hex

    @classmethod
    def create(cls) -> M1ResearchProgramSynthesis:
        values: dict[str, object] = {
            "ledger_hash": LEDGER_HASH,
            "hypotheses": authority_records(),
            "evidence_taxonomy": evidence_taxonomy(),
            "economic_evidence_matrix": economic_evidence_matrix(),
            "dataset_governance_matrix": dataset_governance_matrix(),
            "invalidated_attempt_registry": invalidated_attempt_registry(),
            "m2_input_registry": m2_input_registry(),
            "aspirational_target_classification": "ASPIRATIONAL_RESEARCH_TARGET",
            "anti_combination_rule": ANTI_COMBINATION_RULE,
            "additive_evidence_assumption_allowed": False,
            "holdout_scarcity_principle": "SCARCE_RESEARCH_RESOURCE",
            "future_2027_policy": (
                "PRESERVE_2027_FOR_FUTURE_PREREGISTERED_STRATEGY_LEVEL_EVALUATION"
            ),
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "active_m1_hypotheses": 0,
            "strategy_runs": 0,
            "benchmark_runs": 0,
            "backtests": 0,
            "replay_runs": 0,
            "accounting_runs": 0,
            "metrics_runs": 0,
            "provider_calls": 0,
            "snapshot_delta": 0,
            "strategy_version_delta": 0,
            "approval_delta": 0,
            "production_side_effects": 0,
        }
        return _finalize(cls, values, "synthesis")

    @model_validator(mode="after")
    def validate_synthesis(self) -> Self:
        expected_hash = compute_synthesis_hash(self)
        if (
            self.ledger_hash != LEDGER_HASH
            or self.hypotheses != authority_records()
            or self.evidence_taxonomy != evidence_taxonomy()
            or self.economic_evidence_matrix != economic_evidence_matrix()
            or self.dataset_governance_matrix != dataset_governance_matrix()
            or self.invalidated_attempt_registry != invalidated_attempt_registry()
            or self.m2_input_registry != m2_input_registry()
            or self.synthesis_hash != expected_hash
            or self.synthesis_id != uuid5(SYNTHESIS_NAMESPACE, expected_hash)
        ):
            raise ValueError("M1 research-program synthesis changed.")
        return self


class M1ResearchProgramClosure(DomainModel):
    closure_version: Literal[1] = CLOSURE_VERSION
    closure_id: UUID
    synthesis_hash: Sha256Hex
    h1_final_state: Literal["MECHANISM_REPLICATED_STRICT_HOLDOUT_DEFERRED"]
    h2_final_state: Literal["MECHANISM_REPLICATED_FUTURE_HOLDOUT_DEFERRED"]
    h3_final_state: Literal[
        "DEVELOPMENT_TRADEOFF_NOT_SUPPORTED_NO_VALIDATION_CANDIDATE"
    ]
    h4_final_state: Literal["MECHANISM_REPLICATED_FUTURE_HOLDOUT_DEFERRED"]
    h5_final_state: Literal[
        "DEVELOPMENT_SUPPORTED_VALIDATION_EXPOSED_AND_INVALIDATED_"
        "FUTURE_HOLDOUT_PROTECTED"
    ]
    active_m1_hypotheses: Literal[0]
    assembly_eligible_mechanisms: tuple[str, str, str]
    ineligible_mechanisms: tuple[Literal["H3 Exposure Control"], ...]
    research_only_mechanisms: tuple[Literal["H5 Economic Carry"], ...]
    unresolved_engineering_debt: Literal["PRE_EXISTING_TYPE_DEBT"]
    historical_type_issue_count: Literal[24]
    historical_type_script_count: Literal[5]
    future_holdout_policy: Literal[
        "PRESERVE_2027_FOR_FUTURE_PREREGISTERED_STRATEGY_LEVEL_EVALUATION"
    ]
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    m1_program_state: Literal["M1_RESEARCH_PROGRAM_COMPLETE"]
    m2_handoff_status: Literal["READY_FOR_M1_FINAL_ENGINEERING_CLOSURE_AND_M2_HANDOFF"]
    strategy_approval: Literal[False]
    paper_authorization: Literal[False]
    live_authorization: Literal[False]
    closure_hash: Sha256Hex

    @classmethod
    def create(cls, synthesis: M1ResearchProgramSynthesis) -> M1ResearchProgramClosure:
        values: dict[str, object] = {
            "synthesis_hash": synthesis.synthesis_hash,
            "h1_final_state": "MECHANISM_REPLICATED_STRICT_HOLDOUT_DEFERRED",
            "h2_final_state": "MECHANISM_REPLICATED_FUTURE_HOLDOUT_DEFERRED",
            "h3_final_state": (
                "DEVELOPMENT_TRADEOFF_NOT_SUPPORTED_NO_VALIDATION_CANDIDATE"
            ),
            "h4_final_state": "MECHANISM_REPLICATED_FUTURE_HOLDOUT_DEFERRED",
            "h5_final_state": (
                "DEVELOPMENT_SUPPORTED_VALIDATION_EXPOSED_AND_"
                "INVALIDATED_FUTURE_HOLDOUT_PROTECTED"
            ),
            "active_m1_hypotheses": 0,
            "assembly_eligible_mechanisms": (
                "H1 Signal Persistence / confirmation_bars=2",
                "H2 Holding Constraint / minimum_holding_bars=2",
                "H4 Turnover Control / turnover_hysteresis_band_bps=25",
            ),
            "ineligible_mechanisms": ("H3 Exposure Control",),
            "research_only_mechanisms": ("H5 Economic Carry",),
            "unresolved_engineering_debt": "PRE_EXISTING_TYPE_DEBT",
            "historical_type_issue_count": 24,
            "historical_type_script_count": 5,
            "future_holdout_policy": (
                "PRESERVE_2027_FOR_FUTURE_PREREGISTERED_STRATEGY_LEVEL_EVALUATION"
            ),
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "m1_program_state": "M1_RESEARCH_PROGRAM_COMPLETE",
            "m2_handoff_status": (
                "READY_FOR_M1_FINAL_ENGINEERING_CLOSURE_AND_M2_HANDOFF"
            ),
            "strategy_approval": False,
            "paper_authorization": False,
            "live_authorization": False,
        }
        return _finalize(cls, values, "closure")

    @model_validator(mode="after")
    def validate_closure(self) -> Self:
        expected_hash = compute_closure_hash(self)
        if (
            self.assembly_eligible_mechanisms != m2_input_registry().eligible_mechanisms
            or self.active_m1_hypotheses != 0
            or self.closure_hash != expected_hash
            or self.closure_id != uuid5(CLOSURE_NAMESPACE, expected_hash)
        ):
            raise ValueError("M1 research-program closure changed.")
        return self


def authority_records() -> tuple[
    HypothesisAuthorityRecord,
    HypothesisAuthorityRecord,
    HypothesisAuthorityRecord,
    HypothesisAuthorityRecord,
    HypothesisAuthorityRecord,
]:
    return (
        HypothesisAuthorityRecord(
            hypothesis="H1",
            name="Signal Persistence",
            hypothesis_hash="d8bdae09453636f7db2a84232dd44e3fb6406b29ed0983dc1562493e36814b90",
            semantic_specification_hash="NOT_APPLICABLE",
            development_protocol_hash="9923c1b60d79ac9cbc5c0156e31d7e9b29719b856f8de003cc71e0bb09337ccf",
            development_evaluation_hash="49dfc6fdf3a7b08f9b17088e479beb7e0cc9518a43cc8258828567a8cdc433bf",
            validation_protocol_hash="b3700c3bdca58bde91332107190190a733014652682a5a7c449cfc2c33fe671b",
            validation_evaluation_hash="04fe8945ed598d6db52f2f7171528f7036c39a2c3d2100ac8ec7b7a72a450b6d",
            synthesis_hash="7835b9c13f707e327cc133ba3c7ad1b74532452b291fd448b2a03cfbf3549590",
            closure_hash="afcd33caa749a12ae711af83b68294f02efd78ed039d885608ece580c35c1717",
            final_research_state="MECHANISM_REPLICATED_STRICT_HOLDOUT_DEFERRED",
            frozen_candidate="confirmation_bars=2",
            development_evidence="OBSERVED_FOR_SIGNAL_PERSISTENCE_DEVELOPMENT;3_OF_3_SUPPORTED",
            validation_evidence="OBSERVED_FOR_SIGNAL_PERSISTENCE_VALIDATION;3_OF_3_SUPPORTED",
            validation_classification="HYPOTHESIS_SPECIFIC_VALIDATION",
            primary_evidence_class=(
                "REPLICATED_ACROSS_DEVELOPMENT_AND_HYPOTHESIS_SPECIFIC_VALIDATION"
            ),
            additional_evidence_classes=(),
            assembly_status="ELIGIBLE_FOR_ASSEMBLY_CONSIDERATION",
            future_holdout_decision="DEFER_STRICT_HOLDOUT_PREREGISTRATION",
        ),
        HypothesisAuthorityRecord(
            hypothesis="H2",
            name="Holding Constraint",
            hypothesis_hash="a383114b7db79f2c4bcb95066665b9437087da8f11b23386bf4afedcc784c6a2",
            semantic_specification_hash="NOT_APPLICABLE",
            development_protocol_hash="cbb8f1a69b15548154e1d8f73cf6300ca0a52eb252fe5ebfc4a7f6c7e0c29b3e",
            development_evaluation_hash="c5723fe9dd70671e4e2fd05978054c38ef36755cc811fe5ce096d17117593bd0",
            validation_protocol_hash="12476a1528d0f31822873c6bcbba7766d697f93064f348da47478c9c5a9efc7e",
            validation_evaluation_hash="0677b74a5599d7b6644c9907eea7f9687cb177a58b6b0a471733ff64510ebe48",
            synthesis_hash="76e933107a8fce23e72769fc5c3028f2b1ebee1bf9ab9115e52fd059becff043",
            closure_hash="88686b9e90b33952afc0b349fb77ba22b946d3482dc315bfde4db68db931d52e",
            final_research_state="MECHANISM_REPLICATED_FUTURE_HOLDOUT_DEFERRED",
            frozen_candidate="minimum_holding_bars=2",
            development_evidence="OBSERVED_FOR_HOLDING_CONSTRAINT_DEVELOPMENT;3_OF_3_SUPPORTED",
            validation_evidence="OBSERVED_FOR_HOLDING_CONSTRAINT_VALIDATION;3_OF_3_SUPPORTED",
            validation_classification="HYPOTHESIS_SPECIFIC_VALIDATION",
            primary_evidence_class=(
                "REPLICATED_ACROSS_DEVELOPMENT_AND_HYPOTHESIS_SPECIFIC_VALIDATION"
            ),
            additional_evidence_classes=(),
            assembly_status="ELIGIBLE_FOR_ASSEMBLY_CONSIDERATION",
            future_holdout_decision=("DEFER_FUTURE_STRICT_HOLDOUT_PREREGISTRATION"),
        ),
        HypothesisAuthorityRecord(
            hypothesis="H3",
            name="Exposure Control",
            hypothesis_hash="1a9a9fdee69fad4b484184c3c1568588c425128b9a663b355d85d422d7c99085",
            semantic_specification_hash="8dd885e4b9042b10fe75a0ffc4d1e8ab0ba45f32b061414222a43f02f5ace62a",
            development_protocol_hash="9de9e7a593abf671cdfeca68b2db35290273c16d194464a482e1aa05b11336df",
            development_evaluation_hash="89fb167ac7afe3ecde5fdf486c4265a1a4c048a72306d478b6cf57bfa505820d",
            validation_protocol_hash="NOT_APPLICABLE",
            validation_evaluation_hash="NOT_APPLICABLE",
            synthesis_hash="NOT_APPLICABLE",
            closure_hash="2df91cd8a4708d52b0633a1e241f3c3b160b15cb76848827c1eedc694b4c9b97",
            final_research_state=(
                "DEVELOPMENT_TRADEOFF_NOT_SUPPORTED_NO_VALIDATION_CANDIDATE"
            ),
            frozen_candidate="NONE",
            development_evidence="OBSERVED_FOR_EXPOSURE_CONTROL_DEVELOPMENT;NO_CANDIDATE_SELECTED",
            validation_evidence="NOT_EXECUTED_FOR_EXPOSURE_CONTROL",
            validation_classification="NOT_APPLICABLE",
            primary_evidence_class=("DEVELOPMENT_EVIDENCE_INSUFFICIENT_FOR_VALIDATION"),
            additional_evidence_classes=(),
            assembly_status="INELIGIBLE_FOR_ASSEMBLY",
            future_holdout_decision="NOT_APPLICABLE",
        ),
        HypothesisAuthorityRecord(
            hypothesis="H4",
            name="Turnover Control",
            hypothesis_hash="a63b046fbf587a0a9f2aa6fbd9214397a2e869b863306bc80017a7a4c06c92e8",
            semantic_specification_hash="128c0e40988fcb88c0a7e25654ac29d2538d868aa01a9bbb3794aaed8aa49cc1",
            development_protocol_hash="b7813f6549d535e7e3f13dde778fda9694999ceb29286eee0d789c1815b8dd9b",
            development_evaluation_hash="bb268dd473fe35816dbe6dc50f65e18505ffc75053004f9bc07545b417844166",
            validation_protocol_hash="0b96383df8ee4e613d059ef3daa7a6f1c6757d27b3b19c48cf923f14a58e01c4",
            validation_evaluation_hash="db52fb23a54f3231bf900b55e86d489b9e5e87b04d0fdc5a11c4a07f5b9baeeb",
            synthesis_hash="85c5b4ef36c46483f99fed83b30a909dec51d586f5744300aa92c39bac9988ad",
            closure_hash="ca59c2fbbbe1d769b2814eef4f71cc3fc46add68fc30d0170715ae11cd7239c1",
            final_research_state="MECHANISM_REPLICATED_FUTURE_HOLDOUT_DEFERRED",
            frozen_candidate="turnover_hysteresis_band_bps=25",
            development_evidence="SUPPORTED;3_OF_3_SUPPORTED",
            validation_evidence="MECHANISM_CONFIRMED;3_OF_3_SUPPORTED",
            validation_classification="HYPOTHESIS_SPECIFIC_VALIDATION",
            primary_evidence_class=(
                "REPLICATED_ACROSS_DEVELOPMENT_AND_HYPOTHESIS_SPECIFIC_VALIDATION"
            ),
            additional_evidence_classes=(),
            assembly_status="ELIGIBLE_FOR_ASSEMBLY_CONSIDERATION",
            future_holdout_decision=("DEFER_FUTURE_STRICT_HOLDOUT_PREREGISTRATION"),
        ),
        HypothesisAuthorityRecord(
            hypothesis="H5",
            name="Economic Carry",
            hypothesis_hash="5d0c3dfb7037f001ee7279428bb102716467b168f8cf087a4bfbc93d01791749",
            semantic_specification_hash="ad7618d5c806e42e92e9f6f160ee1c25d6766ef73d56c9d3dc743afab2e92882",
            development_protocol_hash="3aea90eb7eb5f50f72be645ecf9947980a1e7f54fa6c560b89ceb628e9720b7d",
            development_evaluation_hash="f18313504943694a7b71fd2ed4ee04f1748a66be02e6bf7c307a0cab40b65958",
            validation_protocol_hash="359e8cff56269deb6027215c7bb4312c2c152cca77fd0665868fe1ae087a68c0",
            validation_evaluation_hash="NOT_APPLICABLE",
            synthesis_hash="1cac8b42ed0bc1614610c0539b5725b7b8ec81edd57f955271a6a949fc231b47",
            closure_hash="7a164759adc4995b758160cbb58934aced297058d435c7ca20d9a40f0c50d371",
            final_research_state=(
                "DEVELOPMENT_SUPPORTED_VALIDATION_EXPOSED_AND_"
                "INVALIDATED_FUTURE_HOLDOUT_PROTECTED"
            ),
            frozen_candidate="exit_continuity_grace_bars=1",
            development_evidence="SUPPORTED_ON_DEVELOPMENT_DATA;3_OF_3_SUPPORTED",
            validation_evidence=(
                "VALIDATION_ATTEMPT_INVALIDATED_BY_ENGINEERING_FAILURE_"
                "AFTER_RESULT_BEARING_EXPOSURE;CONCLUSION_NONE"
            ),
            validation_classification=(
                "VALIDATION_ATTEMPT_INVALIDATED_BY_ENGINEERING_FAILURE_"
                "AFTER_RESULT_BEARING_EXPOSURE"
            ),
            primary_evidence_class="DEVELOPMENT_SUPPORTED_ONLY",
            additional_evidence_classes=("VALIDATION_INVALIDATED",),
            assembly_status="RESEARCH_ONLY_NOT_VALIDATED",
            future_holdout_decision="DO_NOT_USE_FUTURE_2027_TO_RESCUE_H5",
        ),
    )


def evidence_taxonomy() -> tuple[
    EvidenceTaxonomyEntry,
    EvidenceTaxonomyEntry,
    EvidenceTaxonomyEntry,
    EvidenceTaxonomyEntry,
    EvidenceTaxonomyEntry,
]:
    return (
        EvidenceTaxonomyEntry(
            evidence_class=(
                "REPLICATED_ACROSS_DEVELOPMENT_AND_HYPOTHESIS_SPECIFIC_VALIDATION"
            ),
            definition="Valid Development plus valid hypothesis-specific Validation.",
        ),
        EvidenceTaxonomyEntry(
            evidence_class="DEVELOPMENT_SUPPORTED_ONLY",
            definition=(
                "Valid Development support without legal Validation confirmation."
            ),
        ),
        EvidenceTaxonomyEntry(
            evidence_class="DEVELOPMENT_EVIDENCE_INSUFFICIENT_FOR_VALIDATION",
            definition="No Development candidate qualified for Validation.",
        ),
        EvidenceTaxonomyEntry(
            evidence_class="VALIDATION_INVALIDATED",
            definition="Validation was attempted but cannot yield a legal conclusion.",
        ),
        EvidenceTaxonomyEntry(
            evidence_class="UNSUPPORTED",
            definition="Reserved for explicit ordinary falsification or non-support.",
        ),
    )


def economic_evidence_matrix() -> tuple[
    EconomicEvidenceRecord,
    EconomicEvidenceRecord,
    EconomicEvidenceRecord,
    EconomicEvidenceRecord,
    EconomicEvidenceRecord,
]:
    return (
        EconomicEvidenceRecord(
            hypothesis="H1",
            economic_evidence_state="ECONOMICALLY_MIXED",
            benchmark_context="DESCRIPTIVE_ONLY",
            risk_context="MIXED_DIRECTIONAL_EVIDENCE",
            cost_context="TRANSACTION_COST_EVIDENCE_RECORDED",
        ),
        EconomicEvidenceRecord(
            hypothesis="H2",
            economic_evidence_state="ECONOMICALLY_MIXED",
            benchmark_context="DESCRIPTIVE_ONLY",
            risk_context="MIXED_DIRECTIONAL_EVIDENCE",
            cost_context="TRANSACTION_COST_BURDEN_RECORDED",
        ),
        EconomicEvidenceRecord(
            hypothesis="H3",
            economic_evidence_state=(
                "OPPORTUNITY_COST_SUPPORTED_RISK_PRESERVATION_INSUFFICIENT"
            ),
            benchmark_context="FULLY_INVESTED_BENCHMARK_RISK_BOUNDARIES",
            risk_context="RISK_PRESERVATION_CRITERION_NOT_MET",
            cost_context="DESCRIPTIVE_NOT_FORMAL_TRADEOFF_PASS_CONDITION",
        ),
        EconomicEvidenceRecord(
            hypothesis="H4",
            economic_evidence_state=(
                "ECONOMICALLY_POSITIVE_VS_BASELINE_BUT_BENCHMARK_LAGGING"
            ),
            benchmark_context=(
                "FULLY_INVESTED_BENCHMARK_RETURN_HIGHER_ON_ALL_SIX_COMPARISONS"
            ),
            risk_context="NOT_A_MECHANISM_CRITERION",
            cost_context="TURNOVER_AND_EXECUTION_COST_STRICTLY_REDUCED",
        ),
        EconomicEvidenceRecord(
            hypothesis="H5",
            economic_evidence_state="DESCRIPTIVE_ONLY",
            benchmark_context="NO_NEW_FORMAL_BENCHMARK_RUNS",
            risk_context="NOT_A_MECHANISM_CRITERION",
            cost_context="DESCRIPTIVE_ONLY",
        ),
    )


def dataset_governance_matrix() -> tuple[DatasetGovernanceRecord, ...]:
    return (
        DatasetGovernanceRecord(
            period="2010-2017",
            role="DEVELOPMENT",
            current_state="MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET",
            observed_by=("H1", "H2", "H3", "H4", "H5 Development"),
        ),
        DatasetGovernanceRecord(
            period="2018-2021",
            role="VALIDATION",
            current_state="MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET",
            observed_by=(
                "H1 valid Validation",
                "H2 valid Validation",
                "H4 valid Validation",
                "H5_FAILED_ATTEMPT_EXPOSED",
                "H3 NOT_EXECUTED",
            ),
        ),
        DatasetGovernanceRecord(
            period="2022",
            role="DEVELOPMENT",
            current_state="OBSERVED / DEVELOPMENT",
            observed_by=("M1-10 development evidence",),
        ),
        DatasetGovernanceRecord(
            period="2023",
            role="VALIDATION",
            current_state="OBSERVED / VALIDATION",
            observed_by=("M1-10 validation evidence",),
        ),
        DatasetGovernanceRecord(
            period="2024",
            role="OOS",
            current_state="OBSERVED / OOS",
            observed_by=("M1-10 observed OOS evidence",),
        ),
        DatasetGovernanceRecord(
            period="2025",
            role="STRICT_HOLDOUT",
            current_state="EVALUATED / STRICT_HOLDOUT_CONSUMED",
            observed_by=("M1-14 formal strict holdout", "M1-15 attribution"),
        ),
        DatasetGovernanceRecord(
            period="2026",
            role="CONTAMINATED",
            current_state="CONTAMINATED / PARTIALLY_EVALUATED",
            observed_by=("M1-07 Alpha Vantage real-market smoke",),
        ),
        DatasetGovernanceRecord(
            period="2027",
            role="FUTURE_STRICT_HOLDOUT_CANDIDATE",
            current_state="NOT_FETCHED / NOT_OBSERVED",
            observed_by=(),
        ),
    )


def invalidated_attempt_registry() -> tuple[InvalidatedAttemptRecord, ...]:
    return (
        InvalidatedAttemptRecord(
            hypothesis="H5",
            failed_attempt_hash="febc6e958821e73b12f1c7f278b9576a67e8d0c56e81db56d735f69070da8746",
            exposure_audit_hash="fcb05cc2286d032b263f3d845836140cf2b238d9264c9e3d20d55d68e1495883",
            recovery_decision_hash="a74e35d9a10e633398677d9cf5ebb8032d2f99d1ac0808dc8dd6b820fd853d2c",
            exposure_classification="RESULT_BEARING_VALIDATION_EXPOSURE_OCCURRED",
            research_conclusion="NONE",
            clean_retry_allowed=False,
        ),
    )


def m2_input_registry() -> M2InputRegistry:
    return M2InputRegistry(
        eligible_mechanisms=(
            "H1 Signal Persistence / confirmation_bars=2",
            "H2 Holding Constraint / minimum_holding_bars=2",
            "H4 Turnover Control / turnover_hysteresis_band_bps=25",
        ),
        ineligible_mechanisms=("H3 Exposure Control",),
        research_only_mechanisms=("H5 Economic Carry",),
        original_baseline=BASELINE_IDENTITY,
        execution_cost_hash=EXECUTION_COST_HASH,
        accounting_model=ACCOUNTING_MODEL,
        dataset_contamination_registry_required=True,
        future_holdout_restrictions_required=True,
        assembly_protocol_required_before_combination=True,
    )


def compute_synthesis_hash(value: M1ResearchProgramSynthesis) -> str:
    return _hash(value, "synthesis")


def compute_closure_hash(value: M1ResearchProgramClosure) -> str:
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
        "synthesis": SYNTHESIS_NAMESPACE,
        "closure": CLOSURE_NAMESPACE,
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
