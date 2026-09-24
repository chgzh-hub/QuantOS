"""Immutable M1-45 Economic Carry Validation execution evidence."""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any, Literal, Self, cast
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import GitCommitHex, Sha256Hex
from quantos.core.types import UtcDateTime
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.economic_carry_development_evaluation_models import (
    CandidateDelta,
    CorporateActionBlindAudit,
    GraceZeroRealDataIdentity,
    MechanismAccountingSanity,
    StrategyRunFacts,
)
from quantos.research.economic_carry_validation_models import (
    COMPARATOR_PARAMETER_HASH,
    CORPORATE_ACTION_BINDING_HASH,
    CORPORATE_ACTION_COMPONENT_HASHES,
    CORPORATE_ACTION_QUALIFICATION_HASH,
    DEVELOPMENT_EVALUATION_HASH,
    DEVELOPMENT_PROTOCOL_HASH,
    EXECUTION_COST_HASH,
    FORBIDDEN_PARAMETER_HASH,
    HYPOTHESIS_HASH,
    LEDGER_HASH,
    READINESS_AMENDMENT_HASH,
    SELECTED_PARAMETER_HASH,
    SEMANTIC_SPECIFICATION_HASH,
    STRATEGY_VERSION_ID,
    VALIDATION_REVISION_BINDING_HASH,
    VALIDATION_SNAPSHOT_HASH,
    VALIDATION_SNAPSHOT_ID,
    VALIDATION_UNIVERSE,
    EconomicCarryValidationProtocol,
    EconomicCarryValidationSeal,
    ValidationInstrument,
    ValidationStrategyRunLock,
    compute_protocol_hash,
    compute_seal_hash,
)
from quantos.research.exceptions import ResearchProtocolError

AUTHORIZATION_VERSION: Literal[1] = 1
CONSUMPTION_VERSION: Literal[1] = 1
EVALUATION_VERSION: Literal[1] = 1
OBSERVATION_VERSION: Literal[1] = 1
REPLAY_VERSION: Literal[1] = 1
AUTHORIZATION_NAMESPACE = UUID("75a5b47d-525e-58a5-b6bb-c4e3b7c794e5")
CONSUMPTION_NAMESPACE = UUID("970d9d64-413e-5ed4-a969-31be50fa0a6e")
EVALUATION_NAMESPACE = UUID("98f9073b-a2e3-5e4c-b304-14bb5d84af45")
OBSERVATION_NAMESPACE = UUID("b1db1e73-43cb-5900-b8ef-80a90b811b3f")
REPLAY_NAMESPACE = UUID("69e1085a-7530-5b95-b82c-f0f97775e914")

Instrument = Literal["SPY", "QQQ", "IWM"]
ValidationClaim = Literal[
    "ECONOMIC_CARRY_VALIDATION_CLAIM_SUPPORTED",
    "ECONOMIC_CARRY_VALIDATION_CLAIM_NOT_SUPPORTED",
    "ACCOUNTING_OR_MECHANISM_IMPLEMENTATION_ANOMALY",
]
ValidationOutcome = Literal[
    "MECHANISM_CONFIRMED",
    "MECHANISM_NOT_CONFIRMED",
    "VALIDATION_BLOCKED_BY_MECHANISM_OR_ACCOUNTING_ANOMALY",
]


