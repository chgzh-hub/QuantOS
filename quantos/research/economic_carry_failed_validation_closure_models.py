"""Immutable M1-46 evidence synthesis and H5 research closure models."""

from __future__ import annotations

import hashlib
from typing import Any, Literal, Self, TypeVar
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.economic_carry_development_protocol import (
    EconomicCarryEconomicMetrics,
)

SYNTHESIS_VERSION: Literal[1] = 1
CLOSURE_VERSION: Literal[1] = 1
SYNTHESIS_NAMESPACE = UUID("0460419f-9d6b-59cc-8645-33b2af6297f4")
CLOSURE_NAMESPACE = UUID("e774f39f-75f1-5d9c-8776-d1c4d7d5eac4")

HYPOTHESIS_HASH = "5d0c3dfb7037f001ee7279428bb102716467b168f8cf087a4bfbc93d01791749"
LEDGER_HASH = "5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb"
SEMANTIC_SPECIFICATION_HASH = (
    "ad7618d5c806e42e92e9f6f160ee1c25d6766ef73d56c9d3dc743afab2e92882"
)
READINESS_AMENDMENT_HASH = (
    "75d1fbee8c666b56cf07cf0e1f339184648ed7efdb8d4bc9d66d6d69b688ae1a"
)
DEVELOPMENT_PROTOCOL_HASH = (
    "3aea90eb7eb5f50f72be645ecf9947980a1e7f54fa6c560b89ceb628e9720b7d"
)
DEVELOPMENT_EVALUATION_HASH = (
    "f18313504943694a7b71fd2ed4ee04f1748a66be02e6bf7c307a0cab40b65958"
)
VALIDATION_PROTOCOL_HASH = (
    "359e8cff56269deb6027215c7bb4312c2c152cca77fd0665868fe1ae087a68c0"
)
VALIDATION_SEAL_HASH = (
    "07230c0a37a06b2d6dd6b44c6ae30dffdedc8b274484e59fb0e6d0527949dbea"
)
AUTHORIZATION_HASH = "0c579833cd583957a682c8cee07e41052fc6eced712898618f780bda40701dac"
CONSUMPTION_HASH = "d236fc5ea471ff36ace4c75236c4637c3434b6edc8c87ba899b3d372648a9567"
FAILED_ATTEMPT_HASH = "febc6e958821e73b12f1c7f278b9576a67e8d0c56e81db56d735f69070da8746"
EXPOSURE_AUDIT_HASH = "fcb05cc2286d032b263f3d845836140cf2b238d9264c9e3d20d55d68e1495883"
RECOVERY_DECISION_HASH = (
    "a74e35d9a10e633398677d9cf5ebb8032d2f99d1ac0808dc8dd6b820fd853d2c"
)
LEDGER_CLAIM = (
    "On predeclared independent data, a continuity-only variant increases "
    "entitlement continuity without any post hoc ex-date targeting; no increase "
    "in continuity falsifies the mechanism claim."
)

Instrument = Literal["SPY", "QQQ", "IWM"]
_ArtifactModel = TypeVar("_ArtifactModel", bound=DomainModel)


class DevelopmentInstrumentEvidence(DomainModel):
    instrument: Instrument
    grace_0_entitlement_events: int = Field(ge=0)
    grace_1_entitlement_events: int = Field(ge=0)
    entitlement_event_increase: int = Field(gt=0)
    claim: Literal["ECONOMIC_CARRY_CLAIM_SUPPORTED"]
    grace_0_economic: EconomicCarryEconomicMetrics
    grace_1_economic: EconomicCarryEconomicMetrics
    economic_role: Literal["DESCRIPTIVE_ONLY"]

    @model_validator(mode="after")
    def validate_development_evidence(self) -> Self:
        expected = {"SPY": (22, 28), "QQQ": (22, 27), "IWM": (21, 23)}[self.instrument]
        if (
            self.grace_0_entitlement_events,
            self.grace_1_entitlement_events,
        ) != expected or self.entitlement_event_increase != expected[1] - expected[0]:
            raise ValueError("Economic Carry Development evidence changed.")
        return self


