"""Immutable M1-26 Holding Constraint Validation protocol contracts."""

from __future__ import annotations

import hashlib
from datetime import date, datetime
from typing import Any, Literal, Self, cast
from uuid import UUID, uuid4, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import GitCommitHex, Sha256Hex
from quantos.core.types import NonNegativeDecimal, UtcDateTime
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.exceptions import ResearchProtocolError
from quantos.research.holding_constraint_development_protocol import ProtocolRange
from quantos.research.holding_constraint_readiness_models import (
    HoldingCounterSemantics,
)

HOLDING_CONSTRAINT_VALIDATION_PROTOCOL_VERSION: Literal[1] = 1
HOLDING_CONSTRAINT_VALIDATION_SEAL_VERSION: Literal[1] = 1
HOLDING_CONSTRAINT_VALIDATION_EXECUTION_AUTHORIZATION_VERSION: Literal[1] = 1
HOLDING_CONSTRAINT_VALIDATION_AUTHORIZATION_VERSION = (
    HOLDING_CONSTRAINT_VALIDATION_EXECUTION_AUTHORIZATION_VERSION
)
PROTOCOL_NAMESPACE = UUID("db6528e2-9939-4f05-8bd0-dd7e82bd27d7")

HYPOTHESIS_1_CLOSURE_HASH = (
    "afcd33caa749a12ae711af83b68294f02efd78ed039d885608ece580c35c1717"
)
READINESS_HASH = "6edfe58c0f101ad25c9c3f6c414126c62a2191fe7d801ec67cd9119ed523f48f"
DEVELOPMENT_PROTOCOL_HASH = (
    "cbb8f1a69b15548154e1d8f73cf6300ca0a52eb252fe5ebfc4a7f6c7e0c29b3e"
)
DEVELOPMENT_EVALUATION_HASH = (
    "c5723fe9dd70671e4e2fd05978054c38ef36755cc811fe5ce096d17117593bd0"
)
HYPOTHESIS_HASH = "a383114b7db79f2c4bcb95066665b9437087da8f11b23386bf4afedcc784c6a2"
LEDGER_HASH = "5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb"
VALIDATION_SNAPSHOT_HASH = (
    "1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6"
)
SELECTED_PARAMETER_HASH = (
    "bdda49a2cfbd8f9c0ffb7f7f7879d1e7429f6cb1ad2c8e5bcd57fcf4c9bbf88a"
)
COMPARATOR_PARAMETER_HASH = (
    "9d5d3c99e4e96e0220383c7fb59360ad7eeac2916c8e69b3a7a0ad2a280039a0"
)
CANDIDATE_3_PARAMETER_HASH = (
    "36aec58c240b81e53450f8a7899a9caf36fcc23f7e8e1199dd89c209028ae763"
)
EXECUTION_COST_HASH = "62610d477ccd0d90910d7a69837a8f4c1257a252685900814f417d9e7a8cd133"
SPY_CANONICAL_V2_HASH = (
    "0b44401739408c82d7dded112a88c4ff553b7326ce444ff6db7c85ce3ed20ec1"
)
FROZEN_VALIDATION_PROTOCOL_HASH = (
    "12476a1528d0f31822873c6bcbba7766d697f93064f348da47478c9c5a9efc7e"
)
FROZEN_VALIDATION_SEAL_HASH = (
    "94d8969ec54791e86bee52d297cd9f3d1de0945fd691b38e7b6c0145a272118b"
)
STRATEGY_VERSION_ID = UUID("18f5c6e1-7c79-45d1-a973-75feeaf8b9ac")
STRATEGY_SPEC_HASH = "06324dcb12796e623de39bfeac0098a4ade8d53b4bf6593c880c459879588ac1"
STRATEGY_CODE_HASH = "15c9e84c9890f37ed922ee9aa2702be2b9ced882ce7caac6e601502155e08bde"
STRATEGY_GIT_COMMIT = "841561f21cbd272157d3bf76598ac7cb04556335"
BENCHMARK_VERSION_ID = UUID("491fb4ce-fa52-4018-964d-43b77c5b13de")
BENCHMARK_SPEC_HASH = "f054e4f42e33ad92b5b42efcd16b28bae1025e24e8cce2e083cce5d18d22bcdb"
BENCHMARK_CODE_HASH = "10b8009676314b5d8ed7967b374dc21dfa787c3883fc39dcd508001f1ef1d106"

MECHANISM_METRICS = (
    "short_cycle_count",
    "short_cycle_ratio",
    "round_trip_count",
    "average_holding_duration",
    "turnover",
    "execution_cost",
    "raw_regime_transition_count",
    "eligible_position_transition_count",
    "time_invested",
    "average_capital_deployed",
    "suppressed_exit_count",
)
ECONOMIC_METRICS = (
    "total_return",
    "cagr",
    "max_drawdown",
    "annualized_volatility",
    "sharpe_ratio",
    "dividend_income",
    "ending_equity",
)


class ValidationInstrument(DomainModel):
    symbol: Literal["SPY", "QQQ", "IWM"]
    exchange: Literal["ARCX", "XNAS"]