class EconomicCarryValidationAuthorization(DomainModel):
    authorization_version: Literal[1] = AUTHORIZATION_VERSION
    authorization_id: UUID
    issued_at: UtcDateTime
    hypothesis_hash: Sha256Hex
    validation_protocol_hash: Sha256Hex
    validation_seal_hash: Sha256Hex
    validation_snapshot_id: UUID
    validation_snapshot_hash: Sha256Hex
    comparator_parameter_hash: Sha256Hex
    selected_parameter_hash: Sha256Hex
    forbidden_parameter_hash: Sha256Hex
    forbidden_candidate_status: Literal["NOT_AUTHORIZED_FOR_VALIDATION"]
    runtime: Literal[
        "simple_trend_filter_exit_continuity_grace_target_percent@1.0.0"
    ]
    strategy_version_id: UUID
    corporate_action_qualification_hash: Sha256Hex
    corporate_action_binding_hash: Sha256Hex
    validation_revision_binding_hash: Sha256Hex
    corporate_action_component_hashes: tuple[Sha256Hex, Sha256Hex, Sha256Hex]
    corporate_action_accounting: Literal["Corporate Action Accounting v1"]
    execution_cost_hash: Sha256Hex
    strategy_matrix: tuple[ValidationStrategyRunLock, ...] = Field(
        min_length=6, max_length=6
    )
    validation_code_provenance_hash: Sha256Hex
    initial_git_head: GitCommitHex
    issued_state: Literal["ISSUED"]
    used_state: Literal["UNUSED"]
    single_use_rule: Literal["ONE_FORMAL_VALIDATION_OBSERVATION_ONLY"]
    replay_consumes_second_authorization: Literal[False]
    provider_access: Literal["PROHIBITED"]
    year_2027_access: Literal["PROHIBITED"]
    authorization_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        protocol: EconomicCarryValidationProtocol,
        seal: EconomicCarryValidationSeal,
        *,
        issued_at: datetime,
        validation_code_provenance_hash: str,
        initial_git_head: str,
    ) -> EconomicCarryValidationAuthorization:
        if (
            protocol.protocol_hash != compute_protocol_hash(protocol)
            or seal.seal_hash != compute_seal_hash(seal)
            or seal.protocol_hash != protocol.protocol_hash
            or seal.protocol_state != "VALIDATION_PROTOCOL_SEALED_UNOPENED"
            or seal.authorization_state != "NOT_ISSUED"
            or seal.first_validation_performance_bar_consumed
            or issued_at < seal.sealed_at
        ):
            raise ValueError("Authorization cannot issue from another authority.")
        values: dict[str, object] = {
            "issued_at": issued_at,
            "hypothesis_hash": protocol.hypothesis_hash,
            "validation_protocol_hash": protocol.protocol_hash,
            "validation_seal_hash": seal.seal_hash,
            "validation_snapshot_id": protocol.validation_snapshot_id,
            "validation_snapshot_hash": protocol.validation_snapshot_hash,
            "comparator_parameter_hash": protocol.comparator.parameter_hash,
            "selected_parameter_hash": protocol.selected_candidate.parameter_hash,
            "forbidden_parameter_hash": protocol.forbidden_candidate.parameter_hash,
            "forbidden_candidate_status": (
                protocol.forbidden_candidate.validation_status
            ),
            "runtime": protocol.strategy_runtime,
            "strategy_version_id": protocol.strategy_version_id,
            "corporate_action_qualification_hash": (
                protocol.corporate_action_qualification_hash
            ),
            "corporate_action_binding_hash": (
                protocol.corporate_action_binding_hash
            ),
            "validation_revision_binding_hash": (
                protocol.validation_revision_binding_hash
            ),
            "corporate_action_component_hashes": (
                protocol.corporate_action_component_hashes
            ),
            "corporate_action_accounting": protocol.corporate_action_accounting,
            "execution_cost_hash": protocol.execution_cost_hash,
            "strategy_matrix": protocol.future_strategy_run_matrix,
            "validation_code_provenance_hash": validation_code_provenance_hash,
            "initial_git_head": initial_git_head,
            "issued_state": "ISSUED",
            "used_state": "UNUSED",
            "single_use_rule": "ONE_FORMAL_VALIDATION_OBSERVATION_ONLY",
            "replay_consumes_second_authorization": False,
            "provider_access": "PROHIBITED",
            "year_2027_access": "PROHIBITED",
        }
        provisional = cls.model_construct(
            **cast(Any, values),
            authorization_id=UUID(int=0),
            authorization_hash="0" * 64,
        )
        authorization_hash = compute_authorization_hash(provisional)
        return cls.model_validate(
            {
                **values,
                "authorization_id": uuid5(AUTHORIZATION_NAMESPACE, authorization_hash),
                "authorization_hash": authorization_hash,
            }
        )

    @model_validator(mode="after")
    def validate_authorization(self) -> Self:
        expected_hash = compute_authorization_hash(self)
        if (
            self.hypothesis_hash != HYPOTHESIS_HASH
            or self.validation_snapshot_id != VALIDATION_SNAPSHOT_ID
            or self.validation_snapshot_hash != VALIDATION_SNAPSHOT_HASH
            or self.comparator_parameter_hash != COMPARATOR_PARAMETER_HASH
            or self.selected_parameter_hash != SELECTED_PARAMETER_HASH
            or self.forbidden_parameter_hash != FORBIDDEN_PARAMETER_HASH
            or self.strategy_version_id != STRATEGY_VERSION_ID
            or self.corporate_action_qualification_hash
            != CORPORATE_ACTION_QUALIFICATION_HASH
            or self.corporate_action_binding_hash != CORPORATE_ACTION_BINDING_HASH
            or self.validation_revision_binding_hash
            != VALIDATION_REVISION_BINDING_HASH
            or self.corporate_action_component_hashes
            != CORPORATE_ACTION_COMPONENT_HASHES
            or self.execution_cost_hash != EXECUTION_COST_HASH
            or self.authorization_hash != expected_hash
            or self.authorization_id != uuid5(AUTHORIZATION_NAMESPACE, expected_hash)
        ):
            raise ValueError("Economic Carry authorization identity changed.")
        return self


