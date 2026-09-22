"""Immutable M1-38 Turnover Control Validation execution evidence."""

from __future__ import annotations

import hashlib
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal, Self, cast
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import GitCommitHex, Sha256Hex
from quantos.core.types import UtcDateTime
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.exceptions import ResearchProtocolError
from quantos.research.turnover_control_development_evaluation_models import (
    ResultDelta,
)
from quantos.research.turnover_control_development_protocol import (
    TurnoverEconomicMetrics,
    TurnoverMechanismMetrics,
)
from quantos.research.turnover_control_validation_models import (
    COMPARATOR_PARAMETER_HASH,
    DEVELOPMENT_EVALUATION_HASH,
    DEVELOPMENT_PROTOCOL_HASH,
    EXECUTION_COST_HASH,
    HYPOTHESIS_HASH,
    LEDGER_HASH,
    NONSELECTED_PARAMETER_HASH,
    READINESS_AMENDMENT_HASH,
    SELECTED_PARAMETER_HASH,
    SEMANTIC_SPECIFICATION_HASH,
    STRATEGY_VERSION_ID,
    VALIDATION_SNAPSHOT_HASH,
    VALIDATION_UNIVERSE,
    TurnoverControlValidationProtocol,
    TurnoverControlValidationSeal,
    ValidationInstrument,
    ValidationStrategyRunLock,
    compute_protocol_hash,
    compute_seal_hash,
)

AUTHORIZATION_VERSION: Literal[1] = 1
CONSUMPTION_VERSION: Literal[1] = 1
EVALUATION_VERSION: Literal[1] = 1
OBSERVATION_VERSION: Literal[1] = 1
REPLAY_VERSION: Literal[1] = 1
AUTHORIZATION_NAMESPACE = UUID("1b32b4f0-4e98-566c-a06c-d224361a0746")
CONSUMPTION_NAMESPACE = UUID("326e14b7-67c5-5cc5-be5a-cac5541fb15d")
EVALUATION_NAMESPACE = UUID("f5867090-fc54-5cd6-ae11-92b7d39bf079")
OBSERVATION_NAMESPACE = UUID("9c503fb9-e02e-5a32-b275-abd82fcf251e")
REPLAY_NAMESPACE = UUID("37c32f4c-ac4d-58d3-917f-58804379c3e4")

Instrument = Literal["SPY", "QQQ", "IWM"]
Exchange = Literal["ARCX", "XNAS"]
Role = Literal[
    "FIXED_VALIDATION_COMPARATOR",
    "DEVELOPMENT_SELECTED_VALIDATION_CANDIDATE",
]
ValidationClaim = Literal[
    "TURNOVER_CONTROL_VALIDATION_CLAIM_SUPPORTED",
    "TURNOVER_CONTROL_VALIDATION_CLAIM_NOT_SUPPORTED",
    "MECHANISM_IMPLEMENTATION_ANOMALY",
]
ValidationOutcome = Literal[
    "MECHANISM_CONFIRMED",
    "MECHANISM_NOT_CONFIRMED",
    "VALIDATION_BLOCKED_BY_MECHANISM_IMPLEMENTATION_ANOMALY",
]


class TurnoverValidationStrategyRunFacts(DomainModel):
    instrument: Instrument
    exchange: Exchange
    role: Role
    turnover_hysteresis_band_bps: Literal[0, 25]
    parameter_hash: Sha256Hex
    runtime_parameter_hash: Sha256Hex
    input_hash: Sha256Hex
    result_hash: Sha256Hex
    metrics_hash: Sha256Hex
    mechanism: TurnoverMechanismMetrics
    economic: TurnoverEconomicMetrics

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        expected = (
            (0, COMPARATOR_PARAMETER_HASH)
            if self.role == "FIXED_VALIDATION_COMPARATOR"
            else (25, SELECTED_PARAMETER_HASH)
        )
        if (self.turnover_hysteresis_band_bps, self.parameter_hash) != expected:
            raise ValueError("Turnover Validation run identity differs.")
        if self.runtime_parameter_hash != self.parameter_hash:
            raise ValueError("Turnover Validation runtime parameters differ.")
        return self