VALIDATION_UNIVERSE = (
    ValidationInstrument(symbol="SPY", exchange="ARCX"),
    ValidationInstrument(symbol="QQQ", exchange="XNAS"),
    ValidationInstrument(symbol="IWM", exchange="ARCX"),
)


class ValidationCandidateIdentity(DomainModel):
    minimum_holding_bars: Literal[0, 2, 3]
    parameter_hash: Sha256Hex
    role: Literal[
        "SELECTED_VALIDATION_CANDIDATE",
        "FIXED_BASELINE_COMPARATOR",
        "NOT_AUTHORIZED_FOR_VALIDATION",
    ]

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        expected = {
            "SELECTED_VALIDATION_CANDIDATE": (2, SELECTED_PARAMETER_HASH),
            "FIXED_BASELINE_COMPARATOR": (0, COMPARATOR_PARAMETER_HASH),
            "NOT_AUTHORIZED_FOR_VALIDATION": (3, CANDIDATE_3_PARAMETER_HASH),
        }[self.role]
        if (self.minimum_holding_bars, self.parameter_hash) != expected:
            raise ValueError("Holding Validation candidate identity changed.")
        return self


class ValidationStrategyRunLock(DomainModel):
    instrument: ValidationInstrument
    role: Literal["SELECTED_VALIDATION_CANDIDATE", "FIXED_BASELINE_COMPARATOR"]
    minimum_holding_bars: Literal[0, 2]
    parameter_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_role(self) -> Self:
        expected = (
            (2, SELECTED_PARAMETER_HASH)
            if self.role == "SELECTED_VALIDATION_CANDIDATE"
            else (0, COMPARATOR_PARAMETER_HASH)
        )
        if (self.minimum_holding_bars, self.parameter_hash) != expected:
            raise ValueError("Validation run role and parameter differ.")
        return self