def compute_authorization_hash(
    authorization: EconomicCarryValidationAuthorization,
) -> str:
    return _hash(
        authorization.model_dump(
            mode="json",
            exclude={"authorization_id", "issued_at", "authorization_hash"},
        )
    )


class EconomicCarryValidationAuthorizationConsumption(DomainModel):
    consumption_version: Literal[1] = CONSUMPTION_VERSION
    consumption_id: UUID
    consumed_at: UtcDateTime
    authorization_hash: Sha256Hex
    validation_protocol_hash: Sha256Hex
    validation_seal_hash: Sha256Hex
    validation_code_provenance_hash: Sha256Hex
    state: Literal["CONSUMED_FOR_FORMAL_VALIDATION"]
    formal_observation_uses: Literal[1]
    replay_uses: Literal[0]
    consumption_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        authorization: EconomicCarryValidationAuthorization,
        *,
        consumed_at: datetime,
    ) -> EconomicCarryValidationAuthorizationConsumption:
        values: dict[str, object] = {
            "consumed_at": consumed_at,
            "authorization_hash": authorization.authorization_hash,
            "validation_protocol_hash": authorization.validation_protocol_hash,
            "validation_seal_hash": authorization.validation_seal_hash,
            "validation_code_provenance_hash": (
                authorization.validation_code_provenance_hash
            ),
            "state": "CONSUMED_FOR_FORMAL_VALIDATION",
            "formal_observation_uses": 1,
            "replay_uses": 0,
        }
        provisional = cls.model_construct(
            **cast(Any, values),
            consumption_id=UUID(int=0),
            consumption_hash="0" * 64,
        )
        consumption_hash = compute_consumption_hash(provisional)
        return cls.model_validate(
            {
                **values,
                "consumption_id": uuid5(CONSUMPTION_NAMESPACE, consumption_hash),
                "consumption_hash": consumption_hash,
            }
        )

    @model_validator(mode="after")
    def validate_consumption(self) -> Self:
        expected = compute_consumption_hash(self)
        if self.consumption_hash != expected or self.consumption_id != uuid5(
            CONSUMPTION_NAMESPACE, expected
        ):
            raise ValueError("Authorization consumption identity changed.")
        return self


def compute_consumption_hash(
    consumption: EconomicCarryValidationAuthorizationConsumption,
) -> str:
    return _hash(
        consumption.model_dump(
            mode="json",
            exclude={"consumption_id", "consumed_at", "consumption_hash"},
        )
    )