class EconomicCarryFailedValidationEvidenceSynthesis(DomainModel):
    synthesis_version: Literal[1] = SYNTHESIS_VERSION
    synthesis_id: UUID
    hypothesis_name: Literal["Economic Carry"]
    hypothesis_hash: Sha256Hex
    ledger_hash: Sha256Hex
    ledger_claim: str = Field(min_length=1)
    semantic_specification_hash: Sha256Hex
    readiness_amendment_hash: Sha256Hex
    development_protocol_hash: Sha256Hex
    development_evaluation_hash: Sha256Hex
    development_selected_candidate: Literal[1]
    candidate_1_development_support: Literal[3]
    candidate_2_development_support: Literal[3]
    selection_rule: Literal["PREREGISTERED_SMALLER_CHANGE_RULE"]
    development_evidence: tuple[
        DevelopmentInstrumentEvidence,
        DevelopmentInstrumentEvidence,
        DevelopmentInstrumentEvidence,
    ]
    development_state: Literal["SUPPORTED_ON_DEVELOPMENT_DATA"]
    validation_protocol_hash: Sha256Hex
    validation_seal_hash: Sha256Hex
    authorization_hash: Sha256Hex
    consumption_hash: Sha256Hex
    authorization_state: Literal["CONSUMED_FAILED_ATTEMPT"]
    failed_attempt_hash: Sha256Hex
    exposure_audit_hash: Sha256Hex
    recovery_decision_hash: Sha256Hex
    exposure_classification: Literal["RESULT_BEARING_VALIDATION_EXPOSURE_OCCURRED"]
    validation_evidence_classification: Literal[
        "VALIDATION_ATTEMPT_INVALIDATED_BY_ENGINEERING_FAILURE_AFTER_RESULT_BEARING_EXPOSURE"
    ]
    validation_research_conclusion: Literal["NONE"]
    no_clean_retry_state: Literal["NO_CLEAN_RETRY_ON_2018_2021_VALIDATION_DATASET"]
    grace_2_governance: Literal[
        "DEVELOPMENT_SUPPORTED_NOT_SELECTED_VALIDATION_NOT_AUTHORIZED"
    ]
    validation_dataset_states: tuple[
        Literal["MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET"],
        Literal["H5_FAILED_ATTEMPT_EXPOSED"],
        Literal["OBSERVED_OR_POTENTIALLY_OBSERVED_BY_H5_FAILED_ATTEMPT"],
    ]
    development_economic_role: Literal["DESCRIPTIVE_ONLY"]
    mechanism_evidence_state: Literal["DEVELOPMENT_SUPPORTED_VALIDATION_INVALIDATED"]
    year_2025_state: Literal["EVALUATED / STRICT_HOLDOUT_CONSUMED"]
    year_2026_state: Literal["CONTAMINATED / PARTIALLY_EVALUATED"]
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    future_holdout_decision: Literal["DO_NOT_USE_FUTURE_2027_TO_RESCUE_H5"]
    hidden_validation_result_state: Literal["UNUSED_AND_NOT_RECOVERED"]
    strategy_runs: Literal[0]
    accounting_runs: Literal[0]
    backtests: Literal[0]
    replay_runs: Literal[0]
    metrics_runs: Literal[0]
    provider_calls: Literal[0]
    snapshot_delta: Literal[0]
    strategy_version_delta: Literal[0]
    approval_delta: Literal[0]
    production_side_effects: Literal[0]
    synthesis_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        development_evidence: tuple[
            DevelopmentInstrumentEvidence,
            DevelopmentInstrumentEvidence,
            DevelopmentInstrumentEvidence,
        ],
    ) -> EconomicCarryFailedValidationEvidenceSynthesis:
        values: dict[str, object] = {
            "hypothesis_name": "Economic Carry",
            "hypothesis_hash": HYPOTHESIS_HASH,
            "ledger_hash": LEDGER_HASH,
            "ledger_claim": LEDGER_CLAIM,
            "semantic_specification_hash": SEMANTIC_SPECIFICATION_HASH,
            "readiness_amendment_hash": READINESS_AMENDMENT_HASH,
            "development_protocol_hash": DEVELOPMENT_PROTOCOL_HASH,
            "development_evaluation_hash": DEVELOPMENT_EVALUATION_HASH,
            "development_selected_candidate": 1,
            "candidate_1_development_support": 3,
            "candidate_2_development_support": 3,
            "selection_rule": "PREREGISTERED_SMALLER_CHANGE_RULE",
            "development_evidence": development_evidence,
            "development_state": "SUPPORTED_ON_DEVELOPMENT_DATA",
            "validation_protocol_hash": VALIDATION_PROTOCOL_HASH,
            "validation_seal_hash": VALIDATION_SEAL_HASH,
            "authorization_hash": AUTHORIZATION_HASH,
            "consumption_hash": CONSUMPTION_HASH,
            "authorization_state": "CONSUMED_FAILED_ATTEMPT",
            "failed_attempt_hash": FAILED_ATTEMPT_HASH,
            "exposure_audit_hash": EXPOSURE_AUDIT_HASH,
            "recovery_decision_hash": RECOVERY_DECISION_HASH,
            "exposure_classification": ("RESULT_BEARING_VALIDATION_EXPOSURE_OCCURRED"),
            "validation_evidence_classification": (
                "VALIDATION_ATTEMPT_INVALIDATED_BY_ENGINEERING_FAILURE_"
                "AFTER_RESULT_BEARING_EXPOSURE"
            ),
            "validation_research_conclusion": "NONE",
            "no_clean_retry_state": ("NO_CLEAN_RETRY_ON_2018_2021_VALIDATION_DATASET"),
            "grace_2_governance": (
                "DEVELOPMENT_SUPPORTED_NOT_SELECTED_VALIDATION_NOT_AUTHORIZED"
            ),
            "validation_dataset_states": (
                "MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET",
                "H5_FAILED_ATTEMPT_EXPOSED",
                "OBSERVED_OR_POTENTIALLY_OBSERVED_BY_H5_FAILED_ATTEMPT",
            ),
            "development_economic_role": "DESCRIPTIVE_ONLY",
            "mechanism_evidence_state": (
                "DEVELOPMENT_SUPPORTED_VALIDATION_INVALIDATED"
            ),
            "year_2025_state": "EVALUATED / STRICT_HOLDOUT_CONSUMED",
            "year_2026_state": "CONTAMINATED / PARTIALLY_EVALUATED",
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "future_holdout_decision": "DO_NOT_USE_FUTURE_2027_TO_RESCUE_H5",
            "hidden_validation_result_state": "UNUSED_AND_NOT_RECOVERED",
            "strategy_runs": 0,
            "accounting_runs": 0,
            "backtests": 0,
            "replay_runs": 0,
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
            self.hypothesis_hash != HYPOTHESIS_HASH
            or self.ledger_hash != LEDGER_HASH
            or self.ledger_claim != LEDGER_CLAIM
            or self.semantic_specification_hash != SEMANTIC_SPECIFICATION_HASH
            or self.readiness_amendment_hash != READINESS_AMENDMENT_HASH
            or self.development_protocol_hash != DEVELOPMENT_PROTOCOL_HASH
            or self.development_evaluation_hash != DEVELOPMENT_EVALUATION_HASH
            or self.validation_protocol_hash != VALIDATION_PROTOCOL_HASH
            or self.validation_seal_hash != VALIDATION_SEAL_HASH
            or self.authorization_hash != AUTHORIZATION_HASH
            or self.consumption_hash != CONSUMPTION_HASH
            or self.failed_attempt_hash != FAILED_ATTEMPT_HASH
            or self.exposure_audit_hash != EXPOSURE_AUDIT_HASH
            or self.recovery_decision_hash != RECOVERY_DECISION_HASH
            or tuple(item.instrument for item in self.development_evidence)
            != ("SPY", "QQQ", "IWM")
            or self.synthesis_hash != expected_hash
            or self.synthesis_id != uuid5(SYNTHESIS_NAMESPACE, expected_hash)
        ):
            raise ValueError("Economic Carry failed-Validation synthesis changed.")
        return self


