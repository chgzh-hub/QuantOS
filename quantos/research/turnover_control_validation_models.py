"""Immutable M1-37 Turnover Control Validation protocol contracts."""

from __future__ import annotations

import hashlib
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal, Self, cast
from uuid import UUID, uuid4, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import GitCommitHex, Sha256Hex
from quantos.core.types import UtcDateTime
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.exceptions import ResearchProtocolError
from quantos.research.turnover_control_development_protocol import ProtocolRange

TURNOVER_CONTROL_VALIDATION_PROTOCOL_VERSION: Literal[1] = 1
TURNOVER_CONTROL_VALIDATION_SEAL_VERSION: Literal[1] = 1
TURNOVER_CONTROL_VALIDATION_AUTHORIZATION_VERSION: Literal[1] = 1
PROTOCOL_NAMESPACE = UUID("9d7ff15d-9d80-51c6-ad55-1f5ab6185c55")

HYPOTHESIS_HASH = "a63b046fbf587a0a9f2aa6fbd9214397a2e869b863306bc80017a7a4c06c92e8"
LEDGER_HASH = "5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb"
SEMANTIC_SPECIFICATION_HASH = (
    "128c0e40988fcb88c0a7e25654ac29d2538d868aa01a9bbb3794aaed8aa49cc1"
)
READINESS_AMENDMENT_HASH = (
    "219221d4ebb8c8bcecbd4f447d3a6995b48da8aac00e93fcbfaab49311518d95"
)
DEVELOPMENT_PROTOCOL_HASH = (
    "b7813f6549d535e7e3f13dde778fda9694999ceb29286eee0d789c1815b8dd9b"
)
DEVELOPMENT_EVALUATION_HASH = (
    "bb268dd473fe35816dbe6dc50f65e18505ffc75053004f9bc07545b417844166"
)
VALIDATION_SNAPSHOT_HASH = (
    "1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6"
)
COMPARATOR_PARAMETER_HASH = (
    "c903d37ef5108ce32bfd4698fb46f2a2db3c5c86398a7ec82deb7a37d24004df"
)
SELECTED_PARAMETER_HASH = (
    "249fd9a4beaab7f8bb5fbe19ae0d2472020a6ea7ecaf5409feb881cc8c49bcce"
)
NONSELECTED_PARAMETER_HASH = (
    "afd20bf352c41409ab0fdcd155be7892cc927f6a0d597fdc1480fd670d159d06"
)
EXECUTION_COST_HASH = "62610d477ccd0d90910d7a69837a8f4c1257a252685900814f417d9e7a8cd133"
STRATEGY_VERSION_ID = UUID("b4b43e24-dd93-4d8b-aca9-f8839b1dd23d")
STRATEGY_SPEC_HASH = "b9f5d7bf5ecd90e8e5e3aed2b184e5b9e1aa5fde55b5b4b406d01cf81c0d08ea"
STRATEGY_CODE_HASH = "33f514c3907a6d16b530b29b254143f5104bc419760650bda8e486380462af01"
STRATEGY_GIT_COMMIT = "466f875486d4f7528191d4f5d25850bda476e955"
BENCHMARK_VERSION_ID = UUID("491fb4ce-fa52-4018-964d-43b77c5b13de")
BENCHMARK_SPEC_HASH = "f054e4f42e33ad92b5b42efcd16b28bae1025e24e8cce2e083cce5d18d22bcdb"
BENCHMARK_CODE_HASH = "10b8009676314b5d8ed7967b374dc21dfa787c3883fc39dcd508001f1ef1d106"

PRIMARY_VALIDATION_METRICS = (
    "raw_regime_transition_count",
    "off_to_on_transition_count",
    "on_to_off_transition_count",
    "round_trip_count",
    "average_holding_duration",
    "time_invested",
    "average_capital_deployed",
    "turnover",
    "execution_cost",
)
ECONOMIC_METRICS = (
    "total_return",
    "CAGR",
    "max_drawdown",
    "annualized_volatility",
    "Sharpe",
    "dividend_income",
    "ending_equity",
)

Instrument = Literal["SPY", "QQQ", "IWM"]
Candidate = Literal[0, 25, 50]
StrategyRole = Literal[
    "FIXED_VALIDATION_COMPARATOR",
    "DEVELOPMENT_SELECTED_VALIDATION_CANDIDATE",
]
InstrumentDecision = Literal[
    "TURNOVER_CONTROL_VALIDATION_CLAIM_SUPPORTED",
    "TURNOVER_CONTROL_VALIDATION_CLAIM_NOT_SUPPORTED",
    "MECHANISM_IMPLEMENTATION_ANOMALY",
]
ValidationOutcome = Literal[
    "MECHANISM_CONFIRMED",
    "MECHANISM_NOT_CONFIRMED",
    "VALIDATION_BLOCKED_BY_MECHANISM_IMPLEMENTATION_ANOMALY",
]


class ValidationInstrument(DomainModel):
    symbol: Instrument
    exchange: Literal["ARCX", "XNAS"]