class EconomicCarryValidationAccessGuard:
    @staticmethod
    def require_authorization_gate(
        *,
        protocol: EconomicCarryValidationProtocol,
        seal: EconomicCarryValidationSeal,
        authorization: EconomicCarryValidationAuthorization,
        current_code_provenance_hash: str,
        current_git_head: str,
    ) -> None:
        if (
            protocol.protocol_hash != compute_protocol_hash(protocol)
            or seal.seal_hash != compute_seal_hash(seal)
            or seal.protocol_hash != protocol.protocol_hash
            or authorization.authorization_hash
            != compute_authorization_hash(authorization)
            or authorization.validation_protocol_hash != protocol.protocol_hash
            or authorization.validation_seal_hash != seal.seal_hash
            or authorization.used_state != "UNUSED"
            or authorization.validation_code_provenance_hash
            != current_code_provenance_hash
            or authorization.initial_git_head != current_git_head
            or authorization.strategy_matrix != protocol.future_strategy_run_matrix
            or authorization.execution_cost_hash != protocol.execution_cost_hash
            or authorization.forbidden_candidate_status
            != "NOT_AUTHORIZED_FOR_VALIDATION"
        ):
            raise ResearchProtocolError("Validation authorization gate differs.")

    @staticmethod
    def require_strategy_access(
        *,
        protocol: EconomicCarryValidationProtocol,
        seal: EconomicCarryValidationSeal,
        authorization: EconomicCarryValidationAuthorization,
        consumption: EconomicCarryValidationAuthorizationConsumption,
        instrument: ValidationInstrument,
        parameter_hash: str,
        role: str,
        current_code_provenance_hash: str,
    ) -> None:
        EconomicCarryValidationAccessGuard._require_consumed(
            protocol=protocol,
            seal=seal,
            authorization=authorization,
            consumption=consumption,
            current_code_provenance_hash=current_code_provenance_hash,
        )
        if parameter_hash == FORBIDDEN_PARAMETER_HASH:
            raise ResearchProtocolError("Grace 2 Validation access is forbidden.")
        expected = {
            COMPARATOR_PARAMETER_HASH: "FIXED_VALIDATION_COMPARATOR",
            SELECTED_PARAMETER_HASH: "DEVELOPMENT_SELECTED_VALIDATION_CANDIDATE",
        }.get(parameter_hash)
        if (
            expected is None
            or role != expected
            or instrument not in protocol.universe
            or not any(
                item.instrument == instrument
                and item.parameter_hash == parameter_hash
                and item.role == role
                for item in authorization.strategy_matrix
            )
        ):
            raise ResearchProtocolError("Validation strategy access differs.")

    @staticmethod
    def _require_consumed(
        *,
        protocol: EconomicCarryValidationProtocol,
        seal: EconomicCarryValidationSeal,
        authorization: EconomicCarryValidationAuthorization,
        consumption: EconomicCarryValidationAuthorizationConsumption,
        current_code_provenance_hash: str,
    ) -> None:
        if (
            consumption.authorization_hash != authorization.authorization_hash
            or consumption.validation_protocol_hash != protocol.protocol_hash
            or consumption.validation_seal_hash != seal.seal_hash
            or consumption.state != "CONSUMED_FOR_FORMAL_VALIDATION"
            or consumption.formal_observation_uses != 1
            or consumption.replay_uses != 0
            or authorization.validation_code_provenance_hash
            != current_code_provenance_hash
            or protocol.validation_snapshot_hash != VALIDATION_SNAPSHOT_HASH
        ):
            raise ResearchProtocolError("Consumed Validation authority differs.")