class TurnoverValidationBenchmarkRunFacts(DomainModel):
    instrument: Instrument
    exchange: Exchange
    runtime_parameter_hash: Sha256Hex
    input_hash: Sha256Hex
    result_hash: Sha256Hex
    metrics_hash: Sha256Hex
    economic: TurnoverEconomicMetrics


class TurnoverValidationZeroBandIdentity(DomainModel):
    instrument: Instrument
    evaluation_bar_count: int = Field(gt=0)
    equality_bar_count: int = Field(ge=0)
    baseline_sequence_hash: Sha256Hex
    candidate_0_sequence_hash: Sha256Hex
    baseline_transition_count: int = Field(ge=0)
    candidate_0_transition_count: int = Field(ge=0)
    first_evaluation_state: Literal["ON", "OFF"]
    final_state: Literal["ON", "OFF"]
    equality_semantics_verified: Literal[True]
    complete_sequence_equal: bool
    passed: bool

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        expected = (
            self.baseline_sequence_hash == self.candidate_0_sequence_hash
            and self.baseline_transition_count == self.candidate_0_transition_count
            and self.complete_sequence_equal
            and self.equality_semantics_verified
        )
        if self.passed != expected:
            raise ValueError("Zero-band Validation identity is inconsistent.")
        return self


class TurnoverValidationInstrumentDecision(DomainModel):
    instrument: Instrument
    turnover_pass: bool
    execution_cost_pass: bool
    transition_sanity: bool
    directional_integrity: bool
    anomaly: Literal["NONE", "MECHANISM_IMPLEMENTATION_ANOMALY"]
    claim: ValidationClaim

    @classmethod
    def create(
        cls,
        *,
        instrument: Instrument,
        comparator: TurnoverMechanismMetrics,
        candidate: TurnoverMechanismMetrics,
        candidate_return: Decimal | None = None,
        candidate_sharpe: Decimal | None = None,
        benchmark_return: Decimal | None = None,
    ) -> TurnoverValidationInstrumentDecision:
        del candidate_return, candidate_sharpe, benchmark_return
        transition_sanity = (
            comparator.raw_regime_transition_count == 0
            or candidate.raw_regime_transition_count
            <= comparator.raw_regime_transition_count
        )
        direction_integrity = (
            comparator.direction_integrity and candidate.direction_integrity
        )
        turnover_pass = candidate.turnover < comparator.turnover
        cost_pass = candidate.execution_cost < comparator.execution_cost
        anomalous = not transition_sanity or not direction_integrity
        claim: ValidationClaim = (
            "MECHANISM_IMPLEMENTATION_ANOMALY"
            if anomalous
            else "TURNOVER_CONTROL_VALIDATION_CLAIM_SUPPORTED"
            if turnover_pass and cost_pass
            else "TURNOVER_CONTROL_VALIDATION_CLAIM_NOT_SUPPORTED"
        )
        return cls(
            instrument=instrument,
            turnover_pass=turnover_pass,
            execution_cost_pass=cost_pass,
            transition_sanity=transition_sanity,
            directional_integrity=direction_integrity,
            anomaly=("MECHANISM_IMPLEMENTATION_ANOMALY" if anomalous else "NONE"),
            claim=claim,
        )

    @model_validator(mode="after")
    def validate_decision(self) -> Self:
        anomalous = not self.transition_sanity or not self.directional_integrity
        expected: ValidationClaim = (
            "MECHANISM_IMPLEMENTATION_ANOMALY"
            if anomalous
            else "TURNOVER_CONTROL_VALIDATION_CLAIM_SUPPORTED"
            if self.turnover_pass and self.execution_cost_pass
            else "TURNOVER_CONTROL_VALIDATION_CLAIM_NOT_SUPPORTED"
        )
        if (
            self.anomaly
            != ("MECHANISM_IMPLEMENTATION_ANOMALY" if anomalous else "NONE")
            or self.claim != expected
        ):
            raise ValueError("Turnover Validation claim is inconsistent.")
        return self


def validation_outcome(
    decisions: tuple[
        TurnoverValidationInstrumentDecision,
        TurnoverValidationInstrumentDecision,
        TurnoverValidationInstrumentDecision,
    ],
) -> ValidationOutcome:
    if any(item.anomaly != "NONE" for item in decisions):
        return "VALIDATION_BLOCKED_BY_MECHANISM_IMPLEMENTATION_ANOMALY"
    supported = sum(
        item.claim == "TURNOVER_CONTROL_VALIDATION_CLAIM_SUPPORTED"
        for item in decisions
    )
    return "MECHANISM_CONFIRMED" if supported >= 2 else "MECHANISM_NOT_CONFIRMED"