VALIDATION_UNIVERSE = (
    ValidationInstrument(symbol="SPY", exchange="ARCX"),
    ValidationInstrument(symbol="QQQ", exchange="XNAS"),
    ValidationInstrument(symbol="IWM", exchange="ARCX"),
)


class ValidationCandidateIdentity(DomainModel):
    turnover_hysteresis_band_bps: Candidate
    parameter_hash: Sha256Hex
    development_support_count: int = Field(ge=0, le=3)
    development_status: Literal[
        "FIXED_COMPARATOR",
        "DEVELOPMENT_SELECTED_FOR_VALIDATION",
        "DEVELOPMENT_SUPPORTED_NOT_SELECTED",
    ]
    validation_status: Literal[
        "FIXED_VALIDATION_COMPARATOR",
        "AUTHORIZED_CANDIDATE_PENDING_EXECUTION_AUTHORIZATION",
        "NOT_AUTHORIZED_FOR_VALIDATION",
    ]

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        expected = {
            0: (
                COMPARATOR_PARAMETER_HASH,
                0,
                "FIXED_COMPARATOR",
                "FIXED_VALIDATION_COMPARATOR",
            ),
            25: (
                SELECTED_PARAMETER_HASH,
                3,
                "DEVELOPMENT_SELECTED_FOR_VALIDATION",
                "AUTHORIZED_CANDIDATE_PENDING_EXECUTION_AUTHORIZATION",
            ),
            50: (
                NONSELECTED_PARAMETER_HASH,
                3,
                "DEVELOPMENT_SUPPORTED_NOT_SELECTED",
                "NOT_AUTHORIZED_FOR_VALIDATION",
            ),
        }[self.turnover_hysteresis_band_bps]
        actual = (
            self.parameter_hash,
            self.development_support_count,
            self.development_status,
            self.validation_status,
        )
        if actual != expected:
            raise ValueError("Turnover Validation candidate identity changed.")
        return self


class ValidationStrategyRunLock(DomainModel):
    instrument: ValidationInstrument
    role: StrategyRole
    turnover_hysteresis_band_bps: Literal[0, 25]
    parameter_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_role(self) -> Self:
        expected = (
            (0, COMPARATOR_PARAMETER_HASH)
            if self.role == "FIXED_VALIDATION_COMPARATOR"
            else (25, SELECTED_PARAMETER_HASH)
        )
        if (self.turnover_hysteresis_band_bps, self.parameter_hash) != expected:
            raise ValueError("Validation matrix role and candidate differ.")
        return self


class TurnoverValidationMechanismFacts(DomainModel):
    raw_regime_transition_count: int = Field(ge=0)
    off_to_on_transition_count: int = Field(ge=0)
    on_to_off_transition_count: int = Field(ge=0)
    turnover: Decimal = Field(ge=Decimal("0"))
    execution_cost: Decimal = Field(ge=Decimal("0"))

    @model_validator(mode="after")
    def validate_decomposition(self) -> Self:
        if (
            self.off_to_on_transition_count + self.on_to_off_transition_count
            != self.raw_regime_transition_count
        ):
            raise ValueError("Directional transitions do not sum to raw transitions.")
        return self

    @property
    def direction_integrity(self) -> bool:
        return (
            abs(self.off_to_on_transition_count - self.on_to_off_transition_count) <= 1
        )


def instrument_validation_decision(
    *,
    candidate: TurnoverValidationMechanismFacts,
    comparator: TurnoverValidationMechanismFacts,
    candidate_return: Decimal | None = None,
    candidate_sharpe: Decimal | None = None,
    benchmark_return: Decimal | None = None,
) -> InstrumentDecision:
    """Apply only the preregistered mechanism claim; economics are ignored."""
    del candidate_return, candidate_sharpe, benchmark_return
    anomaly = (
        not candidate.direction_integrity
        or not comparator.direction_integrity
        or (
            comparator.raw_regime_transition_count > 0
            and candidate.raw_regime_transition_count
            > comparator.raw_regime_transition_count
        )
    )
    if anomaly:
        return "MECHANISM_IMPLEMENTATION_ANOMALY"
    if (
        candidate.turnover < comparator.turnover
        and candidate.execution_cost < comparator.execution_cost
    ):
        return "TURNOVER_CONTROL_VALIDATION_CLAIM_SUPPORTED"
    return "TURNOVER_CONTROL_VALIDATION_CLAIM_NOT_SUPPORTED"


def validation_outcome(
    decisions: tuple[InstrumentDecision, InstrumentDecision, InstrumentDecision],
) -> ValidationOutcome:
    if "MECHANISM_IMPLEMENTATION_ANOMALY" in decisions:
        return "VALIDATION_BLOCKED_BY_MECHANISM_IMPLEMENTATION_ANOMALY"
    supported = sum(
        item == "TURNOVER_CONTROL_VALIDATION_CLAIM_SUPPORTED" for item in decisions
    )
    return "MECHANISM_CONFIRMED" if supported >= 2 else "MECHANISM_NOT_CONFIRMED"