class EconomicCarryValidationInstrumentDecision(DomainModel):
    instrument: Instrument
    transition_sanity: bool
    invested_bar_sanity: bool
    entitlement_sanity: bool
    runtime_corporate_action_blind: bool
    accounting_identity_consistent: bool
    strict_entitlement_increase: bool
    anomaly: Literal["NONE", "ACCOUNTING_OR_MECHANISM_IMPLEMENTATION_ANOMALY"]
    claim: ValidationClaim

    @classmethod
    def create(
        cls,
        *,
        instrument: Instrument,
        comparator: StrategyRunFacts,
        candidate: StrategyRunFacts,
        runtime_corporate_action_blind: bool = True,
        accounting_identity_consistent: bool = True,
    ) -> EconomicCarryValidationInstrumentDecision:
        transition_sanity = (
            candidate.diagnostics.executed_state_transition_count
            <= comparator.diagnostics.executed_state_transition_count
        )
        invested_sanity = (
            candidate.diagnostics.continuous_invested_bar_count
            >= comparator.diagnostics.continuous_invested_bar_count
        )
        entitlement_sanity = (
            candidate.entitlement.dividend_entitlement_event_count
            >= comparator.entitlement.dividend_entitlement_event_count
        )
        strict_increase = (
            candidate.entitlement.dividend_entitlement_event_count
            > comparator.entitlement.dividend_entitlement_event_count
        )
        anomalous = not (
            transition_sanity
            and invested_sanity
            and entitlement_sanity
            and runtime_corporate_action_blind
            and accounting_identity_consistent
        )
        claim: ValidationClaim = (
            "ACCOUNTING_OR_MECHANISM_IMPLEMENTATION_ANOMALY"
            if anomalous
            else "ECONOMIC_CARRY_VALIDATION_CLAIM_SUPPORTED"
            if strict_increase
            else "ECONOMIC_CARRY_VALIDATION_CLAIM_NOT_SUPPORTED"
        )
        return cls(
            instrument=instrument,
            transition_sanity=transition_sanity,
            invested_bar_sanity=invested_sanity,
            entitlement_sanity=entitlement_sanity,
            runtime_corporate_action_blind=runtime_corporate_action_blind,
            accounting_identity_consistent=accounting_identity_consistent,
            strict_entitlement_increase=strict_increase,
            anomaly=(
                "ACCOUNTING_OR_MECHANISM_IMPLEMENTATION_ANOMALY"
                if anomalous
                else "NONE"
            ),
            claim=claim,
        )

    @model_validator(mode="after")
    def validate_decision(self) -> Self:
        anomalous = not (
            self.transition_sanity
            and self.invested_bar_sanity
            and self.entitlement_sanity
            and self.runtime_corporate_action_blind
            and self.accounting_identity_consistent
        )
        expected: ValidationClaim = (
            "ACCOUNTING_OR_MECHANISM_IMPLEMENTATION_ANOMALY"
            if anomalous
            else "ECONOMIC_CARRY_VALIDATION_CLAIM_SUPPORTED"
            if self.strict_entitlement_increase
            else "ECONOMIC_CARRY_VALIDATION_CLAIM_NOT_SUPPORTED"
        )
        if self.anomaly != (
            "ACCOUNTING_OR_MECHANISM_IMPLEMENTATION_ANOMALY"
            if anomalous
            else "NONE"
        ) or self.claim != expected:
            raise ValueError("Economic Carry Validation claim is inconsistent.")
        return self


def validation_outcome(
    decisions: tuple[
        EconomicCarryValidationInstrumentDecision,
        EconomicCarryValidationInstrumentDecision,
        EconomicCarryValidationInstrumentDecision,
    ],
) -> ValidationOutcome:
    if any(item.anomaly != "NONE" for item in decisions):
        return "VALIDATION_BLOCKED_BY_MECHANISM_OR_ACCOUNTING_ANOMALY"
    supported = sum(
        item.claim == "ECONOMIC_CARRY_VALIDATION_CLAIM_SUPPORTED"
        for item in decisions
    )
    return "MECHANISM_CONFIRMED" if supported >= 2 else "MECHANISM_NOT_CONFIRMED"