class TurnoverControlValidationAuthorization(DomainModel):
    authorization_version: Literal[1] = AUTHORIZATION_VERSION
    authorization_id: UUID
    issued_at: UtcDateTime
    hypothesis_hash: Sha256Hex
    protocol_hash: Sha256Hex
    seal_hash: Sha256Hex
    validation_snapshot_hash: Sha256Hex
    comparator_parameter_hash: Sha256Hex
    selected_parameter_hash: Sha256Hex
    candidate_50_parameter_hash: Sha256Hex
    candidate_50_status: Literal["NOT_AUTHORIZED_FOR_VALIDATION"]
    runtime: Literal["simple_trend_filter_turnover_hysteresis_target_percent@1.0.0"]
    strategy_version_id: UUID
    execution_cost_hash: Sha256Hex
    strategy_matrix: tuple[ValidationStrategyRunLock, ...] = Field(
        min_length=6, max_length=6
    )
    benchmark_matrix: tuple[
        ValidationInstrument, ValidationInstrument, ValidationInstrument
    ]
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
        protocol: TurnoverControlValidationProtocol,
        seal: TurnoverControlValidationSeal,
        *,
        issued_at: datetime,
        validation_code_provenance_hash: str,
        initial_git_head: str,
    ) -> TurnoverControlValidationAuthorization:
        if (
            protocol.protocol_hash != compute_protocol_hash(protocol)
            or seal.seal_hash != compute_seal_hash(seal)
            or seal.protocol_hash != protocol.protocol_hash
            or seal.protocol_state != "VALIDATION_PROTOCOL_SEALED_UNOPENED"
            or seal.authorization_state != "NOT_ISSUED"
            or issued_at < seal.sealed_at
        ):
            raise ValueError("Authorization cannot issue from a different authority.")
        values: dict[str, object] = {
            "issued_at": issued_at,
            "hypothesis_hash": protocol.hypothesis_hash,
            "protocol_hash": protocol.protocol_hash,
            "seal_hash": seal.seal_hash,
            "validation_snapshot_hash": protocol.validation_snapshot_hash,
            "comparator_parameter_hash": protocol.comparator.parameter_hash,
            "selected_parameter_hash": protocol.selected_candidate.parameter_hash,
            "candidate_50_parameter_hash": (
                protocol.nonselected_candidate.parameter_hash
            ),
            "candidate_50_status": "NOT_AUTHORIZED_FOR_VALIDATION",
            "runtime": protocol.strategy_runtime,
            "strategy_version_id": protocol.strategy_version_id,
            "execution_cost_hash": protocol.execution_cost_hash,
            "strategy_matrix": protocol.future_strategy_run_matrix,
            "benchmark_matrix": protocol.future_benchmark_matrix,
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
            or self.validation_snapshot_hash != VALIDATION_SNAPSHOT_HASH
            or self.comparator_parameter_hash != COMPARATOR_PARAMETER_HASH
            or self.selected_parameter_hash != SELECTED_PARAMETER_HASH
            or self.candidate_50_parameter_hash != NONSELECTED_PARAMETER_HASH
            or self.strategy_version_id != STRATEGY_VERSION_ID
            or self.execution_cost_hash != EXECUTION_COST_HASH
            or self.authorization_hash != expected_hash
            or self.authorization_id != uuid5(AUTHORIZATION_NAMESPACE, expected_hash)
        ):
            raise ValueError("Turnover Validation authorization identity changed.")
        return self


def compute_authorization_hash(
    authorization: TurnoverControlValidationAuthorization,
) -> str:
    return _hash(
        authorization.model_dump(
            mode="json",
            exclude={"authorization_id", "issued_at", "authorization_hash"},
        )
    )