class HoldingConstraintValidationProtocol(DomainModel):
    """Deterministic preregistration that does not authorize execution."""

    protocol_version: Literal[1] = HOLDING_CONSTRAINT_VALIDATION_PROTOCOL_VERSION
    protocol_id: UUID
    hypothesis_1_closure_hash: Sha256Hex
    readiness_hash: Sha256Hex
    development_protocol_hash: Sha256Hex
    development_evaluation_hash: Sha256Hex
    hypothesis_hash: Sha256Hex
    ledger_hash: Sha256Hex
    development_observation_state: Literal[
        "OBSERVED_FOR_HOLDING_CONSTRAINT_DEVELOPMENT"
    ]
    selection_provenance: tuple[str, ...] = Field(min_length=4)
    selected_candidate: ValidationCandidateIdentity
    comparator: ValidationCandidateIdentity
    candidate_3: ValidationCandidateIdentity
    validation_snapshot_hash: Sha256Hex
    validation_state: Literal["NOT_EXECUTED_FOR_HOLDING_CONSTRAINT"]
    universe: tuple[ValidationInstrument, ValidationInstrument, ValidationInstrument]
    validation_range: ProtocolRange
    technical_context_range: ProtocolRange
    strategy_runtime: Literal["simple_trend_filter_min_holding_target_percent@1.0.0"]
    strategy_version_id: UUID
    strategy_version_status: Literal["TESTING"]
    strategy_spec_hash: Sha256Hex
    strategy_code_hash: Sha256Hex
    strategy_git_commit: GitCommitHex
    benchmark_runtime: Literal["fully_invested_buy_and_hold@1.0.0"]
    benchmark_version_id: UUID
    benchmark_spec_hash: Sha256Hex
    benchmark_code_hash: Sha256Hex
    future_strategy_run_matrix: tuple[ValidationStrategyRunLock, ...]
    future_benchmark_instruments: tuple[
        ValidationInstrument, ValidationInstrument, ValidationInstrument
    ]
    independent_capital: Literal["10000 USD per instrument and role"]
    fixed_variables: tuple[str, ...] = Field(min_length=1)
    execution_cost_hash: Sha256Hex
    execution_mode: Literal["NEXT_BAR_CLOSE"]
    position_sizing: Literal["TARGET_PERCENT v1"]
    adjustment: Literal["NONE"]
    corporate_action_accounting: Literal["v1"]
    spy_revision_binding: Literal["SPY 2021-12-17 CASH_DIVIDEND canonical v2"]
    spy_revision_binding_hash: Sha256Hex
    counter_semantics: HoldingCounterSemantics
    exit_gate: Literal["RAW_OFF_EXIT_ELIGIBLE_WHEN_POST_ENTRY_COUNTER_GTE_2"]
    raw_off_to_on_policy: Literal["DISCARD_SUPPRESSED_EXIT_NO_DEFERRED_REQUEST"]
    pending_exit_policy: Literal["SUPPRESSED_EXITS_ARE_NOT_QUEUED"]
    counter_reset_policy: Literal["RESET_AFTER_ACTUAL_FILLED_EXIT"]
    warmup_rules: tuple[str, ...] = Field(min_length=1)
    mechanism_metrics: tuple[str, ...]
    economic_metrics: tuple[str, ...]
    economic_evidence_state: Literal["DESCRIPTIVE_ONLY"]
    whipsaw_definition: Literal["CLOSED_CYCLE_EXIT_WITHIN_5_EVALUATION_BARS"]
    raw_transition_invariance_rule: Literal[
        "SELECTED_AND_COMPARATOR_RAW_TRANSITION_COUNTS_MUST_MATCH_PER_INSTRUMENT"
    ]
    anomaly_rules: tuple[str, ...] = Field(min_length=2)
    per_instrument_criterion: tuple[str, ...] = Field(min_length=5, max_length=5)
    cross_instrument_criterion: Literal[
        "AT_LEAST_2_OF_3_INSTRUMENTS_MUST_SUPPORT_MECHANISM_DIRECTION"
    ]
    validation_decision_states: tuple[
        Literal["MECHANISM_CONFIRMED"],
        Literal["MECHANISM_NOT_CONFIRMED"],
        Literal["VALIDATION_BLOCKED_BY_IMPLEMENTATION_ANOMALY"],
    ]
    economic_override_allowed: Literal[False]
    candidate_3_rescue_prohibited: Literal[True]
    anti_combination_rule: Literal[
        "SIGNAL_PERSISTENCE_COMBINATION_REQUIRES_NEW_PREREGISTERED_HYPOTHESIS"
    ]
    cross_hypothesis_contamination_disclosure: tuple[str, ...] = Field(min_length=4)
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_metadata_count: Literal[0]
    provider_calls: Literal[0]
    development_runs: Literal[0]
    validation_selected_runs: Literal[0]
    validation_comparator_runs: Literal[0]
    validation_benchmark_runs: Literal[0]
    executable: Literal[False]
    code_provenance: str = Field(min_length=1)
    protocol_hash: Sha256Hex

    @classmethod
    def create(cls, *, code_provenance: str) -> HoldingConstraintValidationProtocol:
        selected = ValidationCandidateIdentity(
            minimum_holding_bars=2,
            parameter_hash=SELECTED_PARAMETER_HASH,
            role="SELECTED_VALIDATION_CANDIDATE",
        )
        comparator = ValidationCandidateIdentity(
            minimum_holding_bars=0,
            parameter_hash=COMPARATOR_PARAMETER_HASH,
            role="FIXED_BASELINE_COMPARATOR",
        )
        candidate_3 = ValidationCandidateIdentity(
            minimum_holding_bars=3,
            parameter_hash=CANDIDATE_3_PARAMETER_HASH,
            role="NOT_AUTHORIZED_FOR_VALIDATION",
        )
        matrix = tuple(
            ValidationStrategyRunLock(
                instrument=instrument,
                role="SELECTED_VALIDATION_CANDIDATE",
                minimum_holding_bars=2,
                parameter_hash=SELECTED_PARAMETER_HASH,
            )
            for instrument in VALIDATION_UNIVERSE
        ) + tuple(
            ValidationStrategyRunLock(
                instrument=instrument,
                role="FIXED_BASELINE_COMPARATOR",
                minimum_holding_bars=0,
                parameter_hash=COMPARATOR_PARAMETER_HASH,
            )
            for instrument in VALIDATION_UNIVERSE
        )
        values: dict[str, object] = {
            "protocol_version": 1,
            "hypothesis_1_closure_hash": HYPOTHESIS_1_CLOSURE_HASH,
            "readiness_hash": READINESS_HASH,
            "development_protocol_hash": DEVELOPMENT_PROTOCOL_HASH,
            "development_evaluation_hash": DEVELOPMENT_EVALUATION_HASH,
            "hypothesis_hash": HYPOTHESIS_HASH,
            "ledger_hash": LEDGER_HASH,
            "development_observation_state": (
                "OBSERVED_FOR_HOLDING_CONSTRAINT_DEVELOPMENT"
            ),
            "selection_provenance": (
                "Candidate 2 was supported on 3/3 Development instruments.",
                "Candidate 3 was supported on 2/3 Development instruments.",
                "Both candidates met the preregistered multi-instrument criterion.",
                "The frozen smaller-change preference selected Candidate 2.",
                "Economic results cannot reopen or override selection.",
            ),
            "selected_candidate": selected,
            "comparator": comparator,
            "candidate_3": candidate_3,
            "validation_snapshot_hash": VALIDATION_SNAPSHOT_HASH,
            "validation_state": "NOT_EXECUTED_FOR_HOLDING_CONSTRAINT",
            "universe": VALIDATION_UNIVERSE,
            "validation_range": ProtocolRange(
                start=date(2018, 1, 1), end_exclusive=date(2022, 1, 1)
            ),
            "technical_context_range": ProtocolRange(
                start=date(2017, 12, 1), end_exclusive=date(2018, 1, 1)
            ),
            "strategy_runtime": (
                "simple_trend_filter_min_holding_target_percent@1.0.0"
            ),
            "strategy_version_id": STRATEGY_VERSION_ID,
            "strategy_version_status": "TESTING",
            "strategy_spec_hash": STRATEGY_SPEC_HASH,
            "strategy_code_hash": STRATEGY_CODE_HASH,
            "strategy_git_commit": STRATEGY_GIT_COMMIT,
            "benchmark_runtime": "fully_invested_buy_and_hold@1.0.0",
            "benchmark_version_id": BENCHMARK_VERSION_ID,
            "benchmark_spec_hash": BENCHMARK_SPEC_HASH,
            "benchmark_code_hash": BENCHMARK_CODE_HASH,
            "future_strategy_run_matrix": matrix,
            "future_benchmark_instruments": VALIDATION_UNIVERSE,
            "independent_capital": "10000 USD per instrument and role",
            "fixed_variables": (
                "sma_period=5",
                "target_percent=1",
                "selected minimum_holding_bars=2",
                "comparator minimum_holding_bars=0",
                "initial_cash=10000 USD",
                "commission=0.001 proportional",
                "slippage=5 bps adverse",
                "TARGET_PERCENT v1",
                "NEXT_BAR_CLOSE",
                "Adjustment.NONE",
                "Corporate Action accounting v1",
                "long-only; cash-only; no leverage; no short",
            ),
            "execution_cost_hash": EXECUTION_COST_HASH,
            "execution_mode": "NEXT_BAR_CLOSE",
            "position_sizing": "TARGET_PERCENT v1",
            "adjustment": "NONE",
            "corporate_action_accounting": "v1",
            "spy_revision_binding": ("SPY 2021-12-17 CASH_DIVIDEND canonical v2"),
            "spy_revision_binding_hash": SPY_CANONICAL_V2_HASH,
            "counter_semantics": HoldingCounterSemantics(
                unit="FORMAL_EVALUATION_BARS_WHILE_POSITION_IS_HELD",
                starts_on=(
                    "FIRST_FORMAL_EVALUATION_BAR_AFTER_ENTRY_EXECUTION_COMPLETES"
                ),
                entry_execution_bar_counts=False,
                warmup_bars_count=False,
                calendar_days_count=False,
                execution_delay_adds_holding=False,
                increments_once_per_held_evaluation_bar=True,
            ),
            "exit_gate": "RAW_OFF_EXIT_ELIGIBLE_WHEN_POST_ENTRY_COUNTER_GTE_2",
            "raw_off_to_on_policy": "DISCARD_SUPPRESSED_EXIT_NO_DEFERRED_REQUEST",
            "pending_exit_policy": "SUPPRESSED_EXITS_ARE_NOT_QUEUED",
            "counter_reset_policy": "RESET_AFTER_ACTUAL_FILLED_EXIT",
            "warmup_rules": (
                "2017-12 supplies SMA history only.",
                "Warmup creates no position, counter, suppressed exit, intent, "
                "trade, or metric.",
                "Formal callbacks begin at 2018-01-01.",
            ),
            "mechanism_metrics": MECHANISM_METRICS,
            "economic_metrics": ECONOMIC_METRICS,
            "economic_evidence_state": "DESCRIPTIVE_ONLY",
            "whipsaw_definition": "CLOSED_CYCLE_EXIT_WITHIN_5_EVALUATION_BARS",
            "raw_transition_invariance_rule": (
                "SELECTED_AND_COMPARATOR_RAW_TRANSITION_COUNTS_MUST_MATCH_PER_INSTRUMENT"
            ),
            "anomaly_rules": (
                "Raw transition mismatch blocks the Validation decision.",
                "Selected average holding duration below comparator blocks the "
                "Validation decision.",
            ),
            "per_instrument_criterion": (
                "short_cycle_count <= comparator",
                "short_cycle_ratio <= comparator",
                "turnover <= comparator",
                "execution_cost <= comparator",
                "average_holding_duration >= comparator",
            ),
            "cross_instrument_criterion": (
                "AT_LEAST_2_OF_3_INSTRUMENTS_MUST_SUPPORT_MECHANISM_DIRECTION"
            ),
            "validation_decision_states": (
                "MECHANISM_CONFIRMED",
                "MECHANISM_NOT_CONFIRMED",
                "VALIDATION_BLOCKED_BY_IMPLEMENTATION_ANOMALY",
            ),
            "economic_override_allowed": False,
            "candidate_3_rescue_prohibited": True,
            "anti_combination_rule": (
                "SIGNAL_PERSISTENCE_COMBINATION_REQUIRES_NEW_PREREGISTERED_HYPOTHESIS"
            ),
            "cross_hypothesis_contamination_disclosure": (
                "2018-2021 market history was observed under Hypothesis 1.",
                "The Validation dataset is not globally unseen.",
                "Hypothesis 2 and its Development protocol predate Development "
                "observation.",
                "Candidate 2 was selected before Hypothesis 2 Validation "
                "performance was opened.",
                "This is hypothesis-specific Validation, not a strict untouched "
                "holdout.",
            ),
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "provider_calls": 0,
            "development_runs": 0,
            "validation_selected_runs": 0,
            "validation_comparator_runs": 0,
            "validation_benchmark_runs": 0,
            "executable": False,
            "code_provenance": code_provenance,
        }
        provisional = cls.model_construct(
            **cast(Any, values), protocol_id=UUID(int=0), protocol_hash="0" * 64
        )
        protocol_hash = compute_protocol_hash(provisional)
        return cls.model_validate(
            {
                **values,
                "protocol_id": uuid5(PROTOCOL_NAMESPACE, protocol_hash),
                "protocol_hash": protocol_hash,
            }
        )

    @model_validator(mode="after")
    def validate_protocol(self) -> Self:
        exact = (
            self.hypothesis_1_closure_hash == HYPOTHESIS_1_CLOSURE_HASH
            and self.readiness_hash == READINESS_HASH
            and self.development_protocol_hash == DEVELOPMENT_PROTOCOL_HASH
            and self.development_evaluation_hash == DEVELOPMENT_EVALUATION_HASH
            and self.hypothesis_hash == HYPOTHESIS_HASH
            and self.ledger_hash == LEDGER_HASH
            and self.validation_snapshot_hash == VALIDATION_SNAPSHOT_HASH
            and self.selected_candidate.minimum_holding_bars == 2
            and self.comparator.minimum_holding_bars == 0
            and self.candidate_3.minimum_holding_bars == 3
            and self.strategy_version_id == STRATEGY_VERSION_ID
            and self.strategy_spec_hash == STRATEGY_SPEC_HASH
            and self.strategy_code_hash == STRATEGY_CODE_HASH
            and self.strategy_git_commit == STRATEGY_GIT_COMMIT
            and self.benchmark_version_id == BENCHMARK_VERSION_ID
            and self.benchmark_spec_hash == BENCHMARK_SPEC_HASH
            and self.benchmark_code_hash == BENCHMARK_CODE_HASH
            and self.execution_cost_hash == EXECUTION_COST_HASH
            and self.spy_revision_binding_hash == SPY_CANONICAL_V2_HASH
            and self.universe == VALIDATION_UNIVERSE
            and self.future_benchmark_instruments == VALIDATION_UNIVERSE
            and self.mechanism_metrics == MECHANISM_METRICS
            and self.economic_metrics == ECONOMIC_METRICS
        )
        expected_matrix = tuple(
            (role, instrument.symbol, instrument.exchange, value)
            for role, value in (
                ("SELECTED_VALIDATION_CANDIDATE", 2),
                ("FIXED_BASELINE_COMPARATOR", 0),
            )
            for instrument in VALIDATION_UNIVERSE
        )
        actual_matrix = tuple(
            (
                item.role,
                item.instrument.symbol,
                item.instrument.exchange,
                item.minimum_holding_bars,
            )
            for item in self.future_strategy_run_matrix
        )
        if not exact or actual_matrix != expected_matrix:
            raise ValueError("Holding Validation protocol frozen identity changed.")
        expected_hash = compute_protocol_hash(self)
        if self.protocol_hash != expected_hash:
            raise ValueError("Holding Validation protocol hash is inconsistent.")
        if self.protocol_id != uuid5(PROTOCOL_NAMESPACE, expected_hash):
            raise ValueError("Holding Validation protocol ID is inconsistent.")
        return self


