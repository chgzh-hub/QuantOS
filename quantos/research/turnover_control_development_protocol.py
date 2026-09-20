"""Immutable M1-35 Turnover Control Development protocol and decision rules."""

from __future__ import annotations

import hashlib
from datetime import date
from decimal import Decimal
from typing import Any, Literal, Self, cast
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import GitCommitHex, Sha256Hex
from quantos.core.types import NonEmptyStr
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.strategy.research.turnover_control import (
    FORMAL_TURNOVER_CONTROL_CANDIDATES,
)
from quantos.strategy.research.turnover_control_specification import (
    TURNOVER_CONTROL_CODE,
    TURNOVER_CONTROL_VERSION,
)

TURNOVER_CONTROL_DEVELOPMENT_PROTOCOL_VERSION: Literal[1] = 1
PROTOCOL_NAMESPACE = UUID("f165053b-e81a-5838-98a1-7b42185d8dd8")
HYPOTHESIS_4_HASH = "a63b046fbf587a0a9f2aa6fbd9214397a2e869b863306bc80017a7a4c06c92e8"
M1_16_LEDGER_HASH = "5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb"
M1_33_READINESS_HASH = (
    "43fb54ce0d01acef6183b6cda7caf83d742375ba8054b82f6d600c1ad28c9c3f"
)
M1_34_SEMANTIC_SPECIFICATION_HASH = (
    "128c0e40988fcb88c0a7e25654ac29d2538d868aa01a9bbb3794aaed8aa49cc1"
)
M1_34_READINESS_AMENDMENT_HASH = (
    "219221d4ebb8c8bcecbd4f447d3a6995b48da8aac00e93fcbfaab49311518d95"
)
DEVELOPMENT_SNAPSHOT_HASH = (
    "9d6fb8c1a13b7e4c8785ec3da1e75d2ec6d35dddf676020a3d2a7fcf6dba0f60"
)
VALIDATION_SNAPSHOT_HASH = (
    "1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6"
)
EXECUTION_COST_HASH = "62610d477ccd0d90910d7a69837a8f4c1257a252685900814f417d9e7a8cd133"
ORIGINAL_HYPOTHESIS_STATEMENT = (
    "A structural turnover-control mechanism may reduce the economic drag of "
    "repeated transitions under unchanged cost assumptions."
)
ORIGINAL_FALSIFIABLE_PREDICTION = (
    "Under identical commission and slippage assumptions on predeclared "
    "independent data, a turnover-control-only variant lowers both turnover "
    "and execution cost; failure on either falsifies the claim."
)
WHY_25_50 = (
    "25 and 50 bps are the first small, bounded, symmetric, interpretable "
    "structural hysteresis candidates; they were not selected from performance."
)
WHY_100_EXCLUDED = (
    "100 bps is excluded from the first round because a substantially wider "
    "deadband could alter regime lifecycles and weaken identification of whether "
    "small structural hysteresis is sufficient."
)
UPPER_THRESHOLD_FORMULA = 'visible_SMA5 * (1 + Decimal(bps) / Decimal("10000"))'
LOWER_THRESHOLD_FORMULA = 'visible_SMA5 * (1 - Decimal(bps) / Decimal("10000"))'
FIXED_VARIABLES = (
    "sma_period=5",
    "target_mapping=ON:1/OFF:0",
    "state=previous_regime_state only",
    "commission=0.001 proportional",
    "slippage=5 bps adverse",
    "cost_hash=" + EXECUTION_COST_HASH,
    "execution=NEXT_BAR_CLOSE",
    "position_sizing=TARGET_PERCENT v1",
    "initial_cash=10000 USD per independent run",
    "benchmark=fully_invested_buy_and_hold@1.0.0",
    "adjustment=NONE",
    "corporate_action_accounting=v1",
    "long-only, cash-only, no leverage, no short",
)
ANTI_COMBINATION_CONSTRAINTS = (
    "signal_persistence=DISABLED",
    "holding_constraint=DISABLED",
    "exposure_control=DISABLED",
    "cooldown=DISABLED",
    "rebalance_frequency_control=DISABLED",
    "cost_aware_execution=DISABLED",
    "portfolio_state_dependency=NONE",
)
PRIMARY_MECHANISM_METRICS = (
    "raw_regime_transition_count",
    "OFF_to_ON_transition_count",
    "ON_to_OFF_transition_count",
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
SELECTION_RULES = (
    "if only Candidate 25 passes, select 25",
    "if only Candidate 50 passes, select 50",
    "if Candidates 25 and 50 both pass, select 25",
    "if neither nonbaseline candidate passes, select NONE",
    "an implementation anomaly fails closed",
    "turnover or execution-cost ranking cannot override smaller change",
    "return, CAGR, Sharpe, and drawdown cannot override selection",
)

Instrument = Literal["SPY", "QQQ", "IWM"]
CandidateValue = Literal[0, 25, 50]
CandidateRole = Literal[
    "FIXED_BASELINE",
    "MODEST_HYSTERESIS_BAND",
    "MODERATE_HYSTERESIS_BAND",
]
InstrumentClaimState = Literal[
    "TURNOVER_CONTROL_CLAIM_SUPPORTED",
    "TURNOVER_CONTROL_CLAIM_NOT_SUPPORTED",
    "MECHANISM_IMPLEMENTATION_ANOMALY",
]
CandidateClaimState = Literal[
    "MULTI_INSTRUMENT_CLAIM_CRITERION_PASS",
    "MULTI_INSTRUMENT_CLAIM_CRITERION_FAIL",
    "MECHANISM_IMPLEMENTATION_ANOMALY",
]
CandidateSelection = Literal[25, 50, "NONE", "MECHANISM_IMPLEMENTATION_ANOMALY"]


class ProtocolRange(DomainModel):
    start: date
    end_exclusive: date

    @model_validator(mode="after")
    def validate_range(self) -> Self:
        if self.end_exclusive <= self.start:
            raise ValueError("Protocol range must be positive and end-exclusive.")
        return self


def _candidate_role(value: int) -> CandidateRole:
    roles: dict[int, CandidateRole] = {
        0: "FIXED_BASELINE",
        25: "MODEST_HYSTERESIS_BAND",
        50: "MODERATE_HYSTERESIS_BAND",
    }
    try:
        return roles[value]
    except KeyError:
        raise ValueError("Formal Turnover Control candidate is not frozen.") from None


def turnover_control_parameter_hash(value: int) -> str:
    if type(value) is not int or value not in FORMAL_TURNOVER_CONTROL_CANDIDATES:
        raise ValueError("Formal Turnover Control candidate is not frozen.")
    payload = {
        "parameter_schema_version": 1,
        "parameters": [
            {"name": "sma_period", "type": "integer", "value": 5},
            {
                "name": "turnover_hysteresis_band_bps",
                "type": "integer",
                "value": value,
            },
        ],
        "runtime_id": TURNOVER_CONTROL_CODE,
        "runtime_version": TURNOVER_CONTROL_VERSION,
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


class TurnoverCandidateLock(DomainModel):
    turnover_hysteresis_band_bps: CandidateValue
    role: CandidateRole
    parameter_hash: Sha256Hex

    @classmethod
    def create(cls, value: int) -> TurnoverCandidateLock:
        role = _candidate_role(value)
        return cls(
            turnover_hysteresis_band_bps=cast(CandidateValue, value),
            role=role,
            parameter_hash=turnover_control_parameter_hash(value),
        )

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        value = self.turnover_hysteresis_band_bps
        if self.role != _candidate_role(
            value
        ) or self.parameter_hash != turnover_control_parameter_hash(value):
            raise ValueError("Turnover Control candidate identity differs.")
        return self


class TurnoverMechanismMetrics(DomainModel):
    raw_regime_transition_count: int = Field(ge=0)
    off_to_on_transition_count: int = Field(ge=0)
    on_to_off_transition_count: int = Field(ge=0)
    round_trip_count: int = Field(ge=0)
    average_holding_duration: Decimal = Field(ge=Decimal("0"))
    time_invested: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    average_capital_deployed: Decimal = Field(
        ge=Decimal("0"),
        le=Decimal("1"),
    )
    turnover: Decimal = Field(ge=Decimal("0"))
    execution_cost: Decimal = Field(ge=Decimal("0"))

    @model_validator(mode="after")
    def validate_transition_counts(self) -> Self:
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


class TurnoverEconomicMetrics(DomainModel):
    total_return: Decimal
    cagr: Decimal | None
    max_drawdown: Decimal = Field(le=Decimal("0"))
    annualized_volatility: Decimal = Field(ge=Decimal("0"))
    sharpe_ratio: Decimal | None
    dividend_income: Decimal = Field(ge=Decimal("0"))
    ending_equity: Decimal = Field(gt=Decimal("0"))


class InstrumentClaimDecision(DomainModel):
    instrument: Instrument
    candidate: Literal[25, 50]
    transition_direction_integrity: bool
    transition_sanity_preserved: bool
    turnover_reduction_supported: bool
    execution_cost_reduction_supported: bool
    state: InstrumentClaimState

    @classmethod
    def create(
        cls,
        *,
        instrument: Instrument,
        candidate: Literal[25, 50],
        baseline_mechanism: TurnoverMechanismMetrics,
        candidate_mechanism: TurnoverMechanismMetrics,
        baseline_economic: TurnoverEconomicMetrics,
        candidate_economic: TurnoverEconomicMetrics,
    ) -> InstrumentClaimDecision:
        del baseline_economic, candidate_economic
        direction_integrity = candidate_mechanism.direction_integrity
        transition_sanity = (
            baseline_mechanism.raw_regime_transition_count == 0
            or candidate_mechanism.raw_regime_transition_count
            <= baseline_mechanism.raw_regime_transition_count
        )
        turnover_supported = candidate_mechanism.turnover < baseline_mechanism.turnover
        cost_supported = (
            candidate_mechanism.execution_cost < baseline_mechanism.execution_cost
        )
        anomaly = not direction_integrity or not transition_sanity
        state: InstrumentClaimState = (
            "MECHANISM_IMPLEMENTATION_ANOMALY"
            if anomaly
            else "TURNOVER_CONTROL_CLAIM_SUPPORTED"
            if turnover_supported and cost_supported
            else "TURNOVER_CONTROL_CLAIM_NOT_SUPPORTED"
        )
        return cls(
            instrument=instrument,
            candidate=candidate,
            transition_direction_integrity=direction_integrity,
            transition_sanity_preserved=transition_sanity,
            turnover_reduction_supported=turnover_supported,
            execution_cost_reduction_supported=cost_supported,
            state=state,
        )


class CandidateClaimDecision(DomainModel):
    candidate: Literal[25, 50]
    instruments: tuple[
        InstrumentClaimDecision,
        InstrumentClaimDecision,
        InstrumentClaimDecision,
    ]
    supported_instrument_count: int = Field(ge=0, le=3)
    state: CandidateClaimState

    @classmethod
    def create(
        cls,
        candidate: Literal[25, 50],
        instruments: tuple[
            InstrumentClaimDecision,
            InstrumentClaimDecision,
            InstrumentClaimDecision,
        ],
    ) -> CandidateClaimDecision:
        if tuple(item.instrument for item in instruments) != ("SPY", "QQQ", "IWM"):
            raise ValueError("Claim decision universe must be SPY, QQQ, IWM.")
        if any(item.candidate != candidate for item in instruments):
            raise ValueError("Instrument decisions use another candidate.")
        anomaly = any(
            item.state == "MECHANISM_IMPLEMENTATION_ANOMALY" for item in instruments
        )
        supported = sum(
            item.state == "TURNOVER_CONTROL_CLAIM_SUPPORTED" for item in instruments
        )
        state: CandidateClaimState = (
            "MECHANISM_IMPLEMENTATION_ANOMALY"
            if anomaly
            else "MULTI_INSTRUMENT_CLAIM_CRITERION_PASS"
            if supported >= 2
            else "MULTI_INSTRUMENT_CLAIM_CRITERION_FAIL"
        )
        return cls(
            candidate=candidate,
            instruments=instruments,
            supported_instrument_count=supported,
            state=state,
        )


def select_development_candidate(
    candidate_25: CandidateClaimDecision,
    candidate_50: CandidateClaimDecision,
) -> CandidateSelection:
    if candidate_25.candidate != 25 or candidate_50.candidate != 50:
        raise ValueError("Turnover Control decisions use the wrong candidates.")
    if (
        candidate_25.state == "MECHANISM_IMPLEMENTATION_ANOMALY"
        or candidate_50.state == "MECHANISM_IMPLEMENTATION_ANOMALY"
    ):
        return "MECHANISM_IMPLEMENTATION_ANOMALY"
    passes_25 = candidate_25.state == "MULTI_INSTRUMENT_CLAIM_CRITERION_PASS"
    passes_50 = candidate_50.state == "MULTI_INSTRUMENT_CLAIM_CRITERION_PASS"
    if passes_25:
        return 25
    if passes_50:
        return 50
    return "NONE"


class DevelopmentRunReservation(DomainModel):
    instrument: Instrument
    turnover_hysteresis_band_bps: CandidateValue
    role: CandidateRole
    initial_cash: Literal["10000 USD"]


class BenchmarkRunReservation(DomainModel):
    instrument: Instrument
    runtime: Literal["fully_invested_buy_and_hold@1.0.0"]
    initial_cash: Literal["10000 USD"]
    evidence_role: Literal["ECONOMIC_CONTEXT_ONLY"]


class TurnoverControlDevelopmentProtocol(DomainModel):
    protocol_version: Literal[1] = TURNOVER_CONTROL_DEVELOPMENT_PROTOCOL_VERSION
    protocol_id: UUID
    hypothesis_name: Literal["Turnover Control"]
    hypothesis_hash: Sha256Hex
    original_hypothesis_statement: NonEmptyStr
    original_falsifiable_prediction: NonEmptyStr
    ledger_hash: Sha256Hex
    historical_m1_33_readiness_hash: Sha256Hex
    historical_m1_33_readiness_state: Literal["NOT_READY"]
    semantic_specification_hash: Sha256Hex
    readiness_amendment_hash: Sha256Hex
    current_readiness_state: Literal["READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"]
    strategy_version_id: UUID
    strategy_version_status: Literal["TESTING"]
    strategy_spec_hash: Sha256Hex
    strategy_code_hash: Sha256Hex
    strategy_git_commit: GitCommitHex
    runtime_id: Literal["simple_trend_filter_turnover_hysteresis_target_percent"]
    runtime_version: Literal["1.0.0"]
    baseline_identity: Literal["simple_trend_filter_target_percent@1.0.0"]
    only_independent_variable: Literal["turnover_hysteresis_band_bps"]
    candidates: tuple[TurnoverCandidateLock, ...]
    candidate_expansion_prohibited: Literal[True]
    candidate_rationale: NonEmptyStr
    candidate_100_exclusion_reason: NonEmptyStr
    no_grid_search: Literal[True]
    upper_threshold_formula: NonEmptyStr
    lower_threshold_formula: NonEmptyStr
    off_rule: Literal["CLOSE_STRICTLY_ABOVE_UPPER_TRANSITIONS_TO_ON"]
    on_rule: Literal["CLOSE_AT_OR_BELOW_LOWER_TRANSITIONS_TO_OFF"]
    equality_semantics: Literal[
        "UPPER_EQUALITY_STAYS_OFF_LOWER_EQUALITY_TRANSITIONS_OFF"
    ]
    deadband_semantics: Literal[
        "LOWER_LESS_THAN_CLOSE_LESS_THAN_OR_EQUAL_TO_UPPER_PRESERVES_STATE"
    ]
    initial_regime_state: Literal["OFF"]
    warmup_state_advance: Literal[False]
    zero_band_baseline_equivalence: Literal[
        "COMPLETE_FORMAL_RAW_REGIME_SEQUENCE_MUST_MATCH_BASELINE"
    ]
    on_target_percent: Literal[1]
    off_target_percent: Literal[0]
    previous_regime_state_only: Literal[True]
    explicit_time_dependence: Literal["NONE"]
    cost_dependence: Literal["NONE"]
    portfolio_state_dependence: Literal["NONE"]
    anti_combination_constraints: tuple[NonEmptyStr, ...]
    fixed_variables: tuple[NonEmptyStr, ...]
    primary_mechanism_metrics: tuple[NonEmptyStr, ...]
    economic_metrics: tuple[NonEmptyStr, ...]
    economic_metrics_role: Literal["DESCRIPTIVE_ONLY"]
    mechanism_sanity_rule: NonEmptyStr
    transition_direction_integrity_rule: NonEmptyStr
    turnover_criterion: Literal["candidate turnover < baseline turnover"]
    execution_cost_criterion: Literal[
        "candidate execution_cost < baseline execution_cost"
    ]
    per_instrument_claim_criterion: NonEmptyStr
    minimum_supporting_instruments: Literal[2]
    selection_rules: tuple[NonEmptyStr, ...]
    smaller_change_preference: Literal["SELECT_25_WHEN_25_AND_50_BOTH_PASS"]
    turnover_ranking_allowed: Literal[False]
    execution_cost_ranking_allowed: Literal[False]
    economic_override_allowed: Literal[False]
    universe: tuple[Literal["SPY", "QQQ", "IWM"], ...]
    initial_cash: Literal["10000 USD PER INSTRUMENT_CANDIDATE_OR_BENCHMARK"]
    development_run_matrix: tuple[DevelopmentRunReservation, ...] = Field(
        min_length=9,
        max_length=9,
    )
    benchmark_runtime: Literal["fully_invested_buy_and_hold@1.0.0"]
    benchmark_run_matrix: tuple[BenchmarkRunReservation, ...] = Field(
        min_length=3,
        max_length=3,
    )
    development_snapshot_hash: Sha256Hex
    development_range: ProtocolRange
    technical_context_range: ProtocolRange
    development_dataset_status: Literal["MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET"]
    validation_snapshot_hash: Sha256Hex
    validation_dataset_status: Literal["MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET"]
    validation_status: Literal["NOT_EXECUTED_FOR_TURNOVER_CONTROL"]
    contamination_disclosure: tuple[NonEmptyStr, ...] = Field(min_length=1)
    execution_cost_hash: Sha256Hex
    execution: Literal["NEXT_BAR_CLOSE"]
    position_sizing: Literal["TARGET_PERCENT v1"]
    adjustment: Literal["NONE"]
    corporate_action_accounting: Literal["v1"]
    long_only: Literal[True]
    cash_only: Literal[True]
    leverage_allowed: Literal[False]
    short_allowed: Literal[False]
    development_reservation: Literal["TURNOVER_CONTROL_DEVELOPMENT_RESERVED"]
    real_development_runs: Literal[0]
    benchmark_runs: Literal[0]
    backtest_delta: Literal[0]
    metrics_delta: Literal[0]
    snapshot_delta: Literal[0]
    strategy_version_delta: Literal[1]
    approval_delta: Literal[0]
    production_delta: Literal[0]
    provider_calls: Literal[0]
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_metadata_count: Literal[0]
    code_provenance: NonEmptyStr
    executable: Literal[False]
    protocol_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        strategy_version_id: UUID,
        strategy_spec_hash: str,
        strategy_code_hash: str,
        strategy_git_commit: str,
        code_provenance: str,
    ) -> TurnoverControlDevelopmentProtocol:
        instruments: tuple[Instrument, ...] = ("SPY", "QQQ", "IWM")
        candidates = tuple(
            TurnoverCandidateLock.create(value)
            for value in FORMAL_TURNOVER_CONTROL_CANDIDATES
        )
        run_matrix = tuple(
            DevelopmentRunReservation(
                instrument=instrument,
                turnover_hysteresis_band_bps=cast(CandidateValue, value),
                role=_candidate_role(value),
                initial_cash="10000 USD",
            )
            for instrument in instruments
            for value in FORMAL_TURNOVER_CONTROL_CANDIDATES
        )
        benchmark_matrix = tuple(
            BenchmarkRunReservation(
                instrument=instrument,
                runtime="fully_invested_buy_and_hold@1.0.0",
                initial_cash="10000 USD",
                evidence_role="ECONOMIC_CONTEXT_ONLY",
            )
            for instrument in instruments
        )
        values: dict[str, object] = {
            "hypothesis_name": "Turnover Control",
            "hypothesis_hash": HYPOTHESIS_4_HASH,
            "original_hypothesis_statement": ORIGINAL_HYPOTHESIS_STATEMENT,
            "original_falsifiable_prediction": ORIGINAL_FALSIFIABLE_PREDICTION,
            "ledger_hash": M1_16_LEDGER_HASH,
            "historical_m1_33_readiness_hash": M1_33_READINESS_HASH,
            "historical_m1_33_readiness_state": "NOT_READY",
            "semantic_specification_hash": M1_34_SEMANTIC_SPECIFICATION_HASH,
            "readiness_amendment_hash": M1_34_READINESS_AMENDMENT_HASH,
            "current_readiness_state": "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE",
            "strategy_version_id": strategy_version_id,
            "strategy_version_status": "TESTING",
            "strategy_spec_hash": strategy_spec_hash,
            "strategy_code_hash": strategy_code_hash,
            "strategy_git_commit": strategy_git_commit,
            "runtime_id": TURNOVER_CONTROL_CODE,
            "runtime_version": TURNOVER_CONTROL_VERSION,
            "baseline_identity": "simple_trend_filter_target_percent@1.0.0",
            "only_independent_variable": "turnover_hysteresis_band_bps",
            "candidates": candidates,
            "candidate_expansion_prohibited": True,
            "candidate_rationale": WHY_25_50,
            "candidate_100_exclusion_reason": WHY_100_EXCLUDED,
            "no_grid_search": True,
            "upper_threshold_formula": UPPER_THRESHOLD_FORMULA,
            "lower_threshold_formula": LOWER_THRESHOLD_FORMULA,
            "off_rule": "CLOSE_STRICTLY_ABOVE_UPPER_TRANSITIONS_TO_ON",
            "on_rule": "CLOSE_AT_OR_BELOW_LOWER_TRANSITIONS_TO_OFF",
            "equality_semantics": (
                "UPPER_EQUALITY_STAYS_OFF_LOWER_EQUALITY_TRANSITIONS_OFF"
            ),
            "deadband_semantics": (
                "LOWER_LESS_THAN_CLOSE_LESS_THAN_OR_EQUAL_TO_UPPER_PRESERVES_STATE"
            ),
            "initial_regime_state": "OFF",
            "warmup_state_advance": False,
            "zero_band_baseline_equivalence": (
                "COMPLETE_FORMAL_RAW_REGIME_SEQUENCE_MUST_MATCH_BASELINE"
            ),
            "on_target_percent": 1,
            "off_target_percent": 0,
            "previous_regime_state_only": True,
            "explicit_time_dependence": "NONE",
            "cost_dependence": "NONE",
            "portfolio_state_dependence": "NONE",
            "anti_combination_constraints": ANTI_COMBINATION_CONSTRAINTS,
            "fixed_variables": FIXED_VARIABLES,
            "primary_mechanism_metrics": PRIMARY_MECHANISM_METRICS,
            "economic_metrics": ECONOMIC_METRICS,
            "economic_metrics_role": "DESCRIPTIVE_ONLY",
            "mechanism_sanity_rule": (
                "For a positive band when baseline transitions exist, candidate "
                "raw_regime_transition_count must be <= baseline."
            ),
            "transition_direction_integrity_rule": (
                "abs(OFF_to_ON_transition_count - ON_to_OFF_transition_count) <= 1"
            ),
            "turnover_criterion": "candidate turnover < baseline turnover",
            "execution_cost_criterion": (
                "candidate execution_cost < baseline execution_cost"
            ),
            "per_instrument_claim_criterion": (
                "No implementation anomaly, strict turnover reduction, and "
                "strict execution-cost reduction must all hold."
            ),
            "minimum_supporting_instruments": 2,
            "selection_rules": SELECTION_RULES,
            "smaller_change_preference": "SELECT_25_WHEN_25_AND_50_BOTH_PASS",
            "turnover_ranking_allowed": False,
            "execution_cost_ranking_allowed": False,
            "economic_override_allowed": False,
            "universe": ("SPY", "QQQ", "IWM"),
            "initial_cash": "10000 USD PER INSTRUMENT_CANDIDATE_OR_BENCHMARK",
            "development_run_matrix": run_matrix,
            "benchmark_runtime": "fully_invested_buy_and_hold@1.0.0",
            "benchmark_run_matrix": benchmark_matrix,
            "development_snapshot_hash": DEVELOPMENT_SNAPSHOT_HASH,
            "development_range": ProtocolRange(
                start=date(2010, 1, 1),
                end_exclusive=date(2018, 1, 1),
            ),
            "technical_context_range": ProtocolRange(
                start=date(2009, 12, 1),
                end_exclusive=date(2010, 1, 1),
            ),
            "development_dataset_status": (
                "MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET"
            ),
            "validation_snapshot_hash": VALIDATION_SNAPSHOT_HASH,
            "validation_dataset_status": (
                "MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET"
            ),
            "validation_status": "NOT_EXECUTED_FOR_TURNOVER_CONTROL",
            "contamination_disclosure": (
                "2010-2017 was observed by Hypotheses 1, 2, and 3.",
                "2018-2021 was observed by Hypotheses 1 and 2.",
                "Hypothesis 4 has not executed on Development or Validation.",
                "2025 is consumed and 2026 is contaminated/partially evaluated.",
            ),
            "execution_cost_hash": EXECUTION_COST_HASH,
            "execution": "NEXT_BAR_CLOSE",
            "position_sizing": "TARGET_PERCENT v1",
            "adjustment": "NONE",
            "corporate_action_accounting": "v1",
            "long_only": True,
            "cash_only": True,
            "leverage_allowed": False,
            "short_allowed": False,
            "development_reservation": "TURNOVER_CONTROL_DEVELOPMENT_RESERVED",
            "real_development_runs": 0,
            "benchmark_runs": 0,
            "backtest_delta": 0,
            "metrics_delta": 0,
            "snapshot_delta": 0,
            "strategy_version_delta": 1,
            "approval_delta": 0,
            "production_delta": 0,
            "provider_calls": 0,
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "code_provenance": code_provenance,
            "executable": False,
        }
        provisional = cls.model_construct(
            **cast(Any, values),
            protocol_id=UUID(int=0),
            protocol_hash="0" * 64,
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
        candidates = tuple(
            item.turnover_hysteresis_band_bps for item in self.candidates
        )
        matrix = tuple(
            (item.instrument, item.turnover_hysteresis_band_bps)
            for item in self.development_run_matrix
        )
        expected_matrix = tuple(
            (instrument, value)
            for instrument in ("SPY", "QQQ", "IWM")
            for value in FORMAL_TURNOVER_CONTROL_CANDIDATES
        )
        benchmarks = tuple(item.instrument for item in self.benchmark_run_matrix)
        if (
            candidates != FORMAL_TURNOVER_CONTROL_CANDIDATES
            or matrix != expected_matrix
            or benchmarks != ("SPY", "QQQ", "IWM")
            or self.hypothesis_hash != HYPOTHESIS_4_HASH
            or self.ledger_hash != M1_16_LEDGER_HASH
            or self.historical_m1_33_readiness_hash != M1_33_READINESS_HASH
            or self.semantic_specification_hash != M1_34_SEMANTIC_SPECIFICATION_HASH
            or self.readiness_amendment_hash != M1_34_READINESS_AMENDMENT_HASH
            or self.original_hypothesis_statement != ORIGINAL_HYPOTHESIS_STATEMENT
            or self.original_falsifiable_prediction != ORIGINAL_FALSIFIABLE_PREDICTION
            or self.candidate_rationale != WHY_25_50
            or self.candidate_100_exclusion_reason != WHY_100_EXCLUDED
            or self.upper_threshold_formula != UPPER_THRESHOLD_FORMULA
            or self.lower_threshold_formula != LOWER_THRESHOLD_FORMULA
            or self.anti_combination_constraints != ANTI_COMBINATION_CONSTRAINTS
            or self.fixed_variables != FIXED_VARIABLES
            or self.primary_mechanism_metrics != PRIMARY_MECHANISM_METRICS
            or self.economic_metrics != ECONOMIC_METRICS
            or self.selection_rules != SELECTION_RULES
            or self.execution_cost_hash != EXECUTION_COST_HASH
            or self.development_snapshot_hash != DEVELOPMENT_SNAPSHOT_HASH
            or self.validation_snapshot_hash != VALIDATION_SNAPSHOT_HASH
        ):
            raise ValueError("Turnover Control Development protocol differs.")
        expected_hash = compute_protocol_hash(self)
        if self.protocol_hash != expected_hash:
            raise ValueError("Turnover Control protocol hash is inconsistent.")
        if self.protocol_id != uuid5(PROTOCOL_NAMESPACE, expected_hash):
            raise ValueError("Turnover Control protocol ID is inconsistent.")
        return self


def protocol_document(
    protocol: TurnoverControlDevelopmentProtocol,
) -> dict[str, object]:
    return protocol.model_dump(mode="json", exclude={"protocol_id", "protocol_hash"})


def compute_protocol_hash(protocol: TurnoverControlDevelopmentProtocol) -> str:
    return hashlib.sha256(canonical_json_bytes(protocol_document(protocol))).hexdigest()