class EconomicCarryValidationEvaluation(DomainModel):
    evaluation_version: Literal[1] = EVALUATION_VERSION
    evaluation_id: UUID
    hypothesis_hash: Sha256Hex
    ledger_hash: Sha256Hex
    semantic_specification_hash: Sha256Hex
    readiness_amendment_hash: Sha256Hex
    development_protocol_hash: Sha256Hex
    development_evaluation_hash: Sha256Hex
    validation_protocol_hash: Sha256Hex
    validation_seal_hash: Sha256Hex
    authorization_hash: Sha256Hex
    authorization_consumption_hash: Sha256Hex
    validation_code_provenance_hash: Sha256Hex
    comparator_parameter_hash: Sha256Hex
    selected_parameter_hash: Sha256Hex
    forbidden_parameter_hash: Sha256Hex
    forbidden_candidate_status: Literal["NOT_AUTHORIZED_FOR_VALIDATION"]
    strategy_version_id: UUID
    runtime: Literal[
        "simple_trend_filter_exit_continuity_grace_target_percent@1.0.0"
    ]
    validation_snapshot_id: UUID
    validation_snapshot_hash: Sha256Hex
    corporate_action_qualification_hash: Sha256Hex
    corporate_action_binding_hash: Sha256Hex
    validation_revision_binding_hash: Sha256Hex
    corporate_action_component_hashes: tuple[Sha256Hex, Sha256Hex, Sha256Hex]
    execution_corporate_action_component_hashes: tuple[
        Sha256Hex, Sha256Hex, Sha256Hex
    ]
    corporate_action_accounting: Literal["Corporate Action Accounting v1"]
    validation_dataset_status: Literal[
        "MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET"
    ]
    validation_classification: Literal["HYPOTHESIS_SPECIFIC_VALIDATION"]
    fixed_variables: tuple[str, ...] = Field(min_length=8)
    formal_strategy_runs: tuple[
        StrategyRunFacts,
        StrategyRunFacts,
        StrategyRunFacts,
        StrategyRunFacts,
        StrategyRunFacts,
        StrategyRunFacts,
    ]
    formal_benchmark_run_count: Literal[0]
    grace_zero_identity: tuple[
        GraceZeroRealDataIdentity,
        GraceZeroRealDataIdentity,
        GraceZeroRealDataIdentity,
    ]
    corporate_action_blind_audit: CorporateActionBlindAudit
    candidate_deltas: tuple[CandidateDelta, CandidateDelta, CandidateDelta]
    mechanism_accounting_sanity: tuple[
        MechanismAccountingSanity,
        MechanismAccountingSanity,
        MechanismAccountingSanity,
    ]
    instrument_decisions: tuple[
        EconomicCarryValidationInstrumentDecision,
        EconomicCarryValidationInstrumentDecision,
        EconomicCarryValidationInstrumentDecision,
    ]
    supported_instrument_count: int = Field(ge=0, le=3)
    validation_criterion: Literal[
        "ECONOMIC_CARRY_VALIDATION_CRITERION_PASS",
        "ECONOMIC_CARRY_VALIDATION_CRITERION_FAIL",
        "VALIDATION_BLOCKED_BY_MECHANISM_OR_ACCOUNTING_ANOMALY",
    ]
    validation_outcome: ValidationOutcome
    economic_metrics_role: Literal["DESCRIPTIVE_ONLY"]
    no_rescue_statement: Literal[
        "GRACE2_UNOBSERVED_AND_NOT_USED_FOR_VALIDATION_RESCUE"
    ]
    grace_2_strategy_runs: Literal[0]
    grace_2_accounting_runs: Literal[0]
    grace_2_entitlement_metrics: Literal[0]
    grace_2_performance_reads: Literal[0]
    grace_2_rescue_uses: Literal[0]
    provider_calls: Literal[0]
    observation_state: Literal["OBSERVED_FOR_ECONOMIC_CARRY_VALIDATION"]
    logical_observation_count: Literal[1]
    contamination_status: Literal[
        "2018_2021_MULTI_HYPOTHESIS_OBSERVED_HYPOTHESIS_SPECIFIC_VALIDATION"
    ]
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_metadata_count: Literal[0]
    evaluation_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_evaluation(self) -> Self:
        expected_matrix = tuple(
            (instrument.symbol, candidate)
            for instrument in VALIDATION_UNIVERSE
            for candidate in (0, 1)
        )
        actual_matrix = tuple(
            (item.instrument, item.candidate) for item in self.formal_strategy_runs
        )
        supported = sum(
            item.claim == "ECONOMIC_CARRY_VALIDATION_CLAIM_SUPPORTED"
            for item in self.instrument_decisions
        )
        outcome = validation_outcome(self.instrument_decisions)
        criterion = (
            "VALIDATION_BLOCKED_BY_MECHANISM_OR_ACCOUNTING_ANOMALY"
            if outcome.startswith("VALIDATION_BLOCKED")
            else "ECONOMIC_CARRY_VALIDATION_CRITERION_PASS"
            if supported >= 2
            else "ECONOMIC_CARRY_VALIDATION_CRITERION_FAIL"
        )
        expected_hash = compute_evaluation_hash(self)
        if (
            actual_matrix != expected_matrix
            or tuple(item.instrument for item in self.grace_zero_identity)
            != ("SPY", "QQQ", "IWM")
            or tuple(item.instrument for item in self.instrument_decisions)
            != ("SPY", "QQQ", "IWM")
            or self.supported_instrument_count != supported
            or self.validation_criterion != criterion
            or self.validation_outcome != outcome
            or self.hypothesis_hash != HYPOTHESIS_HASH
            or self.ledger_hash != LEDGER_HASH
            or self.semantic_specification_hash != SEMANTIC_SPECIFICATION_HASH
            or self.readiness_amendment_hash != READINESS_AMENDMENT_HASH
            or self.development_protocol_hash != DEVELOPMENT_PROTOCOL_HASH
            or self.development_evaluation_hash != DEVELOPMENT_EVALUATION_HASH
            or self.validation_snapshot_id != VALIDATION_SNAPSHOT_ID
            or self.validation_snapshot_hash != VALIDATION_SNAPSHOT_HASH
            or self.comparator_parameter_hash != COMPARATOR_PARAMETER_HASH
            or self.selected_parameter_hash != SELECTED_PARAMETER_HASH
            or self.forbidden_parameter_hash != FORBIDDEN_PARAMETER_HASH
            or self.strategy_version_id != STRATEGY_VERSION_ID
            or self.corporate_action_qualification_hash
            != CORPORATE_ACTION_QUALIFICATION_HASH
            or self.corporate_action_binding_hash != CORPORATE_ACTION_BINDING_HASH
            or self.validation_revision_binding_hash
            != VALIDATION_REVISION_BINDING_HASH
            or self.corporate_action_component_hashes
            != CORPORATE_ACTION_COMPONENT_HASHES
            or not all(item.passed for item in self.grace_zero_identity)
            or not self.corporate_action_blind_audit.passed
            or self.evaluation_hash != expected_hash
            or self.evaluation_id != uuid5(EVALUATION_NAMESPACE, expected_hash)
        ):
            raise ValueError("Economic Carry Validation evaluation differs.")
        return self


