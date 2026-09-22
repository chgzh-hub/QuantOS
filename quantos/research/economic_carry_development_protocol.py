"""Immutable M1-42 Economic Carry Development protocol and decision rules."""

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
from quantos.strategy.research.economic_carry import (
    FORMAL_ECONOMIC_CARRY_CANDIDATES,
)
from quantos.strategy.research.economic_carry_specification import (
    ECONOMIC_CARRY_CODE,
    ECONOMIC_CARRY_VERSION,
)

ECONOMIC_CARRY_DEVELOPMENT_PROTOCOL_VERSION: Literal[1] = 1
PROTOCOL_NAMESPACE = UUID("82a90f62-88f7-5f7e-bdcb-62651686886e")
HYPOTHESIS_5_HASH = "5d0c3dfb7037f001ee7279428bb102716467b168f8cf087a4bfbc93d01791749"
M1_16_LEDGER_HASH = "5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb"
M1_41_SEMANTIC_SPECIFICATION_HASH = (
    "ad7618d5c806e42e92e9f6f160ee1c25d6766ef73d56c9d3dc743afab2e92882"
)
M1_41_READINESS_AMENDMENT_HASH = (
    "75d1fbee8c666b56cf07cf0e1f339184648ed7efdb8d4bc9d66d6d69b688ae1a"
)
DEVELOPMENT_SNAPSHOT_HASH = (
    "9d6fb8c1a13b7e4c8785ec3da1e75d2ec6d35dddf676020a3d2a7fcf6dba0f60"
)
VALIDATION_SNAPSHOT_HASH = (
    "1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6"
)
CORPORATE_ACTION_QUALIFICATION_HASH = (
    "2cb5b9b61fe6e3bfc07b6bb352808389491ed746c93c569cc5872c6a6bbb6329"
)
CORPORATE_ACTION_BINDING_HASH = (
    "1164e98a0f4caea70ad3994999a82e968bbe2edd909a05ba74daba5df7f892d3"
)
CORPORATE_ACTION_COMPONENT_HASHES = (
    "28c467c3e704388fe2701b491c8f3dd9b4cbffa18a37d0091c3d8da83213ab09",
    "0f71a71a7619aa35f749f91a9e74f9154c1b66d74d8c2ec27120b8b56000ae09",
    "2335a4135d43390a0cb9a287faec90d92d2be0fad4790a3b5e8037940f423de6",
)
EXECUTION_COST_HASH = "62610d477ccd0d90910d7a69837a8f4c1257a252685900814f417d9e7a8cd133"
ORIGINAL_HYPOTHESIS_STATEMENT = (
    "Holding continuity may increase incidental dividend entitlement, but "
    "economic carry should remain an accounting outcome rather than a "
    "return-optimization target."
)
ORIGINAL_FALSIFIABLE_PREDICTION = (
    "On predeclared independent data, a continuity-only variant increases "
    "entitlement continuity without any post hoc ex-date targeting; no increase "
    "in continuity falsifies the mechanism claim."
)
CANDIDATE_RATIONALE = (
    "Grace 1 and 2 are the first small, bounded, integer, interpretable minimal "
    "structural deviations; they were selected without dividend dates, ex-dates, "
    "entitlement history, income, return, Sharpe, turnover, or prior performance."
)
LARGER_GRACE_EXCLUSION_REASON = (
    "Grace 3 or larger is excluded from the first round because longer exit "
    "deferral increasingly changes the trend strategy holding lifecycle and "
    "weakens identification of whether minimal continuity intervention suffices."
)
RAW_REGIME_DEFINITION = (
    "close > visible_SMA5 => RAW_ON; close <= visible_SMA5 => RAW_OFF"
)
ACCOUNTING_SEQUENCE = (
    "market_data",
    "strategy_path",
    "target_and_execution",
    "frozen_position_history",
    "corporate_action_accounting_v1",
    "entitlement_metrics",
)
FORBIDDEN_CORPORATE_ACTION_INPUTS = (
    "ex_date",
    "record_date",
    "payment_date",
    "dividend_amount",
    "dividend_yield",
    "dividend_event_identity",
    "future_corporate_actions",
    "prior_dividend_profitability",
)
FIXED_VARIABLES = (
    "sma_period=5",
    "target_mapping=ON:1/OFF:0",
    "entry=RAW_ON immediate",
    "commission=0.001 proportional",
    "slippage=5 bps adverse",
    "cost_hash=" + EXECUTION_COST_HASH,
    "execution=NEXT_BAR_CLOSE",
    "position_sizing=TARGET_PERCENT v1",
    "initial_cash=10000 USD per independent run",
    "formal_benchmark_runs=0",
    "adjustment=NONE",
    "corporate_action_accounting=v1",
    "long-only, cash-only, no leverage, no short",
)
ANTI_COMBINATION_CONSTRAINTS = (
    "signal_persistence=DISABLED",
    "holding_constraint=DISABLED",
    "exposure_control=DISABLED",
    "turnover_control=DISABLED",
    "turnover_hysteresis_band_bps=DISABLED",
    "position_age_dependency=NONE",
    "entry_confirmation=DISABLED",
    "partial_exposure=DISABLED",
)
DIAGNOSTIC_METRICS = (
    "raw_regime_transition_count",
    "executed_state_transition_count",
    "exit_deferral_count",
    "deferred_exit_bar_count",
    "continuous_invested_bar_count",
    "time_invested",
    "average_holding_duration",
    "dividend_entitlement_event_count",
    "dividend_entitled_share_quantity",
    "dividend_income",
)
ECONOMIC_METRICS = (
    "total_return",
    "CAGR",
    "max_drawdown",
    "annualized_volatility",
    "Sharpe",
    "turnover",
    "execution_cost",
    "ending_equity",
)
SELECTION_RULES = (
    "if only Candidate 1 passes, select 1",
    "if only Candidate 2 passes, select 2",
    "if Candidates 1 and 2 both pass, select 1",
    "if neither nonbaseline candidate passes, select NONE",
    "implementation or accounting leakage anomaly blocks normal selection",
    "entitlement-event increase magnitude cannot rank Candidates 1 and 2",
    "dividend income and economic metrics cannot override selection",
)