class TurnoverControlValidationAuthorizationConsumption(DomainModel):
    consumption_version: Literal[1] = CONSUMPTION_VERSION
    consumption_id: UUID
    consumed_at: UtcDateTime
    authorization_hash: Sha256Hex
    protocol_hash: Sha256Hex
    seal_hash: Sha256Hex
    validation_code_provenance_hash: Sha256Hex
    state: Literal["CONSUMED_FOR_FORMAL_VALIDATION"]
    formal_observation_uses: Literal[1]
    replay_uses: Literal[0]
    consumption_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        authorization: TurnoverControlValidationAuthorization,
        *,
        consumed_at: datetime,
    ) -> TurnoverControlValidationAuthorizationConsumption:
        values: dict[str, object] = {
            "consumed_at": consumed_at,
            "authorization_hash": authorization.authorization_hash,
            "protocol_hash": authorization.protocol_hash,
            "seal_hash": authorization.seal_hash,
            "validation_code_provenance_hash": (
                authorization.validation_code_provenance_hash
            ),
            "state": "CONSUMED_FOR_FORMAL_VALIDATION",
            "formal_observation_uses": 1,
            "replay_uses": 0,
        }
        provisional = cls.model_construct(
            **cast(Any, values), consumption_id=UUID(int=0), consumption_hash="0" * 64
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
    value: TurnoverControlValidationAuthorizationConsumption,
) -> str:
    return _hash(
        value.model_dump(
            mode="json",
            exclude={"consumption_id", "consumed_at", "consumption_hash"},
        )
    )