def compute_evaluation_hash(value: EconomicCarryValidationEvaluation) -> str:
    return _hash(
        value.model_dump(mode="json", exclude={"evaluation_id", "evaluation_hash"})
    )


def finalize_evaluation(
    values: dict[str, object],
) -> EconomicCarryValidationEvaluation:
    provisional = EconomicCarryValidationEvaluation.model_construct(
        **cast(Any, values), evaluation_id=UUID(int=0), evaluation_hash="0" * 64
    )
    evaluation_hash = compute_evaluation_hash(provisional)
    return EconomicCarryValidationEvaluation.model_validate(
        {
            **values,
            "evaluation_id": uuid5(EVALUATION_NAMESPACE, evaluation_hash),
            "evaluation_hash": evaluation_hash,
        }
    )


class EconomicCarryValidationObservation(DomainModel):
    observation_version: Literal[1] = OBSERVATION_VERSION
    observation_id: UUID
    observed_at: UtcDateTime
    evaluation_hash: Sha256Hex
    authorization_hash: Sha256Hex
    authorization_consumption_hash: Sha256Hex
    state: Literal["OBSERVED_FOR_ECONOMIC_CARRY_VALIDATION"]
    logical_observation_count: Literal[1]
    observation_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        evaluation: EconomicCarryValidationEvaluation,
        *,
        observed_at: datetime,
    ) -> EconomicCarryValidationObservation:
        values: dict[str, object] = {
            "observed_at": observed_at,
            "evaluation_hash": evaluation.evaluation_hash,
            "authorization_hash": evaluation.authorization_hash,
            "authorization_consumption_hash": (
                evaluation.authorization_consumption_hash
            ),
            "state": "OBSERVED_FOR_ECONOMIC_CARRY_VALIDATION",
            "logical_observation_count": 1,
        }
        provisional = cls.model_construct(
            **cast(Any, values),
            observation_id=UUID(int=0),
            observation_hash="0" * 64,
        )
        observation_hash = compute_observation_hash(provisional)
        return cls.model_validate(
            {
                **values,
                "observation_id": uuid5(OBSERVATION_NAMESPACE, observation_hash),
                "observation_hash": observation_hash,
            }
        )

    @model_validator(mode="after")
    def validate_observation(self) -> Self:
        expected = compute_observation_hash(self)
        if self.observation_hash != expected or self.observation_id != uuid5(
            OBSERVATION_NAMESPACE, expected
        ):
            raise ValueError("Economic Carry Validation observation differs.")
        return self