Instrument = Literal["SPY", "QQQ", "IWM"]
CandidateValue = Literal[0, 1, 2]
CandidateRole = Literal[
    "FIXED_BASELINE",
    "MINIMAL_EXIT_CONTINUITY_GRACE",
    "MODEST_EXIT_CONTINUITY_GRACE",
]
InstrumentClaimState = Literal[
    "ECONOMIC_CARRY_CLAIM_SUPPORTED",
    "ECONOMIC_CARRY_CLAIM_NOT_SUPPORTED",
    "MECHANISM_IMPLEMENTATION_ANOMALY",
]
CandidateClaimState = Literal[
    "MULTI_INSTRUMENT_CLAIM_CRITERION_PASS",
    "MULTI_INSTRUMENT_CLAIM_CRITERION_FAIL",
    "MECHANISM_IMPLEMENTATION_ANOMALY",
]
CandidateSelection = Literal[1, 2, "NONE", "MECHANISM_IMPLEMENTATION_ANOMALY"]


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
        1: "MINIMAL_EXIT_CONTINUITY_GRACE",
        2: "MODEST_EXIT_CONTINUITY_GRACE",
    }
    try:
        return roles[value]
    except KeyError:
        raise ValueError("Formal Economic Carry candidate is not frozen.") from None


def economic_carry_parameter_hash(value: int) -> str:
    if type(value) is not int or value not in FORMAL_ECONOMIC_CARRY_CANDIDATES:
        raise ValueError("Formal Economic Carry candidate is not frozen.")
    payload = {
        "parameter_schema_version": 1,
        "parameters": [
            {
                "name": "exit_continuity_grace_bars",
                "type": "integer",
                "value": value,
            },
            {"name": "sma_period", "type": "integer", "value": 5},
        ],
        "runtime_id": ECONOMIC_CARRY_CODE,
        "runtime_version": ECONOMIC_CARRY_VERSION,
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


class EconomicCarryCandidateLock(DomainModel):
    exit_continuity_grace_bars: CandidateValue
    role: CandidateRole
    parameter_hash: Sha256Hex

    @classmethod
    def create(cls, value: int) -> EconomicCarryCandidateLock:
        return cls(
            exit_continuity_grace_bars=cast(CandidateValue, value),
            role=_candidate_role(value),
            parameter_hash=economic_carry_parameter_hash(value),
        )

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        value = self.exit_continuity_grace_bars
        if self.role != _candidate_role(
            value
        ) or self.parameter_hash != economic_carry_parameter_hash(value):
            raise ValueError("Economic Carry candidate identity differs.")
        return self


class EconomicCarryMechanismDiagnostics(DomainModel):
    raw_regime_transition_count: int = Field(ge=0)
    executed_state_transition_count: int = Field(ge=0)
    executed_off_transition_count: int = Field(ge=0)
    exit_deferral_count: int = Field(ge=0)
    deferred_exit_bar_count: int = Field(ge=0)
    continuous_invested_bar_count: int = Field(ge=0)
    time_invested: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    average_holding_duration: Decimal = Field(ge=Decimal("0"))


class EconomicCarryEntitlementMetrics(DomainModel):
    dividend_entitlement_event_count: int = Field(ge=0)
    dividend_entitled_share_quantity: Decimal = Field(ge=Decimal("0"))
    dividend_income: Decimal = Field(ge=Decimal("0"))


class EconomicCarryEconomicMetrics(DomainModel):
    total_return: Decimal
    cagr: Decimal | None
    max_drawdown: Decimal = Field(le=Decimal("0"))
    annualized_volatility: Decimal = Field(ge=Decimal("0"))
    sharpe_ratio: Decimal | None
    turnover: Decimal = Field(ge=Decimal("0"))
    execution_cost: Decimal = Field(ge=Decimal("0"))
    ending_equity: Decimal = Field(gt=Decimal("0"))


class EconomicCarryInstrumentClaimDecision(DomainModel):
    instrument: Instrument
    candidate: Literal[1, 2]
    implementation_sanity_preserved: bool
    corporate_action_runtime_blind: bool
    accounting_identity_consistent: bool
    entitlement_increase_supported: bool
    state: InstrumentClaimState

    @classmethod
    def create(
        cls,
        *,
        instrument: Instrument,
        candidate: Literal[1, 2],
        baseline_diagnostics: EconomicCarryMechanismDiagnostics,
        candidate_diagnostics: EconomicCarryMechanismDiagnostics,
        baseline_entitlement: EconomicCarryEntitlementMetrics,
        candidate_entitlement: EconomicCarryEntitlementMetrics,
        baseline_economic: EconomicCarryEconomicMetrics,
        candidate_economic: EconomicCarryEconomicMetrics,
        corporate_action_runtime_blind: bool = True,
        accounting_identity_consistent: bool = True,
    ) -> EconomicCarryInstrumentClaimDecision:
        del baseline_economic, candidate_economic
        implementation_sanity = (
            candidate_diagnostics.executed_off_transition_count
            <= baseline_diagnostics.executed_off_transition_count
        )
        entitlement_supported = (
            candidate_entitlement.dividend_entitlement_event_count
            > baseline_entitlement.dividend_entitlement_event_count
        )
        anomaly = (
            not implementation_sanity
            or not corporate_action_runtime_blind
            or not accounting_identity_consistent
        )
        state: InstrumentClaimState = (
            "MECHANISM_IMPLEMENTATION_ANOMALY"
            if anomaly
            else "ECONOMIC_CARRY_CLAIM_SUPPORTED"
            if entitlement_supported
            else "ECONOMIC_CARRY_CLAIM_NOT_SUPPORTED"
        )
        return cls(
            instrument=instrument,
            candidate=candidate,
            implementation_sanity_preserved=implementation_sanity,
            corporate_action_runtime_blind=corporate_action_runtime_blind,
            accounting_identity_consistent=accounting_identity_consistent,
            entitlement_increase_supported=entitlement_supported,
            state=state,
        )


class EconomicCarryCandidateClaimDecision(DomainModel):
    candidate: Literal[1, 2]
    instruments: tuple[
        EconomicCarryInstrumentClaimDecision,
        EconomicCarryInstrumentClaimDecision,
        EconomicCarryInstrumentClaimDecision,
    ]
    supported_instrument_count: int = Field(ge=0, le=3)
    state: CandidateClaimState

    @classmethod
    def create(
        cls,
        candidate: Literal[1, 2],
        instruments: tuple[
            EconomicCarryInstrumentClaimDecision,
            EconomicCarryInstrumentClaimDecision,
            EconomicCarryInstrumentClaimDecision,
        ],
    ) -> EconomicCarryCandidateClaimDecision:
        if tuple(item.instrument for item in instruments) != ("SPY", "QQQ", "IWM"):
            raise ValueError("Claim decision universe must be SPY, QQQ, IWM.")
        if any(item.candidate != candidate for item in instruments):
            raise ValueError("Instrument decisions use another candidate.")
        anomaly = any(
            item.state == "MECHANISM_IMPLEMENTATION_ANOMALY"
            for item in instruments
        )
        supported = sum(
            item.state == "ECONOMIC_CARRY_CLAIM_SUPPORTED" for item in instruments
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
    candidate_1: EconomicCarryCandidateClaimDecision,
    candidate_2: EconomicCarryCandidateClaimDecision,
) -> CandidateSelection:
    if candidate_1.candidate != 1 or candidate_2.candidate != 2:
        raise ValueError("Economic Carry decisions use the wrong candidates.")
    if (
        candidate_1.state == "MECHANISM_IMPLEMENTATION_ANOMALY"
        or candidate_2.state == "MECHANISM_IMPLEMENTATION_ANOMALY"
    ):
        return "MECHANISM_IMPLEMENTATION_ANOMALY"
    if candidate_1.state == "MULTI_INSTRUMENT_CLAIM_CRITERION_PASS":
        return 1
    if candidate_2.state == "MULTI_INSTRUMENT_CLAIM_CRITERION_PASS":
        return 2
    return "NONE"


class DevelopmentRunReservation(DomainModel):
    instrument: Instrument
    exit_continuity_grace_bars: CandidateValue
    role: CandidateRole
    initial_cash: Literal["10000 USD"]


class EconomicCarryDevelopmentProtocol(DomainModel):
    protocol_version: Literal[1] = ECONOMIC_CARRY_DEVELOPMENT_PROTOCOL_VERSION
    protocol_id: UUID
    hypothesis_name: Literal["Economic Carry"]
    hypothesis_hash: Sha256Hex
    original_hypothesis_statement: NonEmptyStr
    original_falsifiable_prediction: NonEmptyStr
    ledger_hash: Sha256Hex
    semantic_specification_hash: Sha256Hex
    readiness_amendment_hash: Sha256Hex
    current_readiness_state: Literal["READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"]
    strategy_version_id: UUID
    strategy_version_status: Literal["TESTING"]
    strategy_spec_hash: Sha256Hex
    strategy_code_hash: Sha256Hex
    strategy_git_commit: GitCommitHex
    runtime_id: Literal[
        "simple_trend_filter_exit_continuity_grace_target_percent"
    ]
    runtime_version: Literal["1.0.0"]
    baseline_identity: Literal["simple_trend_filter_target_percent@1.0.0"]
    mechanism_type: Literal["EXIT_ONLY_CONTINUITY_GRACE"]
    only_independent_variable: Literal["exit_continuity_grace_bars"]
    candidates: tuple[EconomicCarryCandidateLock, ...]
    candidate_expansion_prohibited: Literal[True]
    candidate_rationale: NonEmptyStr
    larger_grace_exclusion_reason: NonEmptyStr
    no_grid_search: Literal[True]
    dividend_alignment_analysis_prohibited: Literal[True]
    raw_regime_definition: NonEmptyStr
    sma_period: Literal[5]
    initial_strategy_state: Literal["OFF"]
    initial_consecutive_raw_off_count: Literal[0]
    entry_semantics: Literal["UNCHANGED_BASELINE_IMMEDIATE_ENTRY"]
    exit_semantics: Literal[
        "EXIT_AFTER_CONSECUTIVE_RAW_OFF_COUNT_EXCEEDS_GRACE"
    ]
    raw_on_reset_semantics: Literal["RESET_COUNT_TO_ZERO_AND_KEEP_ON"]
    exit_condition: Literal[
        "consecutive_raw_off_count > exit_continuity_grace_bars"
    ]
    zero_grace_baseline_equivalence: Literal[
        "COMPLETE_FORMAL_REGIME_SEQUENCE_MUST_MATCH_BASELINE"
    ]
    allowed_strategy_states: tuple[Literal["ON", "OFF"], Literal["ON", "OFF"]]
    allowed_additional_state: tuple[Literal["consecutive_raw_off_count"]]
    on_target_percent: Literal[1]
    off_target_percent: Literal[0]
    position_age_dependency: Literal["NONE"]
    pnl_dependency: Literal["NONE"]
    cost_state_dependency: Literal["NONE"]
    anti_combination_constraints: tuple[NonEmptyStr, ...]
    corporate_action_runtime_blind: Literal[True]
    forbidden_corporate_action_inputs: tuple[NonEmptyStr, ...]
    accounting_sequence: tuple[NonEmptyStr, ...]
    corporate_action_qualification_hash: Sha256Hex
    corporate_action_binding_hash: Sha256Hex
    corporate_action_component_hashes: tuple[Sha256Hex, Sha256Hex, Sha256Hex]
    corporate_action_source: Literal["tiingo:eod:v1"]
    corporate_action_accounting: Literal["v1"]
    entitlement_metric: Literal["dividend_entitlement_event_count"]
    strict_entitlement_criterion: Literal[
        "candidate entitlement event count > baseline entitlement event count"
    ]
    equality_outcome: Literal["ENTITLEMENT_CONTINUITY_INCREASE_NOT_SUPPORTED"]
    per_instrument_claim_criterion: NonEmptyStr
    minimum_supporting_instruments: Literal[2]
    selection_rules: tuple[NonEmptyStr, ...]
    smaller_change_preference: Literal["SELECT_1_WHEN_1_AND_2_BOTH_PASS"]
    entitlement_magnitude_ranking_allowed: Literal[False]
    dividend_income_override_allowed: Literal[False]
    economic_override_allowed: Literal[False]
    mechanism_sanity_rule: NonEmptyStr
    fixed_variables: tuple[NonEmptyStr, ...]
    diagnostic_metrics: tuple[NonEmptyStr, ...]
    economic_metrics: tuple[NonEmptyStr, ...]
    economic_metrics_role: Literal["DESCRIPTIVE_ONLY"]
    universe: tuple[Literal["SPY", "QQQ", "IWM"], ...]
    initial_cash: Literal["10000 USD PER INSTRUMENT_CANDIDATE"]
    development_run_matrix: tuple[DevelopmentRunReservation, ...] = Field(
        min_length=9, max_length=9
    )
    formal_strategy_run_count: Literal[9]
    formal_benchmark_run_count: Literal[0]
    benchmark_policy: Literal[
        "NO_NEW_FORMAL_BENCHMARK_RUNS_CANDIDATE_VS_GRACE_ZERO_ONLY"
    ]
    development_snapshot_hash: Sha256Hex
    development_range: ProtocolRange
    technical_context_range: ProtocolRange
    development_dataset_status: Literal[
        "MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET"
    ]
    validation_snapshot_hash: Sha256Hex
    validation_dataset_status: Literal[
        "MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET"
    ]
    validation_status: Literal["NOT_EXECUTED_FOR_ECONOMIC_CARRY"]
    validation_performance_access_blocked: Literal[True]
    contamination_disclosure: tuple[NonEmptyStr, ...] = Field(min_length=1)
    execution_cost_hash: Sha256Hex
    execution: Literal["NEXT_BAR_CLOSE"]
    position_sizing: Literal["TARGET_PERCENT v1"]
    adjustment: Literal["NONE"]
    long_only: Literal[True]
    cash_only: Literal[True]
    leverage_allowed: Literal[False]
    short_allowed: Literal[False]
    protocol_state: Literal["ECONOMIC_CARRY_DEVELOPMENT_RESERVED"]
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
    ) -> EconomicCarryDevelopmentProtocol:
        instruments: tuple[Instrument, ...] = ("SPY", "QQQ", "IWM")
        candidates = tuple(
            EconomicCarryCandidateLock.create(value)
            for value in FORMAL_ECONOMIC_CARRY_CANDIDATES
        )
        run_matrix = tuple(
            DevelopmentRunReservation(
                instrument=instrument,
                exit_continuity_grace_bars=cast(CandidateValue, value),
                role=_candidate_role(value),
                initial_cash="10000 USD",
            )
            for instrument in instruments
            for value in FORMAL_ECONOMIC_CARRY_CANDIDATES
        )
        values: dict[str, object] = {
            "hypothesis_name": "Economic Carry",
            "hypothesis_hash": HYPOTHESIS_5_HASH,
            "original_hypothesis_statement": ORIGINAL_HYPOTHESIS_STATEMENT,
            "original_falsifiable_prediction": ORIGINAL_FALSIFIABLE_PREDICTION,
            "ledger_hash": M1_16_LEDGER_HASH,
            "semantic_specification_hash": M1_41_SEMANTIC_SPECIFICATION_HASH,
            "readiness_amendment_hash": M1_41_READINESS_AMENDMENT_HASH,
            "current_readiness_state": "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE",
            "strategy_version_id": strategy_version_id,
            "strategy_version_status": "TESTING",
            "strategy_spec_hash": strategy_spec_hash,
            "strategy_code_hash": strategy_code_hash,
            "strategy_git_commit": strategy_git_commit,
            "runtime_id": ECONOMIC_CARRY_CODE,
            "runtime_version": ECONOMIC_CARRY_VERSION,
            "baseline_identity": "simple_trend_filter_target_percent@1.0.0",
            "mechanism_type": "EXIT_ONLY_CONTINUITY_GRACE",
            "only_independent_variable": "exit_continuity_grace_bars",
            "candidates": candidates,
            "candidate_expansion_prohibited": True,
            "candidate_rationale": CANDIDATE_RATIONALE,
            "larger_grace_exclusion_reason": LARGER_GRACE_EXCLUSION_REASON,
            "no_grid_search": True,
            "dividend_alignment_analysis_prohibited": True,
            "raw_regime_definition": RAW_REGIME_DEFINITION,
            "sma_period": 5,
            "initial_strategy_state": "OFF",
            "initial_consecutive_raw_off_count": 0,
            "entry_semantics": "UNCHANGED_BASELINE_IMMEDIATE_ENTRY",
            "exit_semantics": (
                "EXIT_AFTER_CONSECUTIVE_RAW_OFF_COUNT_EXCEEDS_GRACE"
            ),
            "raw_on_reset_semantics": "RESET_COUNT_TO_ZERO_AND_KEEP_ON",
            "exit_condition": (
                "consecutive_raw_off_count > exit_continuity_grace_bars"
            ),
            "zero_grace_baseline_equivalence": (
                "COMPLETE_FORMAL_REGIME_SEQUENCE_MUST_MATCH_BASELINE"
            ),
            "allowed_strategy_states": ("ON", "OFF"),
            "allowed_additional_state": ("consecutive_raw_off_count",),
            "on_target_percent": 1,
            "off_target_percent": 0,
            "position_age_dependency": "NONE",
            "pnl_dependency": "NONE",
            "cost_state_dependency": "NONE",
            "anti_combination_constraints": ANTI_COMBINATION_CONSTRAINTS,
            "corporate_action_runtime_blind": True,
            "forbidden_corporate_action_inputs": FORBIDDEN_CORPORATE_ACTION_INPUTS,
            "accounting_sequence": ACCOUNTING_SEQUENCE,
            "corporate_action_qualification_hash": (
                CORPORATE_ACTION_QUALIFICATION_HASH
            ),
            "corporate_action_binding_hash": CORPORATE_ACTION_BINDING_HASH,
            "corporate_action_component_hashes": CORPORATE_ACTION_COMPONENT_HASHES,
            "corporate_action_source": "tiingo:eod:v1",
            "corporate_action_accounting": "v1",
            "entitlement_metric": "dividend_entitlement_event_count",
            "strict_entitlement_criterion": (
                "candidate entitlement event count > baseline entitlement event count"
            ),
            "equality_outcome": "ENTITLEMENT_CONTINUITY_INCREASE_NOT_SUPPORTED",
            "per_instrument_claim_criterion": (
                "No implementation anomaly, no Corporate Action runtime leakage, "
                "consistent accounting identity, and a strict entitlement-event "
                "count increase must all hold."
            ),
            "minimum_supporting_instruments": 2,
            "selection_rules": SELECTION_RULES,
            "smaller_change_preference": "SELECT_1_WHEN_1_AND_2_BOTH_PASS",
            "entitlement_magnitude_ranking_allowed": False,
            "dividend_income_override_allowed": False,
            "economic_override_allowed": False,
            "mechanism_sanity_rule": (
                "A positive grace candidate cannot have more executed OFF "
                "transitions than the same-instrument grace-zero baseline."
            ),
            "fixed_variables": FIXED_VARIABLES,
            "diagnostic_metrics": DIAGNOSTIC_METRICS,
            "economic_metrics": ECONOMIC_METRICS,
            "economic_metrics_role": "DESCRIPTIVE_ONLY",
            "universe": instruments,
            "initial_cash": "10000 USD PER INSTRUMENT_CANDIDATE",
            "development_run_matrix": run_matrix,
            "formal_strategy_run_count": 9,
            "formal_benchmark_run_count": 0,
            "benchmark_policy": (
                "NO_NEW_FORMAL_BENCHMARK_RUNS_CANDIDATE_VS_GRACE_ZERO_ONLY"
            ),
            "development_snapshot_hash": DEVELOPMENT_SNAPSHOT_HASH,
            "development_range": ProtocolRange(
                start=date(2010, 1, 1), end_exclusive=date(2018, 1, 1)
            ),
            "technical_context_range": ProtocolRange(
                start=date(2009, 12, 1), end_exclusive=date(2010, 1, 1)
            ),
            "development_dataset_status": (
                "MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET"
            ),
            "validation_snapshot_hash": VALIDATION_SNAPSHOT_HASH,
            "validation_dataset_status": (
                "MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET"
            ),
            "validation_status": "NOT_EXECUTED_FOR_ECONOMIC_CARRY",
            "validation_performance_access_blocked": True,
            "contamination_disclosure": (
                "2010-2017 was observed by Hypotheses 1, 2, 3, and 4.",
                "2018-2021 was observed by Hypotheses 1, 2, and 4.",
                "Hypothesis 5 has not executed on Development or Validation.",
                "2025 is consumed and 2026 is contaminated/partially evaluated.",
            ),
            "execution_cost_hash": EXECUTION_COST_HASH,
            "execution": "NEXT_BAR_CLOSE",
            "position_sizing": "TARGET_PERCENT v1",
            "adjustment": "NONE",
            "long_only": True,
            "cash_only": True,
            "leverage_allowed": False,
            "short_allowed": False,
            "protocol_state": "ECONOMIC_CARRY_DEVELOPMENT_RESERVED",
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
        candidates = tuple(item.exit_continuity_grace_bars for item in self.candidates)
        matrix = tuple(
            (item.instrument, item.exit_continuity_grace_bars)
            for item in self.development_run_matrix
        )
        expected_matrix = tuple(
            (instrument, value)
            for instrument in ("SPY", "QQQ", "IWM")
            for value in FORMAL_ECONOMIC_CARRY_CANDIDATES
        )
        if (
            candidates != FORMAL_ECONOMIC_CARRY_CANDIDATES
            or matrix != expected_matrix
            or self.hypothesis_hash != HYPOTHESIS_5_HASH
            or self.ledger_hash != M1_16_LEDGER_HASH
            or self.semantic_specification_hash
            != M1_41_SEMANTIC_SPECIFICATION_HASH
            or self.readiness_amendment_hash != M1_41_READINESS_AMENDMENT_HASH
            or self.original_hypothesis_statement != ORIGINAL_HYPOTHESIS_STATEMENT
            or self.original_falsifiable_prediction != ORIGINAL_FALSIFIABLE_PREDICTION
            or self.candidate_rationale != CANDIDATE_RATIONALE
            or self.larger_grace_exclusion_reason != LARGER_GRACE_EXCLUSION_REASON
            or self.raw_regime_definition != RAW_REGIME_DEFINITION
            or self.anti_combination_constraints != ANTI_COMBINATION_CONSTRAINTS
            or self.forbidden_corporate_action_inputs
            != FORBIDDEN_CORPORATE_ACTION_INPUTS
            or self.accounting_sequence != ACCOUNTING_SEQUENCE
            or self.corporate_action_qualification_hash
            != CORPORATE_ACTION_QUALIFICATION_HASH
            or self.corporate_action_binding_hash != CORPORATE_ACTION_BINDING_HASH
            or self.corporate_action_component_hashes
            != CORPORATE_ACTION_COMPONENT_HASHES
            or self.fixed_variables != FIXED_VARIABLES
            or self.diagnostic_metrics != DIAGNOSTIC_METRICS
            or self.economic_metrics != ECONOMIC_METRICS
            or self.selection_rules != SELECTION_RULES
            or self.execution_cost_hash != EXECUTION_COST_HASH
            or self.development_snapshot_hash != DEVELOPMENT_SNAPSHOT_HASH
            or self.validation_snapshot_hash != VALIDATION_SNAPSHOT_HASH
        ):
            raise ValueError("Economic Carry Development protocol differs.")
        expected_hash = compute_protocol_hash(self)
        if self.protocol_hash != expected_hash:
            raise ValueError("Economic Carry protocol hash is inconsistent.")
        if self.protocol_id != uuid5(PROTOCOL_NAMESPACE, expected_hash):
            raise ValueError("Economic Carry protocol ID is inconsistent.")
        return self


def protocol_document(
    protocol: EconomicCarryDevelopmentProtocol,
) -> dict[str, object]:
    return protocol.model_dump(mode="json", exclude={"protocol_id", "protocol_hash"})


def compute_protocol_hash(protocol: EconomicCarryDevelopmentProtocol) -> str:
    return hashlib.sha256(canonical_json_bytes(protocol_document(protocol))).hexdigest()