def protocol_document(
    protocol: HoldingConstraintValidationProtocol,
) -> dict[str, object]:
    return protocol.model_dump(mode="json", exclude={"protocol_id", "protocol_hash"})


def compute_protocol_hash(protocol: HoldingConstraintValidationProtocol) -> str:
    return _sha256(protocol_document(protocol))


class HoldingConstraintValidationSeal(DomainModel):
    seal_version: Literal[1] = HOLDING_CONSTRAINT_VALIDATION_SEAL_VERSION
    sealed_at: UtcDateTime
    protocol_hash: Sha256Hex
    validation_snapshot_hash: Sha256Hex
    selected_parameter_hash: Sha256Hex
    comparator_parameter_hash: Sha256Hex
    strategy_version_id: UUID
    universe: tuple[ValidationInstrument, ValidationInstrument, ValidationInstrument]
    validation_range: ProtocolRange
    candidate_3_status: Literal["NOT_AUTHORIZED_FOR_VALIDATION"]
    protocol_state: Literal["VALIDATION_PROTOCOL_SEALED_UNOPENED"]
    first_validation_strategy_bar_consumed: Literal[False]
    execution_authorization_created: Literal[False]
    seal_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        protocol: HoldingConstraintValidationProtocol,
        *,
        sealed_at: datetime,
    ) -> HoldingConstraintValidationSeal:
        values: dict[str, object] = {
            "seal_version": 1,
            "sealed_at": sealed_at,
            "protocol_hash": protocol.protocol_hash,
            "validation_snapshot_hash": protocol.validation_snapshot_hash,
            "selected_parameter_hash": protocol.selected_candidate.parameter_hash,
            "comparator_parameter_hash": protocol.comparator.parameter_hash,
            "strategy_version_id": protocol.strategy_version_id,
            "universe": protocol.universe,
            "validation_range": protocol.validation_range,
            "candidate_3_status": protocol.candidate_3.role,
            "protocol_state": "VALIDATION_PROTOCOL_SEALED_UNOPENED",
            "first_validation_strategy_bar_consumed": False,
            "execution_authorization_created": False,
        }
        provisional = cls.model_construct(**cast(Any, values), seal_hash="0" * 64)
        return cls.model_validate(
            {**values, "seal_hash": compute_seal_hash(provisional)}
        )

    @model_validator(mode="after")
    def validate_seal(self) -> Self:
        if self.seal_hash != compute_seal_hash(self):
            raise ValueError("Holding Validation seal hash is inconsistent.")
        return self