class TurnoverControlValidationProtocol(DomainModel):
    """Deterministic M1-37 preregistration that cannot execute Validation."""

    protocol_version: Literal[1] = TURNOVER_CONTROL_VALIDATION_PROTOCOL_VERSION
    protocol_id: UUID
    hypothesis_name: Literal["Turnover Control"]
    hypothesis_hash: Sha256Hex
    ledger_hash: Sha256Hex
    semantic_specification_hash: Sha256Hex
    readiness_amendment_hash: Sha256Hex
    development_protocol_hash: Sha256Hex
    development_evaluation_hash: Sha256Hex
    development_observation_state: Literal["OBSERVED_FOR_TURNOVER_CONTROL_DEVELOPMENT"]
    development_logical_observations: Literal[1]
    selected_candidate: ValidationCandidateIdentity
    comparator: ValidationCandidateIdentity
    nonselected_candidate: ValidationCandidateIdentity
    validation_candidate_set: tuple[Literal[0], Literal[25]]
    candidate_expansion_prohibited: Literal[True]
    candidate_50_rescue_prohibited: Literal[True]
    strategy_runtime: Literal[
        "simple_trend_filter_turnover_hysteresis_target_percent@1.0.0"
    ]
    strategy_version_id: UUID
    strategy_version_status: Literal["TESTING"]
    strategy_spec_hash: Sha256Hex
    strategy_code_hash: Sha256Hex
    strategy_git_commit: GitCommitHex
    mechanism_type: Literal["SYMMETRIC_SMA_HYSTERESIS_BAND"]
    changed_dimension: Literal["turnover_hysteresis_band_bps"]
    sma_period: Literal[5]
    comparator_upper_threshold: Literal["visible_SMA5"]
    comparator_lower_threshold: Literal["visible_SMA5"]
    candidate_upper_threshold: Literal['visible_SMA5 * Decimal("1.0025")']
    candidate_lower_threshold: Literal['visible_SMA5 * Decimal("0.9975")']
    off_rule: Literal["CLOSE_STRICTLY_ABOVE_UPPER_TRANSITIONS_TO_ON"]
    on_rule: Literal["CLOSE_AT_OR_BELOW_LOWER_TRANSITIONS_TO_OFF"]
    equality_semantics: Literal[
        "UPPER_EQUALITY_STAYS_OFF_LOWER_EQUALITY_TRANSITIONS_OFF"
    ]
    initial_regime_state: Literal["OFF"]
    warmup_state_advance: Literal[False]
    on_target_percent: Literal[1]
    off_target_percent: Literal[0]
    previous_regime_state_only: Literal[True]
    anti_combination_constraints: tuple[str, ...] = Field(min_length=7)
    execution_mode: Literal["NEXT_BAR_CLOSE"]
    position_sizing: Literal["TARGET_PERCENT v1"]
    execution_cost_hash: Sha256Hex
    adjustment: Literal["NONE"]
    corporate_action_accounting: Literal["v1"]
    independent_capital: Literal["10000 USD per instrument and role"]
    portfolio_constraints: tuple[str, ...] = Field(min_length=4, max_length=4)
    validation_snapshot_hash: Sha256Hex
    validation_range: ProtocolRange
    technical_context_range: ProtocolRange
    validation_dataset_status: Literal["MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET"]
    validation_classification: Literal["HYPOTHESIS_SPECIFIC_VALIDATION"]
    contamination_disclosure: tuple[str, ...] = Field(min_length=5)
    universe: tuple[ValidationInstrument, ValidationInstrument, ValidationInstrument]
    future_strategy_run_matrix: tuple[ValidationStrategyRunLock, ...] = Field(
        min_length=6, max_length=6
    )
    benchmark_runtime: Literal["fully_invested_buy_and_hold@1.0.0"]
    benchmark_version_id: UUID
    benchmark_spec_hash: Sha256Hex
    benchmark_code_hash: Sha256Hex
    future_benchmark_matrix: tuple[
        ValidationInstrument, ValidationInstrument, ValidationInstrument
    ]
    primary_validation_metrics: tuple[str, ...]
    economic_metrics: tuple[str, ...]
    economic_metrics_role: Literal["DESCRIPTIVE_ONLY"]
    zero_band_guard: Literal[
        "COMPARATOR_COMPLETE_RAW_REGIME_SEQUENCE_MUST_MATCH_SMA5_BASELINE"
    ]
    mechanism_sanity_rule: Literal[
        "CANDIDATE_TRANSITIONS_MUST_NOT_EXCEED_NONZERO_COMPARATOR_TRANSITIONS"
    ]
    directional_integrity_rule: Literal["ABS_OFF_TO_ON_MINUS_ON_TO_OFF_LTE_1"]
    transition_decomposition_rule: Literal["RAW_EQUALS_OFF_TO_ON_PLUS_ON_TO_OFF"]
    turnover_criterion: Literal["candidate25 turnover < candidate0 turnover"]
    execution_cost_criterion: Literal[
        "candidate25 execution_cost < candidate0 execution_cost"
    ]
    per_instrument_criterion: Literal[
        "NO_ANOMALY_AND_STRICT_TURNOVER_AND_STRICT_COST_REDUCTION"
    ]
    minimum_supporting_instruments: Literal[2]
    pass_outcome: Literal["MECHANISM_CONFIRMED"]
    fail_outcome: Literal["MECHANISM_NOT_CONFIRMED"]
    anomaly_outcome: Literal["VALIDATION_BLOCKED_BY_MECHANISM_IMPLEMENTATION_ANOMALY"]
    no_rescue_rule: Literal[
        "CANDIDATE_25_FAILURE_MUST_NOT_TRIGGER_CANDIDATE_50_OR_NEW_CANDIDATES"
    ]
    economic_override_allowed: Literal[False]
    benchmark_role: Literal["ECONOMIC_CONTEXT_ONLY"]
    authorization_required_before_first_performance_bar: Literal[True]
    authorization_single_use: Literal[True]
    replay_consumes_second_authorization: Literal[False]
    future_replay_strategy_runs: Literal[6]
    future_replay_benchmark_runs: Literal[3]
    current_strategy_runs: Literal[0]
    current_benchmark_runs: Literal[0]
    backtest_delta: Literal[0]
    metrics_delta: Literal[0]
    provider_calls: Literal[0]
    snapshot_delta: Literal[0]
    strategy_version_delta: Literal[0]
    approval_delta: Literal[0]
    production_delta: Literal[0]
    validation_performance_access: Literal[0]
    validation_observation_count: Literal[0]
    authorization_issued: Literal[False]
    executable: Literal[False]
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_metadata_count: Literal[0]
    code_provenance: str = Field(min_length=1)
    protocol_hash: Sha256Hex

    @classmethod
    def create(cls, *, code_provenance: str) -> TurnoverControlValidationProtocol:
        comparator = ValidationCandidateIdentity(
            turnover_hysteresis_band_bps=0,
            parameter_hash=COMPARATOR_PARAMETER_HASH,
            development_support_count=0,
            development_status="FIXED_COMPARATOR",
            validation_status="FIXED_VALIDATION_COMPARATOR",
        )
        selected = ValidationCandidateIdentity(
            turnover_hysteresis_band_bps=25,
            parameter_hash=SELECTED_PARAMETER_HASH,
            development_support_count=3,
            development_status="DEVELOPMENT_SELECTED_FOR_VALIDATION",
            validation_status="AUTHORIZED_CANDIDATE_PENDING_EXECUTION_AUTHORIZATION",
        )
        nonselected = ValidationCandidateIdentity(
            turnover_hysteresis_band_bps=50,
            parameter_hash=NONSELECTED_PARAMETER_HASH,
            development_support_count=3,
            development_status="DEVELOPMENT_SUPPORTED_NOT_SELECTED",
            validation_status="NOT_AUTHORIZED_FOR_VALIDATION",
        )
        matrix = tuple(
            ValidationStrategyRunLock(
                instrument=instrument,
                role=cast(StrategyRole, role),
                turnover_hysteresis_band_bps=cast(Literal[0, 25], value),
                parameter_hash=parameter_hash,
            )
            for instrument in VALIDATION_UNIVERSE
            for role, value, parameter_hash in (
                (
                    "FIXED_VALIDATION_COMPARATOR",
                    0,
                    COMPARATOR_PARAMETER_HASH,
                ),
                (
                    "DEVELOPMENT_SELECTED_VALIDATION_CANDIDATE",
                    25,
                    SELECTED_PARAMETER_HASH,
                ),
            )
        )
        values: dict[str, object] = {
            "hypothesis_name": "Turnover Control",
            "hypothesis_hash": HYPOTHESIS_HASH,
            "ledger_hash": LEDGER_HASH,
            "semantic_specification_hash": SEMANTIC_SPECIFICATION_HASH,
            "readiness_amendment_hash": READINESS_AMENDMENT_HASH,
            "development_protocol_hash": DEVELOPMENT_PROTOCOL_HASH,
            "development_evaluation_hash": DEVELOPMENT_EVALUATION_HASH,
            "development_observation_state": (
                "OBSERVED_FOR_TURNOVER_CONTROL_DEVELOPMENT"
            ),
            "development_logical_observations": 1,
            "selected_candidate": selected,
            "comparator": comparator,
            "nonselected_candidate": nonselected,
            "validation_candidate_set": (0, 25),
            "candidate_expansion_prohibited": True,
            "candidate_50_rescue_prohibited": True,
            "strategy_runtime": (
                "simple_trend_filter_turnover_hysteresis_target_percent@1.0.0"
            ),
            "strategy_version_id": STRATEGY_VERSION_ID,
            "strategy_version_status": "TESTING",
            "strategy_spec_hash": STRATEGY_SPEC_HASH,
            "strategy_code_hash": STRATEGY_CODE_HASH,
            "strategy_git_commit": STRATEGY_GIT_COMMIT,
            "mechanism_type": "SYMMETRIC_SMA_HYSTERESIS_BAND",
            "changed_dimension": "turnover_hysteresis_band_bps",
            "sma_period": 5,
            "comparator_upper_threshold": "visible_SMA5",
            "comparator_lower_threshold": "visible_SMA5",
            "candidate_upper_threshold": 'visible_SMA5 * Decimal("1.0025")',
            "candidate_lower_threshold": 'visible_SMA5 * Decimal("0.9975")',
            "off_rule": "CLOSE_STRICTLY_ABOVE_UPPER_TRANSITIONS_TO_ON",
            "on_rule": "CLOSE_AT_OR_BELOW_LOWER_TRANSITIONS_TO_OFF",
            "equality_semantics": (
                "UPPER_EQUALITY_STAYS_OFF_LOWER_EQUALITY_TRANSITIONS_OFF"
            ),
            "initial_regime_state": "OFF",
            "warmup_state_advance": False,
            "on_target_percent": 1,
            "off_target_percent": 0,
            "previous_regime_state_only": True,
            "anti_combination_constraints": (
                "signal_persistence=DISABLED",
                "holding_constraint=DISABLED",
                "exposure_control=DISABLED",
                "cooldown=DISABLED",
                "rebalance_frequency_control=DISABLED",
                "cost_dependency=NONE",
                "portfolio_state_dependency=NONE",
            ),
            "execution_mode": "NEXT_BAR_CLOSE",
            "position_sizing": "TARGET_PERCENT v1",
            "execution_cost_hash": EXECUTION_COST_HASH,
            "adjustment": "NONE",
            "corporate_action_accounting": "v1",
            "independent_capital": "10000 USD per instrument and role",
            "portfolio_constraints": (
                "long-only",
                "cash-only",
                "no leverage",
                "no short",
            ),
            "validation_snapshot_hash": VALIDATION_SNAPSHOT_HASH,
            "validation_range": ProtocolRange(
                start=date(2018, 1, 1), end_exclusive=date(2022, 1, 1)
            ),
            "technical_context_range": ProtocolRange(
                start=date(2017, 12, 1), end_exclusive=date(2018, 1, 1)
            ),
            "validation_dataset_status": (
                "MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET"
            ),
            "validation_classification": "HYPOTHESIS_SPECIFIC_VALIDATION",
            "contamination_disclosure": (
                "2010-2017 was observed by Hypotheses 1, 2, 3, and H4 Development.",
                "2018-2021 was observed by Hypotheses 1 and 2.",
                "Hypothesis 3 Validation was not executed.",
                "Hypothesis 4 Validation is sealed but unopened.",
                "2025 is consumed; 2026 is contaminated/partially evaluated.",
            ),
            "universe": VALIDATION_UNIVERSE,
            "future_strategy_run_matrix": matrix,
            "benchmark_runtime": "fully_invested_buy_and_hold@1.0.0",
            "benchmark_version_id": BENCHMARK_VERSION_ID,
            "benchmark_spec_hash": BENCHMARK_SPEC_HASH,
            "benchmark_code_hash": BENCHMARK_CODE_HASH,
            "future_benchmark_matrix": VALIDATION_UNIVERSE,
            "primary_validation_metrics": PRIMARY_VALIDATION_METRICS,
            "economic_metrics": ECONOMIC_METRICS,
            "economic_metrics_role": "DESCRIPTIVE_ONLY",
            "zero_band_guard": (
                "COMPARATOR_COMPLETE_RAW_REGIME_SEQUENCE_MUST_MATCH_SMA5_BASELINE"
            ),
            "mechanism_sanity_rule": (
                "CANDIDATE_TRANSITIONS_MUST_NOT_EXCEED_NONZERO_COMPARATOR_TRANSITIONS"
            ),
            "directional_integrity_rule": "ABS_OFF_TO_ON_MINUS_ON_TO_OFF_LTE_1",
            "transition_decomposition_rule": "RAW_EQUALS_OFF_TO_ON_PLUS_ON_TO_OFF",
            "turnover_criterion": "candidate25 turnover < candidate0 turnover",
            "execution_cost_criterion": (
                "candidate25 execution_cost < candidate0 execution_cost"
            ),
            "per_instrument_criterion": (
                "NO_ANOMALY_AND_STRICT_TURNOVER_AND_STRICT_COST_REDUCTION"
            ),
            "minimum_supporting_instruments": 2,
            "pass_outcome": "MECHANISM_CONFIRMED",
            "fail_outcome": "MECHANISM_NOT_CONFIRMED",
            "anomaly_outcome": (
                "VALIDATION_BLOCKED_BY_MECHANISM_IMPLEMENTATION_ANOMALY"
            ),
            "no_rescue_rule": (
                "CANDIDATE_25_FAILURE_MUST_NOT_TRIGGER_CANDIDATE_50_OR_NEW_CANDIDATES"
            ),
            "economic_override_allowed": False,
            "benchmark_role": "ECONOMIC_CONTEXT_ONLY",
            "authorization_required_before_first_performance_bar": True,
            "authorization_single_use": True,
            "replay_consumes_second_authorization": False,
            "future_replay_strategy_runs": 6,
            "future_replay_benchmark_runs": 3,
            "current_strategy_runs": 0,
            "current_benchmark_runs": 0,
            "backtest_delta": 0,
            "metrics_delta": 0,
            "provider_calls": 0,
            "snapshot_delta": 0,
            "strategy_version_delta": 0,
            "approval_delta": 0,
            "production_delta": 0,
            "validation_performance_access": 0,
            "validation_observation_count": 0,
            "authorization_issued": False,
            "executable": False,
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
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
        expected_matrix = tuple(
            (instrument.symbol, value)
            for instrument in VALIDATION_UNIVERSE
            for value in (0, 25)
        )
        actual_matrix = tuple(
            (item.instrument.symbol, item.turnover_hysteresis_band_bps)
            for item in self.future_strategy_run_matrix
        )
        exact = (
            self.hypothesis_hash == HYPOTHESIS_HASH
            and self.ledger_hash == LEDGER_HASH
            and self.semantic_specification_hash == SEMANTIC_SPECIFICATION_HASH
            and self.readiness_amendment_hash == READINESS_AMENDMENT_HASH
            and self.development_protocol_hash == DEVELOPMENT_PROTOCOL_HASH
            and self.development_evaluation_hash == DEVELOPMENT_EVALUATION_HASH
            and self.validation_snapshot_hash == VALIDATION_SNAPSHOT_HASH
            and self.strategy_version_id == STRATEGY_VERSION_ID
            and self.strategy_spec_hash == STRATEGY_SPEC_HASH
            and self.strategy_code_hash == STRATEGY_CODE_HASH
            and self.strategy_git_commit == STRATEGY_GIT_COMMIT
            and self.benchmark_version_id == BENCHMARK_VERSION_ID
            and self.benchmark_spec_hash == BENCHMARK_SPEC_HASH
            and self.benchmark_code_hash == BENCHMARK_CODE_HASH
            and self.execution_cost_hash == EXECUTION_COST_HASH
            and self.validation_candidate_set == (0, 25)
            and self.selected_candidate.turnover_hysteresis_band_bps == 25
            and self.comparator.turnover_hysteresis_band_bps == 0
            and self.nonselected_candidate.turnover_hysteresis_band_bps == 50
            and self.universe == VALIDATION_UNIVERSE
            and self.future_benchmark_matrix == VALIDATION_UNIVERSE
            and actual_matrix == expected_matrix
            and self.primary_validation_metrics == PRIMARY_VALIDATION_METRICS
            and self.economic_metrics == ECONOMIC_METRICS
            and self.validation_range
            == ProtocolRange(start=date(2018, 1, 1), end_exclusive=date(2022, 1, 1))
            and self.technical_context_range
            == ProtocolRange(start=date(2017, 12, 1), end_exclusive=date(2018, 1, 1))
        )
        if not exact:
            raise ValueError("Turnover Validation protocol frozen identity changed.")
        expected_hash = compute_protocol_hash(self)
        if self.protocol_hash != expected_hash:
            raise ValueError("Turnover Validation protocol hash is inconsistent.")
        if self.protocol_id != uuid5(PROTOCOL_NAMESPACE, expected_hash):
            raise ValueError("Turnover Validation protocol ID is inconsistent.")
        return self


def protocol_document(protocol: TurnoverControlValidationProtocol) -> dict[str, object]:
    return protocol.model_dump(mode="json", exclude={"protocol_id", "protocol_hash"})


def compute_protocol_hash(protocol: TurnoverControlValidationProtocol) -> str:
    return hashlib.sha256(canonical_json_bytes(protocol_document(protocol))).hexdigest()


class TurnoverControlValidationSeal(DomainModel):
    seal_version: Literal[1] = TURNOVER_CONTROL_VALIDATION_SEAL_VERSION
    sealed_at: UtcDateTime
    protocol_hash: Sha256Hex
    validation_snapshot_hash: Sha256Hex
    selected_parameter_hash: Sha256Hex
    comparator_parameter_hash: Sha256Hex
    nonselected_parameter_hash: Sha256Hex
    nonselected_status: Literal["NOT_AUTHORIZED_FOR_VALIDATION"]
    strategy_version_id: UUID
    runtime: Literal["simple_trend_filter_turnover_hysteresis_target_percent@1.0.0"]
    execution_cost_hash: Sha256Hex
    future_strategy_run_matrix: tuple[ValidationStrategyRunLock, ...]
    future_benchmark_matrix: tuple[
        ValidationInstrument, ValidationInstrument, ValidationInstrument
    ]
    authorization_state: Literal["NOT_ISSUED"]
    protocol_state: Literal["VALIDATION_PROTOCOL_SEALED_UNOPENED"]
    first_validation_performance_bar_consumed: Literal[False]
    validation_observation_count: Literal[0]
    seal_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        protocol: TurnoverControlValidationProtocol,
        *,
        sealed_at: datetime,
    ) -> TurnoverControlValidationSeal:
        values: dict[str, object] = {
            "sealed_at": sealed_at,
            "protocol_hash": protocol.protocol_hash,
            "validation_snapshot_hash": protocol.validation_snapshot_hash,
            "selected_parameter_hash": protocol.selected_candidate.parameter_hash,
            "comparator_parameter_hash": protocol.comparator.parameter_hash,
            "nonselected_parameter_hash": (
                protocol.nonselected_candidate.parameter_hash
            ),
            "nonselected_status": (protocol.nonselected_candidate.validation_status),
            "strategy_version_id": protocol.strategy_version_id,
            "runtime": protocol.strategy_runtime,
            "execution_cost_hash": protocol.execution_cost_hash,
            "future_strategy_run_matrix": protocol.future_strategy_run_matrix,
            "future_benchmark_matrix": protocol.future_benchmark_matrix,
            "authorization_state": "NOT_ISSUED",
            "protocol_state": "VALIDATION_PROTOCOL_SEALED_UNOPENED",
            "first_validation_performance_bar_consumed": False,
            "validation_observation_count": 0,
        }
        provisional = cls.model_construct(**cast(Any, values), seal_hash="0" * 64)
        return cls.model_validate(
            {**values, "seal_hash": compute_seal_hash(provisional)}
        )

    @model_validator(mode="after")
    def validate_seal(self) -> Self:
        if (
            self.validation_snapshot_hash != VALIDATION_SNAPSHOT_HASH
            or self.selected_parameter_hash != SELECTED_PARAMETER_HASH
            or self.comparator_parameter_hash != COMPARATOR_PARAMETER_HASH
            or self.nonselected_parameter_hash != NONSELECTED_PARAMETER_HASH
            or self.strategy_version_id != STRATEGY_VERSION_ID
            or self.execution_cost_hash != EXECUTION_COST_HASH
            or self.seal_hash != compute_seal_hash(self)
        ):
            raise ValueError("Turnover Validation Seal identity changed.")
        return self