class TurnoverControlValidationAccessGuard:
    @staticmethod
    def require_authorization_gate(
        *,
        protocol: TurnoverControlValidationProtocol,
        seal: TurnoverControlValidationSeal,
        authorization: TurnoverControlValidationAuthorization,
        current_code_provenance_hash: str,
        current_git_head: str,
    ) -> None:
        if (
            protocol.protocol_hash != compute_protocol_hash(protocol)
            or seal.seal_hash != compute_seal_hash(seal)
            or seal.protocol_hash != protocol.protocol_hash
            or authorization.authorization_hash
            != compute_authorization_hash(authorization)
            or authorization.protocol_hash != protocol.protocol_hash
            or authorization.seal_hash != seal.seal_hash
            or authorization.used_state != "UNUSED"
            or authorization.validation_code_provenance_hash
            != current_code_provenance_hash
            or authorization.initial_git_head != current_git_head
            or authorization.strategy_matrix != protocol.future_strategy_run_matrix
            or authorization.benchmark_matrix != protocol.future_benchmark_matrix
            or authorization.execution_cost_hash != protocol.execution_cost_hash
        ):
            raise ResearchProtocolError("Validation authorization gate differs.")

    @staticmethod
    def require_strategy_access(
        *,
        protocol: TurnoverControlValidationProtocol,
        seal: TurnoverControlValidationSeal,
        authorization: TurnoverControlValidationAuthorization,
        consumption: TurnoverControlValidationAuthorizationConsumption,
        instrument: ValidationInstrument,
        parameter_hash: str,
        role: str,
        current_code_provenance_hash: str,
    ) -> None:
        TurnoverControlValidationAccessGuard._require_consumed(
            protocol=protocol,
            seal=seal,
            authorization=authorization,
            consumption=consumption,
            current_code_provenance_hash=current_code_provenance_hash,
        )
        if parameter_hash == NONSELECTED_PARAMETER_HASH:
            raise ResearchProtocolError("Candidate 50 Validation access is forbidden.")
        expected = {
            COMPARATOR_PARAMETER_HASH: "FIXED_VALIDATION_COMPARATOR",
            SELECTED_PARAMETER_HASH: ("DEVELOPMENT_SELECTED_VALIDATION_CANDIDATE"),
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
    def require_benchmark_access(
        *,
        protocol: TurnoverControlValidationProtocol,
        seal: TurnoverControlValidationSeal,
        authorization: TurnoverControlValidationAuthorization,
        consumption: TurnoverControlValidationAuthorizationConsumption,
        instrument: ValidationInstrument,
        current_code_provenance_hash: str,
    ) -> None:
        TurnoverControlValidationAccessGuard._require_consumed(
            protocol=protocol,
            seal=seal,
            authorization=authorization,
            consumption=consumption,
            current_code_provenance_hash=current_code_provenance_hash,
        )
        if instrument not in authorization.benchmark_matrix:
            raise ResearchProtocolError("Validation benchmark access differs.")

    @staticmethod
    def _require_consumed(
        *,
        protocol: TurnoverControlValidationProtocol,
        seal: TurnoverControlValidationSeal,
        authorization: TurnoverControlValidationAuthorization,
        consumption: TurnoverControlValidationAuthorizationConsumption,
        current_code_provenance_hash: str,
    ) -> None:
        if (
            consumption.authorization_hash != authorization.authorization_hash
            or consumption.protocol_hash != protocol.protocol_hash
            or consumption.seal_hash != seal.seal_hash
            or consumption.state != "CONSUMED_FOR_FORMAL_VALIDATION"
            or consumption.formal_observation_uses != 1
            or consumption.replay_uses != 0
            or authorization.validation_code_provenance_hash
            != current_code_provenance_hash
            or protocol.validation_snapshot_hash != VALIDATION_SNAPSHOT_HASH
        ):
            raise ResearchProtocolError("Consumed Validation authority differs.")


class TurnoverControlValidationEvaluation(DomainModel):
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
    candidate_50_parameter_hash: Sha256Hex
    candidate_50_status: Literal["NOT_AUTHORIZED_FOR_VALIDATION"]
    strategy_version_id: UUID
    runtime: Literal["simple_trend_filter_turnover_hysteresis_target_percent@1.0.0"]
    validation_snapshot_hash: Sha256Hex
    validation_dataset_status: Literal["MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET"]
    validation_classification: Literal["HYPOTHESIS_SPECIFIC_VALIDATION"]
    fixed_variables: tuple[str, ...] = Field(min_length=8)
    formal_strategy_runs: tuple[
        TurnoverValidationStrategyRunFacts,
        TurnoverValidationStrategyRunFacts,
        TurnoverValidationStrategyRunFacts,
        TurnoverValidationStrategyRunFacts,
        TurnoverValidationStrategyRunFacts,
        TurnoverValidationStrategyRunFacts,
    ]
    formal_benchmark_runs: tuple[
        TurnoverValidationBenchmarkRunFacts,
        TurnoverValidationBenchmarkRunFacts,
        TurnoverValidationBenchmarkRunFacts,
    ]
    zero_band_identity: tuple[
        TurnoverValidationZeroBandIdentity,
        TurnoverValidationZeroBandIdentity,
        TurnoverValidationZeroBandIdentity,
    ]
    candidate_deltas: tuple[ResultDelta, ResultDelta, ResultDelta]
    instrument_decisions: tuple[
        TurnoverValidationInstrumentDecision,
        TurnoverValidationInstrumentDecision,
        TurnoverValidationInstrumentDecision,
    ]
    supported_instrument_count: int = Field(ge=0, le=3)
    validation_criterion: Literal[
        "TURNOVER_CONTROL_VALIDATION_CRITERION_PASS",
        "TURNOVER_CONTROL_VALIDATION_CRITERION_FAIL",
        "VALIDATION_BLOCKED_BY_MECHANISM_IMPLEMENTATION_ANOMALY",
    ]
    validation_outcome: ValidationOutcome
    economic_metrics_role: Literal["DESCRIPTIVE_ONLY"]
    benchmark_role: Literal["ECONOMIC_CONTEXT_ONLY"]
    no_rescue_statement: Literal["CANDIDATE_50_UNOBSERVED_AND_NOT_USED_FOR_RESCUE"]
    candidate_50_strategy_runs: Literal[0]
    candidate_50_performance_reads: Literal[0]
    candidate_50_metrics: Literal[0]
    provider_calls: Literal[0]
    observation_state: Literal["OBSERVED_FOR_TURNOVER_CONTROL_VALIDATION"]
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
            (instrument.symbol, value)
            for instrument in VALIDATION_UNIVERSE
            for value in (0, 25)
        )
        actual_matrix = tuple(
            (item.instrument, item.turnover_hysteresis_band_bps)
            for item in self.formal_strategy_runs
        )
        decisions = tuple(item.instrument for item in self.instrument_decisions)
        supported = sum(
            item.claim == "TURNOVER_CONTROL_VALIDATION_CLAIM_SUPPORTED"
            for item in self.instrument_decisions
        )
        outcome = validation_outcome(self.instrument_decisions)
        anomaly = outcome == "VALIDATION_BLOCKED_BY_MECHANISM_IMPLEMENTATION_ANOMALY"
        criterion = (
            "VALIDATION_BLOCKED_BY_MECHANISM_IMPLEMENTATION_ANOMALY"
            if anomaly
            else "TURNOVER_CONTROL_VALIDATION_CRITERION_PASS"
            if supported >= 2
            else "TURNOVER_CONTROL_VALIDATION_CRITERION_FAIL"
        )
        expected_hash = compute_evaluation_hash(self)
        if (
            actual_matrix != expected_matrix
            or tuple(item.instrument for item in self.formal_benchmark_runs)
            != ("SPY", "QQQ", "IWM")
            or tuple(item.instrument for item in self.zero_band_identity)
            != ("SPY", "QQQ", "IWM")
            or decisions != ("SPY", "QQQ", "IWM")
            or self.supported_instrument_count != supported
            or self.validation_criterion != criterion
            or self.validation_outcome != outcome
            or self.hypothesis_hash != HYPOTHESIS_HASH
            or self.ledger_hash != LEDGER_HASH
            or self.semantic_specification_hash != SEMANTIC_SPECIFICATION_HASH
            or self.readiness_amendment_hash != READINESS_AMENDMENT_HASH
            or self.development_protocol_hash != DEVELOPMENT_PROTOCOL_HASH
            or self.development_evaluation_hash != DEVELOPMENT_EVALUATION_HASH
            or self.validation_snapshot_hash != VALIDATION_SNAPSHOT_HASH
            or self.comparator_parameter_hash != COMPARATOR_PARAMETER_HASH
            or self.selected_parameter_hash != SELECTED_PARAMETER_HASH
            or self.candidate_50_parameter_hash != NONSELECTED_PARAMETER_HASH
            or self.strategy_version_id != STRATEGY_VERSION_ID
            or not all(item.passed for item in self.zero_band_identity)
            or self.evaluation_hash != expected_hash
            or self.evaluation_id != uuid5(EVALUATION_NAMESPACE, expected_hash)
        ):
            raise ValueError("Turnover Validation evaluation identity differs.")
        return self