def compute_seal_hash(seal: HoldingConstraintValidationSeal) -> str:
    return _sha256(seal.model_dump(mode="json", exclude={"sealed_at", "seal_hash"}))


class HoldingConstraintValidationExecutionAuthorization(DomainModel):
    """Exact immutable grant required before M1-27 can consume Validation data."""

    authorization_id: UUID
    authorization_version: Literal[1] = (
        HOLDING_CONSTRAINT_VALIDATION_AUTHORIZATION_VERSION
    )
    created_at: UtcDateTime
    hypothesis_hash: Sha256Hex
    readiness_hash: Sha256Hex
    development_protocol_hash: Sha256Hex
    development_evaluation_hash: Sha256Hex
    validation_protocol_hash: Sha256Hex
    validation_seal_hash: Sha256Hex
    validation_snapshot_hash: Sha256Hex
    strategy_version_id: UUID
    selected_parameter_hash: Sha256Hex
    comparator_parameter_hash: Sha256Hex
    candidate_3_parameter_hash: Sha256Hex
    universe: tuple[ValidationInstrument, ValidationInstrument, ValidationInstrument]
    validation_range: ProtocolRange
    selected_matrix: tuple[
        ValidationStrategyRunLock,
        ValidationStrategyRunLock,
        ValidationStrategyRunLock,
    ]
    comparator_matrix: tuple[
        ValidationStrategyRunLock,
        ValidationStrategyRunLock,
        ValidationStrategyRunLock,
    ]
    benchmark_matrix: tuple[
        ValidationInstrument, ValidationInstrument, ValidationInstrument
    ]
    candidate_3_status: Literal["NOT_AUTHORIZED_FOR_VALIDATION"]
    execution_cost_hash: Sha256Hex
    execution_identity: Literal["NEXT_BAR_CLOSE / TARGET_PERCENT_V1"]
    provider_access: Literal["PROHIBITED"]
    signal_persistence_access: Literal["PROHIBITED"]
    year_2027_access: Literal["PROHIBITED"]
    purpose: Literal["HOLDING_CONSTRAINT_VALIDATION_EXECUTION"]
    code_provenance: str = Field(min_length=1)
    authorization_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        protocol: HoldingConstraintValidationProtocol,
        seal: HoldingConstraintValidationSeal,
        *,
        created_at: datetime,
        code_provenance: str,
    ) -> HoldingConstraintValidationExecutionAuthorization:
        if created_at < seal.sealed_at:
            raise ValueError("Execution authorization cannot predate the seal.")
        selected = tuple(
            item
            for item in protocol.future_strategy_run_matrix
            if item.role == "SELECTED_VALIDATION_CANDIDATE"
        )
        comparator = tuple(
            item
            for item in protocol.future_strategy_run_matrix
            if item.role == "FIXED_BASELINE_COMPARATOR"
        )
        values: dict[str, object] = {
            "authorization_id": uuid4(),
            "authorization_version": 1,
            "created_at": created_at,
            "hypothesis_hash": protocol.hypothesis_hash,
            "readiness_hash": protocol.readiness_hash,
            "development_protocol_hash": protocol.development_protocol_hash,
            "development_evaluation_hash": protocol.development_evaluation_hash,
            "validation_protocol_hash": protocol.protocol_hash,
            "validation_seal_hash": seal.seal_hash,
            "validation_snapshot_hash": protocol.validation_snapshot_hash,
            "strategy_version_id": protocol.strategy_version_id,
            "selected_parameter_hash": protocol.selected_candidate.parameter_hash,
            "comparator_parameter_hash": protocol.comparator.parameter_hash,
            "candidate_3_parameter_hash": protocol.candidate_3.parameter_hash,
            "universe": protocol.universe,
            "validation_range": protocol.validation_range,
            "selected_matrix": selected,
            "comparator_matrix": comparator,
            "benchmark_matrix": protocol.future_benchmark_instruments,
            "candidate_3_status": protocol.candidate_3.role,
            "execution_cost_hash": protocol.execution_cost_hash,
            "execution_identity": "NEXT_BAR_CLOSE / TARGET_PERCENT_V1",
            "provider_access": "PROHIBITED",
            "signal_persistence_access": "PROHIBITED",
            "year_2027_access": "PROHIBITED",
            "purpose": "HOLDING_CONSTRAINT_VALIDATION_EXECUTION",
            "code_provenance": code_provenance,
        }
        provisional = cls.model_construct(
            **cast(Any, values), authorization_hash="0" * 64
        )
        return cls.model_validate(
            {**values, "authorization_hash": compute_authorization_hash(provisional)}
        )

    @model_validator(mode="after")
    def validate_authorization(self) -> Self:
        if (
            self.hypothesis_hash != HYPOTHESIS_HASH
            or self.readiness_hash != READINESS_HASH
            or self.development_protocol_hash != DEVELOPMENT_PROTOCOL_HASH
            or self.development_evaluation_hash != DEVELOPMENT_EVALUATION_HASH
            or self.validation_snapshot_hash != VALIDATION_SNAPSHOT_HASH
            or self.strategy_version_id != STRATEGY_VERSION_ID
            or self.selected_parameter_hash != SELECTED_PARAMETER_HASH
            or self.comparator_parameter_hash != COMPARATOR_PARAMETER_HASH
            or self.candidate_3_parameter_hash != CANDIDATE_3_PARAMETER_HASH
            or self.execution_cost_hash != EXECUTION_COST_HASH
            or self.universe != VALIDATION_UNIVERSE
            or self.benchmark_matrix != VALIDATION_UNIVERSE
            or tuple(item.minimum_holding_bars for item in self.selected_matrix)
            != (2, 2, 2)
            or tuple(item.minimum_holding_bars for item in self.comparator_matrix)
            != (0, 0, 0)
            or self.authorization_hash != compute_authorization_hash(self)
        ):
            raise ValueError("Holding Validation authorization scope changed.")
        return self