def compute_seal_hash(seal: TurnoverControlValidationSeal) -> str:
    payload = seal.model_dump(mode="json", exclude={"sealed_at", "seal_hash"})
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


class TurnoverControlValidationExecutionAuthorization(DomainModel):
    """Future single-use M1-38 grant; M1-37 never creates an instance."""

    authorization_version: Literal[1] = (
        TURNOVER_CONTROL_VALIDATION_AUTHORIZATION_VERSION
    )
    authorization_id: UUID
    issued_at: UtcDateTime
    protocol_hash: Sha256Hex
    seal_hash: Sha256Hex
    selected_candidate: Literal[25]
    selected_parameter_hash: Sha256Hex
    comparator_parameter_hash: Sha256Hex
    nonselected_parameter_hash: Sha256Hex
    nonselected_status: Literal["NOT_AUTHORIZED_FOR_VALIDATION"]
    validation_snapshot_hash: Sha256Hex
    expected_git_commit: GitCommitHex
    expected_code_hash: Sha256Hex
    strategy_version_id: UUID
    strategy_matrix: tuple[ValidationStrategyRunLock, ...] = Field(
        min_length=6, max_length=6
    )
    benchmark_matrix: tuple[
        ValidationInstrument, ValidationInstrument, ValidationInstrument
    ]
    execution_cost_hash: Sha256Hex
    issued_state: Literal["ISSUED"]
    used_state: Literal["UNUSED"]
    one_time: Literal[True]
    replay_consumes_second_authorization: Literal[False]
    provider_access: Literal["PROHIBITED"]
    year_2027_access: Literal["PROHIBITED"]
    purpose: Literal["TURNOVER_CONTROL_VALIDATION_EXECUTION"]
    authorization_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        protocol: TurnoverControlValidationProtocol,
        seal: TurnoverControlValidationSeal,
        *,
        issued_at: datetime,
    ) -> TurnoverControlValidationExecutionAuthorization:
        if seal.protocol_hash != protocol.protocol_hash or issued_at < seal.sealed_at:
            raise ValueError("Authorization cannot precede or differ from its Seal.")
        values: dict[str, object] = {
            "authorization_id": uuid4(),
            "issued_at": issued_at,
            "protocol_hash": protocol.protocol_hash,
            "seal_hash": seal.seal_hash,
            "selected_candidate": 25,
            "selected_parameter_hash": protocol.selected_candidate.parameter_hash,
            "comparator_parameter_hash": protocol.comparator.parameter_hash,
            "nonselected_parameter_hash": (
                protocol.nonselected_candidate.parameter_hash
            ),
            "nonselected_status": (protocol.nonselected_candidate.validation_status),
            "validation_snapshot_hash": protocol.validation_snapshot_hash,
            "expected_git_commit": protocol.strategy_git_commit,
            "expected_code_hash": protocol.strategy_code_hash,
            "strategy_version_id": protocol.strategy_version_id,
            "strategy_matrix": protocol.future_strategy_run_matrix,
            "benchmark_matrix": protocol.future_benchmark_matrix,
            "execution_cost_hash": protocol.execution_cost_hash,
            "issued_state": "ISSUED",
            "used_state": "UNUSED",
            "one_time": True,
            "replay_consumes_second_authorization": False,
            "provider_access": "PROHIBITED",
            "year_2027_access": "PROHIBITED",
            "purpose": "TURNOVER_CONTROL_VALIDATION_EXECUTION",
        }
        provisional = cls.model_construct(
            **cast(Any, values), authorization_hash="0" * 64
        )
        return cls.model_validate(
            {
                **values,
                "authorization_hash": compute_authorization_hash(provisional),
            }
        )

    @model_validator(mode="after")
    def validate_authorization(self) -> Self:
        if (
            self.selected_parameter_hash != SELECTED_PARAMETER_HASH
            or self.comparator_parameter_hash != COMPARATOR_PARAMETER_HASH
            or self.nonselected_parameter_hash != NONSELECTED_PARAMETER_HASH
            or self.validation_snapshot_hash != VALIDATION_SNAPSHOT_HASH
            or self.expected_git_commit != STRATEGY_GIT_COMMIT
            or self.expected_code_hash != STRATEGY_CODE_HASH
            or self.strategy_version_id != STRATEGY_VERSION_ID
            or self.execution_cost_hash != EXECUTION_COST_HASH
            or self.authorization_hash != compute_authorization_hash(self)
        ):
            raise ValueError("Turnover Validation authorization identity changed.")
        return self