def compute_evaluation_hash(value: TurnoverControlValidationEvaluation) -> str:
    return _hash(
        value.model_dump(mode="json", exclude={"evaluation_id", "evaluation_hash"})
    )


def finalize_evaluation(
    values: dict[str, object],
) -> TurnoverControlValidationEvaluation:
    provisional = TurnoverControlValidationEvaluation.model_construct(
        **cast(Any, values), evaluation_id=UUID(int=0), evaluation_hash="0" * 64
    )
    evaluation_hash = compute_evaluation_hash(provisional)
    return TurnoverControlValidationEvaluation.model_validate(
        {
            **values,
            "evaluation_id": uuid5(EVALUATION_NAMESPACE, evaluation_hash),
            "evaluation_hash": evaluation_hash,
        }
    )


class TurnoverControlValidationObservation(DomainModel):
    observation_version: Literal[1] = OBSERVATION_VERSION
    observation_id: UUID
    observed_at: UtcDateTime
    evaluation_hash: Sha256Hex
    authorization_hash: Sha256Hex
    authorization_consumption_hash: Sha256Hex
    state: Literal["OBSERVED_FOR_TURNOVER_CONTROL_VALIDATION"]
    logical_observation_count: Literal[1]
    observation_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        evaluation: TurnoverControlValidationEvaluation,
        *,
        observed_at: datetime,
    ) -> TurnoverControlValidationObservation:
        values: dict[str, object] = {
            "observed_at": observed_at,
            "evaluation_hash": evaluation.evaluation_hash,
            "authorization_hash": evaluation.authorization_hash,
            "authorization_consumption_hash": (
                evaluation.authorization_consumption_hash
            ),
            "state": "OBSERVED_FOR_TURNOVER_CONTROL_VALIDATION",
            "logical_observation_count": 1,
        }
        provisional = cls.model_construct(
            **cast(Any, values), observation_id=UUID(int=0), observation_hash="0" * 64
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
            raise ValueError("Turnover Validation observation identity differs.")
        return self


def compute_observation_hash(value: TurnoverControlValidationObservation) -> str:
    return _hash(
        value.model_dump(
            mode="json",
            exclude={"observation_id", "observed_at", "observation_hash"},
        )
    )


class TurnoverControlValidationReplay(DomainModel):
    replay_version: Literal[1] = REPLAY_VERSION
    replay_id: UUID
    formal_evaluation_hash: Sha256Hex
    replayed_evaluation_hash: Sha256Hex
    replay_strategy_runs: tuple[
        TurnoverValidationStrategyRunFacts,
        TurnoverValidationStrategyRunFacts,
        TurnoverValidationStrategyRunFacts,
        TurnoverValidationStrategyRunFacts,
        TurnoverValidationStrategyRunFacts,
        TurnoverValidationStrategyRunFacts,
    ]
    replay_benchmark_runs: tuple[
        TurnoverValidationBenchmarkRunFacts,
        TurnoverValidationBenchmarkRunFacts,
        TurnoverValidationBenchmarkRunFacts,
    ]
    result_hashes_equal: Literal[True]
    metrics_hashes_equal: Literal[True]
    decisions_equal: Literal[True]
    outcome_equal: Literal[True]
    evaluation_hash_equal: Literal[True]
    authorization_replay_uses: Literal[0]
    logical_observation_delta: Literal[0]
    candidate_50_runs: Literal[0]
    replay_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_replay(self) -> Self:
        expected = compute_replay_hash(self)
        if (
            self.formal_evaluation_hash != self.replayed_evaluation_hash
            or self.replay_hash != expected
            or self.replay_id != uuid5(REPLAY_NAMESPACE, expected)
        ):
            raise ValueError("Turnover Validation replay differs.")
        return self


def compute_replay_hash(value: TurnoverControlValidationReplay) -> str:
    return _hash(value.model_dump(mode="json", exclude={"replay_id", "replay_hash"}))


def finalize_replay(values: dict[str, object]) -> TurnoverControlValidationReplay:
    provisional = TurnoverControlValidationReplay.model_construct(
        **cast(Any, values), replay_id=UUID(int=0), replay_hash="0" * 64
    )
    replay_hash = compute_replay_hash(provisional)
    return TurnoverControlValidationReplay.model_validate(
        {
            **values,
            "replay_id": uuid5(REPLAY_NAMESPACE, replay_hash),
            "replay_hash": replay_hash,
        }
    )


def result_delta(
    *,
    comparator: TurnoverValidationStrategyRunFacts,
    candidate: TurnoverValidationStrategyRunFacts,
) -> ResultDelta:
    if (
        comparator.instrument != candidate.instrument
        or comparator.turnover_hysteresis_band_bps != 0
        or candidate.turnover_hysteresis_band_bps != 25
    ):
        raise ValueError("Validation delta requires Candidate 25 versus Candidate 0.")
    base_m, item_m = comparator.mechanism, candidate.mechanism
    base_e, item_e = comparator.economic, candidate.economic
    return ResultDelta(
        raw_regime_transition_count=(
            item_m.raw_regime_transition_count - base_m.raw_regime_transition_count
        ),
        round_trip_count=item_m.round_trip_count - base_m.round_trip_count,
        average_holding_duration=(
            item_m.average_holding_duration - base_m.average_holding_duration
        ),
        time_invested=item_m.time_invested - base_m.time_invested,
        average_capital_deployed=(
            item_m.average_capital_deployed - base_m.average_capital_deployed
        ),
        turnover=item_m.turnover - base_m.turnover,
        execution_cost=item_m.execution_cost - base_m.execution_cost,
        total_return=item_e.total_return - base_e.total_return,
        cagr=_optional_delta(item_e.cagr, base_e.cagr),
        max_drawdown=item_e.max_drawdown - base_e.max_drawdown,
        annualized_volatility=(
            item_e.annualized_volatility - base_e.annualized_volatility
        ),
        sharpe_ratio=_optional_delta(item_e.sharpe_ratio, base_e.sharpe_ratio),
        dividend_income=item_e.dividend_income - base_e.dividend_income,
        ending_equity=item_e.ending_equity - base_e.ending_equity,
    )


def sequence_hash(states: tuple[Literal["ON", "OFF"], ...]) -> str:
    return _hash(states)


def _optional_delta(value: Decimal | None, baseline: Decimal | None) -> Decimal | None:
    if value is None or baseline is None:
        return None
    return value - baseline


def _hash(value: object) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()