def compute_authorization_hash(
    authorization: HoldingConstraintValidationExecutionAuthorization,
) -> str:
    return _sha256(
        authorization.model_dump(
            mode="json",
            exclude={"authorization_id", "created_at", "authorization_hash"},
        )
    )


class HoldingConstraintValidationAccessGuard:
    """Require exact Protocol, Seal and future Authorization identities."""

    @staticmethod
    def require_access(
        *,
        protocol: HoldingConstraintValidationProtocol,
        seal: HoldingConstraintValidationSeal | None,
        authorization: HoldingConstraintValidationExecutionAuthorization | None,
        snapshot_hash: str,
        strategy_version_id: UUID,
        parameter_hash: str,
        role: str,
        instrument: ValidationInstrument,
        range_: ProtocolRange,
        access_source: str,
    ) -> None:
        if parameter_hash == CANDIDATE_3_PARAMETER_HASH:
            raise ResearchProtocolError(
                "Candidate 3 is not authorized for Validation rescue."
            )
        expected_role = {
            SELECTED_PARAMETER_HASH: "SELECTED_VALIDATION_CANDIDATE",
            COMPARATOR_PARAMETER_HASH: "FIXED_BASELINE_COMPARATOR",
        }.get(parameter_hash)
        if expected_role is None or role != expected_role:
            raise ResearchProtocolError("Validation parameter or role is unauthorized.")
        if access_source != "SNAPSHOT_ONLY":
            raise ResearchProtocolError("Provider access is prohibited in Validation.")
        if seal is None:
            raise ResearchProtocolError("Validation access requires the exact Seal.")
        if authorization is None:
            raise ResearchProtocolError(
                "Validation access requires exact execution authorization."
            )
        if (
            protocol.protocol_hash != compute_protocol_hash(protocol)
            or seal.seal_hash != compute_seal_hash(seal)
            or authorization.authorization_hash
            != compute_authorization_hash(authorization)
            or authorization.validation_protocol_hash != protocol.protocol_hash
            or authorization.validation_seal_hash != seal.seal_hash
            or snapshot_hash != protocol.validation_snapshot_hash
            or authorization.validation_snapshot_hash != snapshot_hash
            or strategy_version_id != protocol.strategy_version_id
            or authorization.strategy_version_id != strategy_version_id
            or authorization.selected_parameter_hash
            != protocol.selected_candidate.parameter_hash
            or authorization.comparator_parameter_hash
            != protocol.comparator.parameter_hash
            or authorization.candidate_3_parameter_hash
            != protocol.candidate_3.parameter_hash
            or instrument not in protocol.universe
            or authorization.universe != protocol.universe
            or range_ != protocol.validation_range
            or authorization.validation_range != range_
            or seal.protocol_hash != protocol.protocol_hash
            or seal.validation_snapshot_hash != protocol.validation_snapshot_hash
            or seal.selected_parameter_hash
            != protocol.selected_candidate.parameter_hash
            or seal.comparator_parameter_hash != protocol.comparator.parameter_hash
            or seal.strategy_version_id != protocol.strategy_version_id
            or seal.universe != protocol.universe
            or seal.validation_range != protocol.validation_range
            or seal.candidate_3_status != "NOT_AUTHORIZED_FOR_VALIDATION"
            or seal.protocol_state != "VALIDATION_PROTOCOL_SEALED_UNOPENED"
            or seal.first_validation_strategy_bar_consumed
            or authorization.candidate_3_status != "NOT_AUTHORIZED_FOR_VALIDATION"
            or authorization.execution_cost_hash != protocol.execution_cost_hash
            or authorization.execution_identity
            != "NEXT_BAR_CLOSE / TARGET_PERCENT_V1"
            or authorization.provider_access != "PROHIBITED"
            or authorization.signal_persistence_access != "PROHIBITED"
            or authorization.year_2027_access != "PROHIBITED"
            or authorization.purpose != "HOLDING_CONSTRAINT_VALIDATION_EXECUTION"
        ):
            raise ResearchProtocolError("Validation exact authorization differs.")
        matrix = (
            authorization.selected_matrix
            if role == "SELECTED_VALIDATION_CANDIDATE"
            else authorization.comparator_matrix
        )
        if not any(
            item.instrument == instrument and item.parameter_hash == parameter_hash
            for item in matrix
        ):
            raise ResearchProtocolError("Validation run matrix identity differs.")

    @staticmethod
    def require_benchmark_access(
        *,
        protocol: HoldingConstraintValidationProtocol,
        seal: HoldingConstraintValidationSeal,
        authorization: HoldingConstraintValidationExecutionAuthorization,
        snapshot_hash: str,
        strategy_version_id: UUID,
        instrument: ValidationInstrument,
        range_: ProtocolRange,
        access_source: str,
    ) -> None:
        if access_source != "SNAPSHOT_ONLY":
            raise ResearchProtocolError("Provider access is prohibited in Validation.")
        if (
            protocol.protocol_hash != compute_protocol_hash(protocol)
            or seal.seal_hash != compute_seal_hash(seal)
            or authorization.authorization_hash
            != compute_authorization_hash(authorization)
            or authorization.validation_protocol_hash != protocol.protocol_hash
            or authorization.validation_seal_hash != seal.seal_hash
            or snapshot_hash != protocol.validation_snapshot_hash
            or authorization.validation_snapshot_hash != snapshot_hash
            or strategy_version_id != protocol.benchmark_version_id
            or strategy_version_id != BENCHMARK_VERSION_ID
            or authorization.strategy_version_id != protocol.strategy_version_id
            or authorization.selected_parameter_hash
            != protocol.selected_candidate.parameter_hash
            or authorization.comparator_parameter_hash
            != protocol.comparator.parameter_hash
            or authorization.candidate_3_parameter_hash
            != protocol.candidate_3.parameter_hash
            or authorization.universe != protocol.universe
            or authorization.benchmark_matrix != protocol.future_benchmark_instruments
            or instrument not in authorization.benchmark_matrix
            or range_ != protocol.validation_range
            or authorization.validation_range != range_
            or seal.protocol_hash != protocol.protocol_hash
            or seal.validation_snapshot_hash != protocol.validation_snapshot_hash
            or seal.protocol_state != "VALIDATION_PROTOCOL_SEALED_UNOPENED"
            or seal.first_validation_strategy_bar_consumed
            or authorization.candidate_3_status != "NOT_AUTHORIZED_FOR_VALIDATION"
            or authorization.execution_cost_hash != protocol.execution_cost_hash
            or authorization.provider_access != "PROHIBITED"
            or authorization.signal_persistence_access != "PROHIBITED"
            or authorization.year_2027_access != "PROHIBITED"
            or authorization.purpose != "HOLDING_CONSTRAINT_VALIDATION_EXECUTION"
        ):
            raise ResearchProtocolError("Validation benchmark authorization differs.")