def compute_observation_hash(value: EconomicCarryValidationObservation) -> str:
    return _hash(
        value.model_dump(
            mode="json",
            exclude={"observation_id", "observed_at", "observation_hash"},
        )
    )


class EconomicCarryValidationReplay(DomainModel):
    replay_version: Literal[1] = REPLAY_VERSION
    replay_id: UUID
    formal_evaluation_hash: Sha256Hex
    replayed_evaluation_hash: Sha256Hex
    replay_strategy_runs: tuple[
        StrategyRunFacts,
        StrategyRunFacts,
        StrategyRunFacts,
        StrategyRunFacts,
        StrategyRunFacts,
        StrategyRunFacts,
    ]
    result_hashes_equal: Literal[True]
    metrics_hashes_equal: Literal[True]
    diagnostics_equal: Literal[True]
    entitlement_metrics_equal: Literal[True]
    economic_metrics_equal: Literal[True]
    ca_audit_equal: Literal[True]
    decisions_equal: Literal[True]
    outcome_equal: Literal[True]
    evaluation_hash_equal: Literal[True]
    authorization_replay_uses: Literal[0]
    logical_observation_delta: Literal[0]
    grace_2_runs: Literal[0]
    replay_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_replay(self) -> Self:
        expected = compute_replay_hash(self)
        if (
            self.formal_evaluation_hash != self.replayed_evaluation_hash
            or self.replay_hash != expected
            or self.replay_id != uuid5(REPLAY_NAMESPACE, expected)
        ):
            raise ValueError("Economic Carry Validation replay differs.")
        return self


def compute_replay_hash(value: EconomicCarryValidationReplay) -> str:
    return _hash(value.model_dump(mode="json", exclude={"replay_id", "replay_hash"}))


def finalize_replay(values: dict[str, object]) -> EconomicCarryValidationReplay:
    provisional = EconomicCarryValidationReplay.model_construct(
        **cast(Any, values), replay_id=UUID(int=0), replay_hash="0" * 64
    )
    replay_hash = compute_replay_hash(provisional)
    return EconomicCarryValidationReplay.model_validate(
        {
            **values,
            "replay_id": uuid5(REPLAY_NAMESPACE, replay_hash),
            "replay_hash": replay_hash,
        }
    )


def _hash(value: object) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()