class EconomicCarryResearchClosure(DomainModel):
    closure_version: Literal[1] = CLOSURE_VERSION
    closure_id: UUID
    synthesis_hash: Sha256Hex
    hypothesis_hash: Sha256Hex
    final_candidate: Literal[1]
    development_state: Literal["SUPPORTED_ON_DEVELOPMENT_DATA"]
    validation_state: Literal[
        "VALIDATION_ATTEMPT_INVALIDATED_BY_ENGINEERING_FAILURE_AFTER_RESULT_BEARING_EXPOSURE"
    ]
    exposure_state: Literal["RESULT_BEARING_VALIDATION_EXPOSURE_OCCURRED"]
    scientific_conclusion_boundary: Literal[
        "DEVELOPMENT_SUPPORT_ONLY_NO_VALID_VALIDATION_CONCLUSION_NO_REPLICATION"
    ]
    mechanism_evidence_state: Literal["DEVELOPMENT_SUPPORTED_VALIDATION_INVALIDATED"]
    current_cycle_closure_state: Literal[
        "DEVELOPMENT_SUPPORTED_VALIDATION_EXPOSED_AND_INVALIDATED_FUTURE_HOLDOUT_PROTECTED"
    ]
    current_cycle_decision: Literal["CLOSE_CURRENT_H5_RESEARCH_CYCLE"]
    future_research_rule: Literal[
        "NEW_HYPOTHESIS_AND_PREREGISTRATION_WITH_NEW_DATA_GOVERNANCE_REQUIRED"
    ]
    hidden_validation_result_state: Literal["UNUSED_AND_NOT_RECOVERED"]
    grace_2_rescue_allowed: Literal[False]
    clean_retry_allowed: Literal[False]
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    future_holdout_decision: Literal["DO_NOT_USE_FUTURE_2027_TO_RESCUE_H5"]
    m1_research_ledger_status: Literal["H5_CURRENT_RESEARCH_CYCLE_CLOSED"]
    next_step: Literal["M1_47_RESEARCH_PROGRAM_SYNTHESIS_AND_M1_CLOSURE"]
    closure_hash: Sha256Hex

    @classmethod
    def create(
        cls, synthesis: EconomicCarryFailedValidationEvidenceSynthesis
    ) -> EconomicCarryResearchClosure:
        values: dict[str, object] = {
            "synthesis_hash": synthesis.synthesis_hash,
            "hypothesis_hash": synthesis.hypothesis_hash,
            "final_candidate": 1,
            "development_state": "SUPPORTED_ON_DEVELOPMENT_DATA",
            "validation_state": synthesis.validation_evidence_classification,
            "exposure_state": synthesis.exposure_classification,
            "scientific_conclusion_boundary": (
                "DEVELOPMENT_SUPPORT_ONLY_NO_VALID_VALIDATION_CONCLUSION_NO_REPLICATION"
            ),
            "mechanism_evidence_state": synthesis.mechanism_evidence_state,
            "current_cycle_closure_state": (
                "DEVELOPMENT_SUPPORTED_VALIDATION_EXPOSED_AND_"
                "INVALIDATED_FUTURE_HOLDOUT_PROTECTED"
            ),
            "current_cycle_decision": "CLOSE_CURRENT_H5_RESEARCH_CYCLE",
            "future_research_rule": (
                "NEW_HYPOTHESIS_AND_PREREGISTRATION_WITH_NEW_DATA_GOVERNANCE_REQUIRED"
            ),
            "hidden_validation_result_state": "UNUSED_AND_NOT_RECOVERED",
            "grace_2_rescue_allowed": False,
            "clean_retry_allowed": False,
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "future_holdout_decision": "DO_NOT_USE_FUTURE_2027_TO_RESCUE_H5",
            "m1_research_ledger_status": "H5_CURRENT_RESEARCH_CYCLE_CLOSED",
            "next_step": "M1_47_RESEARCH_PROGRAM_SYNTHESIS_AND_M1_CLOSURE",
        }
        return _finalize(cls, values, "closure")

    @model_validator(mode="after")
    def validate_closure(self) -> Self:
        expected_hash = compute_closure_hash(self)
        if (
            self.hypothesis_hash != HYPOTHESIS_HASH
            or self.mechanism_evidence_state
            != "DEVELOPMENT_SUPPORTED_VALIDATION_INVALIDATED"
            or self.closure_hash != expected_hash
            or self.closure_id != uuid5(CLOSURE_NAMESPACE, expected_hash)
        ):
            raise ValueError("Economic Carry research closure changed.")
        return self


def compute_synthesis_hash(
    value: EconomicCarryFailedValidationEvidenceSynthesis,
) -> str:
    return _hash(value, "synthesis")


def compute_closure_hash(value: EconomicCarryResearchClosure) -> str:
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