def compute_authorization_hash(
    authorization: TurnoverControlValidationExecutionAuthorization,
) -> str:
    payload = authorization.model_dump(
        mode="json",
        exclude={"authorization_id", "issued_at", "authorization_hash"},
    )
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


class TurnoverControlValidationAccessGuard:
    """Reject Validation access until the exact future one-time grant exists."""

    @staticmethod
    def require_strategy_access(
        *,
        protocol: TurnoverControlValidationProtocol,
        seal: TurnoverControlValidationSeal | None,
        authorization: TurnoverControlValidationExecutionAuthorization | None,
        snapshot_hash: str,
        strategy_version_id: UUID,
        parameter_hash: str,
        role: str,
        instrument: ValidationInstrument,
        range_: ProtocolRange,
        access_source: str,
    ) -> None:
        if parameter_hash == NONSELECTED_PARAMETER_HASH:
            raise ResearchProtocolError(
                "Candidate 50 is not authorized for Validation rescue."
            )
        expected_role = {
            COMPARATOR_PARAMETER_HASH: "FIXED_VALIDATION_COMPARATOR",
            SELECTED_PARAMETER_HASH: ("DEVELOPMENT_SELECTED_VALIDATION_CANDIDATE"),
        }.get(parameter_hash)
        if expected_role is None or role != expected_role:
            raise ResearchProtocolError("Validation candidate or role is unauthorized.")
        if access_source != "SNAPSHOT_ONLY":
            raise ResearchProtocolError("Provider access is prohibited in Validation.")
        if seal is None or authorization is None:
            raise ResearchProtocolError(
                "Validation access requires the exact Seal and authorization."
            )
        if (
            protocol.protocol_hash != compute_protocol_hash(protocol)
            or seal.seal_hash != compute_seal_hash(seal)
            or authorization.authorization_hash
            != compute_authorization_hash(authorization)
            or seal.protocol_hash != protocol.protocol_hash
            or authorization.protocol_hash != protocol.protocol_hash
            or authorization.seal_hash != seal.seal_hash
            or snapshot_hash != protocol.validation_snapshot_hash
            or authorization.validation_snapshot_hash != snapshot_hash
            or strategy_version_id != protocol.strategy_version_id
            or authorization.strategy_version_id != strategy_version_id
            or instrument not in protocol.universe
            or range_ != protocol.validation_range
            or authorization.issued_state != "ISSUED"
            or authorization.used_state != "UNUSED"
            or seal.protocol_state != "VALIDATION_PROTOCOL_SEALED_UNOPENED"
            or seal.first_validation_performance_bar_consumed
            or authorization.nonselected_status != "NOT_AUTHORIZED_FOR_VALIDATION"
        ):
            raise ResearchProtocolError("Validation exact authorization differs.")
        if not any(
            item.instrument == instrument
            and item.parameter_hash == parameter_hash
            and item.role == role
            for item in authorization.strategy_matrix
        ):
            raise ResearchProtocolError("Validation run matrix identity differs.")


def _sha256(payload: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()