class ValidationMechanismFacts(DomainModel):
    short_cycle_count: int = Field(ge=0)
    short_cycle_ratio: NonNegativeDecimal
    average_holding_duration: NonNegativeDecimal
    turnover: NonNegativeDecimal
    execution_cost: NonNegativeDecimal
    raw_regime_transition_count: int = Field(ge=0)


def instrument_validation_decision(
    *, selected: ValidationMechanismFacts, comparator: ValidationMechanismFacts
) -> Literal[
    "VALIDATION_MECHANISM_DIRECTION_SUPPORTED",
    "VALIDATION_MECHANISM_DIRECTION_NOT_SUPPORTED",
    "MECHANISM_IMPLEMENTATION_ANOMALY",
]:
    if (
        selected.raw_regime_transition_count != comparator.raw_regime_transition_count
        or selected.average_holding_duration < comparator.average_holding_duration
    ):
        return "MECHANISM_IMPLEMENTATION_ANOMALY"
    supported = all(
        (
            selected.short_cycle_count <= comparator.short_cycle_count,
            selected.short_cycle_ratio <= comparator.short_cycle_ratio,
            selected.turnover <= comparator.turnover,
            selected.execution_cost <= comparator.execution_cost,
            selected.average_holding_duration >= comparator.average_holding_duration,
        )
    )
    return (
        "VALIDATION_MECHANISM_DIRECTION_SUPPORTED"
        if supported
        else "VALIDATION_MECHANISM_DIRECTION_NOT_SUPPORTED"
    )


def validation_mechanism_decision(
    decisions: tuple[str, str, str],
) -> Literal[
    "MECHANISM_CONFIRMED",
    "MECHANISM_NOT_CONFIRMED",
    "VALIDATION_BLOCKED_BY_IMPLEMENTATION_ANOMALY",
]:
    if "MECHANISM_IMPLEMENTATION_ANOMALY" in decisions:
        return "VALIDATION_BLOCKED_BY_IMPLEMENTATION_ANOMALY"
    supported = sum(
        item == "VALIDATION_MECHANISM_DIRECTION_SUPPORTED" for item in decisions
    )
    return "MECHANISM_CONFIRMED" if supported >= 2 else "MECHANISM_NOT_CONFIRMED"


def _sha256(document: object) -> str:
    return hashlib.sha256(canonical_json_bytes(document)).hexdigest()
