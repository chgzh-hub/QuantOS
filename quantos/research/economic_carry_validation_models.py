"""Immutable M1-44 Economic Carry Validation protocol contracts."""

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
from quantos.research.economic_carry_development_protocol import ProtocolRange
from quantos.research.exceptions import ResearchProtocolError

ECONOMIC_CARRY_VALIDATION_PROTOCOL_VERSION: Literal[1] = 1
ECONOMIC_CARRY_VALIDATION_SEAL_VERSION: Literal[1] = 1
ECONOMIC_CARRY_VALIDATION_AUTHORIZATION_VERSION: Literal[1] = 1
PROTOCOL_NAMESPACE = UUID("c4470ce0-b1bb-5b33-9c17-b2ab06b95abc")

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
VALIDATION_SNAPSHOT_ID = UUID("09d04311-f0a6-46aa-8207-3af975cd3e1f")
VALIDATION_SNAPSHOT_HASH = (
    "1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6"
)
COMPARATOR_PARAMETER_HASH = (
    "dcba009116670f9827ef0a2e1d15d6bd4baafcc769cbbb9b5897040ff4cffbb6"
)
SELECTED_PARAMETER_HASH = (
    "1fb2a98c888a02f2f41309e74fef919636a34fc7de9ca63584e2d2a9009a984f"
)
FORBIDDEN_PARAMETER_HASH = (
    "a695e12ffe6dae7fa696213be8230720279a2a5fdd4de73581227ef9996622fb"
)
STRATEGY_VERSION_ID = UUID("23cec8b4-b7d7-4967-bab1-6637eeb887e6")
STRATEGY_SPEC_HASH = "c578cf26e46841c2ad54a9d4b3feb65844929262d83b94def0ce5ffc14879a2f"
STRATEGY_CODE_HASH = "bb991516268f3d19cc5f5455b9751575e60a5d46d7e37ba6034563550aacea6f"
STRATEGY_GIT_COMMIT = "280c41f39868e76040602bfd5cffb156a612d8fc"
EXECUTION_COST_HASH = "62610d477ccd0d90910d7a69837a8f4c1257a252685900814f417d9e7a8cd133"
CORPORATE_ACTION_QUALIFICATION_HASH = (
    "2cb5b9b61fe6e3bfc07b6bb352808389491ed746c93c569cc5872c6a6bbb6329"
)
CORPORATE_ACTION_BINDING_HASH = (
    "1164e98a0f4caea70ad3994999a82e968bbe2edd909a05ba74daba5df7f892d3"
)
VALIDATION_REVISION_BINDING_HASH = (
    "f0bc3878e634e437be8368eaa4fef1c43b2a48369003f7f8863b3ae6c5d9a844"
)
CORPORATE_ACTION_COMPONENT_HASHES = (
    "28c467c3e704388fe2701b491c8f3dd9b4cbffa18a37d0091c3d8da83213ab09",
    "0f71a71a7619aa35f749f91a9e74f9154c1b66d74d8c2ec27120b8b56000ae09",
    "2335a4135d43390a0cb9a287faec90d92d2be0fad4790a3b5e8037940f423de6",
)
DEVELOPMENT_EXECUTION_CA_COMPONENT_HASHES = (
    "272bb4977f310ad9592b8b2b2eaba4d3e0bb60fc70b3e7213baa6eedeb3071ea",
    "ba98f7ff5d2444d41cbb68648945d76cd75dcd56bc17cba434a3133ed26c91e0",
    "4b7feafc1282fb0485c5bc0925d06dfc91e1d19b9951b03f7967bf91b264156c",
)
ORIGINAL_FALSIFIABLE_PREDICTION = (
    "On predeclared independent data, a continuity-only variant increases "
    "entitlement continuity without any post hoc ex-date targeting; no increase "
    "in continuity falsifies the mechanism claim."
)
FORBIDDEN_CORPORATE_ACTION_INPUTS = (
    "dividend_events",
    "ex_date",
    "record_date",
    "payment_date",
    "amount",
    "yield",
    "future_corporate_action_facts",
    "prior_entitlement_result",
)
ACCOUNTING_SEQUENCE = (
    "market_data",
    "strategy_path",
    "execution",
    "frozen_position_history",
    "corporate_action_accounting_v1",
    "entitlement_metrics",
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
    "turnover",
    "execution_cost",
)
ECONOMIC_METRICS = (
    "total_return",
    "CAGR",
    "max_drawdown",
    "annualized_volatility",
    "Sharpe",
    "ending_equity",
)

Instrument = Literal["SPY", "QQQ", "IWM"]
Candidate = Literal[0, 1, 2]
StrategyRole = Literal[
    "FIXED_VALIDATION_COMPARATOR",
    "DEVELOPMENT_SELECTED_VALIDATION_CANDIDATE",
]
InstrumentDecision = Literal[
    "ECONOMIC_CARRY_VALIDATION_CLAIM_SUPPORTED",
    "ECONOMIC_CARRY_VALIDATION_CLAIM_NOT_SUPPORTED",
    "ACCOUNTING_OR_MECHANISM_IMPLEMENTATION_ANOMALY",
]
ValidationOutcome = Literal[
    "MECHANISM_CONFIRMED",
    "MECHANISM_NOT_CONFIRMED",
    "VALIDATION_BLOCKED_BY_MECHANISM_OR_ACCOUNTING_ANOMALY",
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
    exit_continuity_grace_bars: Candidate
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
            1: (
                SELECTED_PARAMETER_HASH,
                3,
                "DEVELOPMENT_SELECTED_FOR_VALIDATION",
                "AUTHORIZED_CANDIDATE_PENDING_EXECUTION_AUTHORIZATION",
            ),
            2: (
                FORBIDDEN_PARAMETER_HASH,
                3,
                "DEVELOPMENT_SUPPORTED_NOT_SELECTED",
                "NOT_AUTHORIZED_FOR_VALIDATION",
            ),
        }[self.exit_continuity_grace_bars]
        actual = (
            self.parameter_hash,
            self.development_support_count,
            self.development_status,
            self.validation_status,
        )
        if actual != expected:
            raise ValueError("Economic Carry Validation candidate identity changed.")
        return self


class ValidationStrategyRunLock(DomainModel):
    instrument: ValidationInstrument
    role: StrategyRole
    exit_continuity_grace_bars: Literal[0, 1]
    parameter_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_role(self) -> Self:
        expected = (
            (0, COMPARATOR_PARAMETER_HASH)
            if self.role == "FIXED_VALIDATION_COMPARATOR"
            else (1, SELECTED_PARAMETER_HASH)
        )
        if (self.exit_continuity_grace_bars, self.parameter_hash) != expected:
            raise ValueError("Validation matrix role and candidate differ.")
        return self


class EconomicCarryValidationFacts(DomainModel):
    executed_state_transition_count: int = Field(ge=0)
    continuous_invested_bar_count: int = Field(ge=0)
    dividend_entitlement_event_count: int = Field(ge=0)


def instrument_validation_decision(
    *,
    candidate: EconomicCarryValidationFacts,
    comparator: EconomicCarryValidationFacts,
    runtime_corporate_action_blind: bool = True,
    accounting_identity_consistent: bool = True,
    dividend_income: Decimal | None = None,
    total_return: Decimal | None = None,
    sharpe_ratio: Decimal | None = None,
) -> InstrumentDecision:
    """Apply only the frozen entitlement-count claim; economics are ignored."""
    del dividend_income, total_return, sharpe_ratio
    anomaly = (
        not runtime_corporate_action_blind
        or not accounting_identity_consistent
        or candidate.executed_state_transition_count
        > comparator.executed_state_transition_count
        or candidate.continuous_invested_bar_count
        < comparator.continuous_invested_bar_count
        or candidate.dividend_entitlement_event_count
        < comparator.dividend_entitlement_event_count
    )
    if anomaly:
        return "ACCOUNTING_OR_MECHANISM_IMPLEMENTATION_ANOMALY"
    if (
        candidate.dividend_entitlement_event_count
        > comparator.dividend_entitlement_event_count
    ):
        return "ECONOMIC_CARRY_VALIDATION_CLAIM_SUPPORTED"
    return "ECONOMIC_CARRY_VALIDATION_CLAIM_NOT_SUPPORTED"


def validation_outcome(
    decisions: tuple[InstrumentDecision, InstrumentDecision, InstrumentDecision],
) -> ValidationOutcome:
    if "ACCOUNTING_OR_MECHANISM_IMPLEMENTATION_ANOMALY" in decisions:
        return "VALIDATION_BLOCKED_BY_MECHANISM_OR_ACCOUNTING_ANOMALY"
    supported = sum(
        item == "ECONOMIC_CARRY_VALIDATION_CLAIM_SUPPORTED" for item in decisions
    )
    return "MECHANISM_CONFIRMED" if supported >= 2 else "MECHANISM_NOT_CONFIRMED"


class EconomicCarryValidationProtocol(DomainModel):
    """Deterministic M1-44 preregistration that cannot execute Validation."""

    protocol_version: Literal[1] = ECONOMIC_CARRY_VALIDATION_PROTOCOL_VERSION
    protocol_id: UUID
    hypothesis_name: Literal["Economic Carry"]
    hypothesis_hash: Sha256Hex
    original_falsifiable_prediction: str = Field(min_length=1)
    ledger_hash: Sha256Hex
    semantic_specification_hash: Sha256Hex
    readiness_amendment_hash: Sha256Hex
    development_protocol_hash: Sha256Hex
    development_evaluation_hash: Sha256Hex
    development_observation_state: Literal[
        "OBSERVED_FOR_ECONOMIC_CARRY_DEVELOPMENT"
    ]
    development_logical_observations: Literal[1]
    selected_candidate: ValidationCandidateIdentity
    comparator: ValidationCandidateIdentity
    forbidden_candidate: ValidationCandidateIdentity
    validation_candidate_set: tuple[Literal[0], Literal[1]]
    candidate_expansion_prohibited: Literal[True]
    candidate_2_rescue_prohibited: Literal[True]
    strategy_runtime: Literal[
        "simple_trend_filter_exit_continuity_grace_target_percent@1.0.0"
    ]
    strategy_version_id: UUID
    strategy_version_status: Literal["TESTING"]
    strategy_spec_hash: Sha256Hex
    strategy_code_hash: Sha256Hex
    strategy_git_commit: GitCommitHex
    mechanism_type: Literal["EXIT_ONLY_CONTINUITY_GRACE"]
    changed_dimension: Literal["exit_continuity_grace_bars"]
    sma_period: Literal[5]
    raw_regime_definition: Literal[
        "close > visible_SMA5 => RAW_ON; close <= visible_SMA5 => RAW_OFF"
    ]
    entry_rule: Literal["OFF_AND_RAW_ON_TRANSITIONS_IMMEDIATELY_TO_ON"]
    on_raw_on_rule: Literal["RESET_COUNT_TO_ZERO_AND_REMAIN_ON"]
    on_raw_off_rule: Literal[
        "INCREMENT_COUNT_THEN_OFF_IFF_COUNT_STRICTLY_EXCEEDS_GRACE"
    ]
    allowed_state: tuple[Literal["ON_OFF"], Literal["consecutive_raw_off_count"]]
    anti_combination_constraints: tuple[str, ...] = Field(min_length=8)
    on_target_percent: Literal[1]
    off_target_percent: Literal[0]
    execution_mode: Literal["NEXT_BAR_CLOSE"]
    position_sizing: Literal["TARGET_PERCENT v1"]
    execution_cost_hash: Sha256Hex
    adjustment: Literal["NONE"]
    corporate_action_runtime_blind: Literal[True]
    forbidden_corporate_action_inputs: tuple[str, ...]
    accounting_sequence: tuple[str, ...]
    corporate_action_qualification_hash: Sha256Hex
    corporate_action_binding_hash: Sha256Hex
    validation_revision_binding_hash: Sha256Hex
    corporate_action_component_hashes: tuple[Sha256Hex, Sha256Hex, Sha256Hex]
    development_execution_ca_component_hashes: tuple[
        Sha256Hex, Sha256Hex, Sha256Hex
    ]
    corporate_action_source: Literal["tiingo:eod:v1"]
    corporate_action_accounting: Literal["Corporate Action Accounting v1"]
    validation_snapshot_id: UUID
    validation_snapshot_hash: Sha256Hex
    validation_range: ProtocolRange
    technical_context_range: ProtocolRange
    validation_dataset_status: Literal[
        "MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET"
    ]
    validation_classification: Literal["HYPOTHESIS_SPECIFIC_VALIDATION"]
    contamination_disclosure: tuple[str, ...] = Field(min_length=4)
    universe: tuple[ValidationInstrument, ValidationInstrument, ValidationInstrument]
    future_strategy_run_matrix: tuple[ValidationStrategyRunLock, ...] = Field(
        min_length=6, max_length=6
    )
    future_benchmark_runs: Literal[0]
    primary_validation_metric: Literal["dividend_entitlement_event_count"]
    strict_entitlement_criterion: Literal[
        "candidate1 dividend_entitlement_event_count > "
        "candidate0 dividend_entitlement_event_count"
    ]
    equality_state: Literal["VALIDATION_CLAIM_NOT_SUPPORTED"]
    below_baseline_state: Literal[
        "ACCOUNTING_OR_MECHANISM_IMPLEMENTATION_ANOMALY"
    ]
    baseline_guard: Literal[
        "GRACE0_COMPLETE_SEQUENCE_MUST_MATCH_SIMPLE_TREND_FILTER_BASELINE"
    ]
    invested_bar_sanity: Literal[
        "CANDIDATE1_CONTINUOUS_INVESTED_BARS_GTE_COMPARATOR"
    ]
    transition_sanity: Literal[
        "CANDIDATE1_EXECUTED_TRANSITIONS_LTE_COMPARATOR"
    ]
    entitlement_sanity: Literal[
        "CANDIDATE1_ENTITLEMENT_EVENTS_GTE_COMPARATOR"
    ]
    per_instrument_criterion: Literal[
        "NO_ANOMALY_AND_CA_BLIND_AND_SAME_ACCOUNTING_IDENTITY_AND_STRICT_ENTITLEMENT_INCREASE"
    ]
    minimum_supporting_instruments: Literal[2]
    pass_outcome: Literal["MECHANISM_CONFIRMED"]
    fail_outcome: Literal["MECHANISM_NOT_CONFIRMED"]
    anomaly_outcome: Literal[
        "VALIDATION_BLOCKED_BY_MECHANISM_OR_ACCOUNTING_ANOMALY"
    ]
    no_rescue_rule: Literal[
        "CANDIDATE1_FAILURE_MUST_NOT_TRIGGER_CANDIDATE2_OR_ANY_NEW_CANDIDATE"
    ]
    diagnostic_metrics: tuple[str, ...]
    economic_metrics: tuple[str, ...]
    economic_metrics_role: Literal["DESCRIPTIVE_ONLY"]
    dividend_income_override_allowed: Literal[False]
    economic_override_allowed: Literal[False]
    benchmark_policy: Literal["NO_NEW_VALIDATION_BENCHMARK_RUNS"]
    authorization_required_before_first_performance_bar: Literal[True]
    authorization_single_use: Literal[True]
    replay_consumes_second_authorization: Literal[False]
    future_replay_strategy_runs: Literal[6]
    future_replay_benchmark_runs: Literal[0]
    current_strategy_runs: Literal[0]
    current_benchmark_runs: Literal[0]
    backtest_delta: Literal[0]
    metrics_delta: Literal[0]
    replay_runs: Literal[0]
    provider_calls: Literal[0]
    snapshot_delta: Literal[0]
    strategy_version_delta: Literal[0]
    approval_delta: Literal[0]
    production_delta: Literal[0]
    validation_performance_access: Literal[0]
    validation_accounting_runs: Literal[0]
    validation_entitlement_metrics: Literal[0]
    validation_observation_count: Literal[0]
    authorization_issued: Literal[False]
    executable: Literal[False]
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_metadata_count: Literal[0]
    code_provenance: str = Field(min_length=1)
    protocol_hash: Sha256Hex

    @classmethod
    def create(cls, *, code_provenance: str) -> EconomicCarryValidationProtocol:
        comparator = ValidationCandidateIdentity(
            exit_continuity_grace_bars=0,
            parameter_hash=COMPARATOR_PARAMETER_HASH,
            development_support_count=0,
            development_status="FIXED_COMPARATOR",
            validation_status="FIXED_VALIDATION_COMPARATOR",
        )
        selected = ValidationCandidateIdentity(
            exit_continuity_grace_bars=1,
            parameter_hash=SELECTED_PARAMETER_HASH,
            development_support_count=3,
            development_status="DEVELOPMENT_SELECTED_FOR_VALIDATION",
            validation_status="AUTHORIZED_CANDIDATE_PENDING_EXECUTION_AUTHORIZATION",
        )
        forbidden = ValidationCandidateIdentity(
            exit_continuity_grace_bars=2,
            parameter_hash=FORBIDDEN_PARAMETER_HASH,
            development_support_count=3,
            development_status="DEVELOPMENT_SUPPORTED_NOT_SELECTED",
            validation_status="NOT_AUTHORIZED_FOR_VALIDATION",
        )
        matrix = tuple(
            ValidationStrategyRunLock(
                instrument=instrument,
                role=cast(StrategyRole, role),
                exit_continuity_grace_bars=cast(Literal[0, 1], candidate),
                parameter_hash=parameter_hash,
            )
            for instrument in VALIDATION_UNIVERSE
            for role, candidate, parameter_hash in (
                ("FIXED_VALIDATION_COMPARATOR", 0, COMPARATOR_PARAMETER_HASH),
                (
                    "DEVELOPMENT_SELECTED_VALIDATION_CANDIDATE",
                    1,
                    SELECTED_PARAMETER_HASH,
                ),
            )
        )
        values: dict[str, object] = {
            "hypothesis_name": "Economic Carry",
            "hypothesis_hash": HYPOTHESIS_HASH,
            "original_falsifiable_prediction": ORIGINAL_FALSIFIABLE_PREDICTION,
            "ledger_hash": LEDGER_HASH,
            "semantic_specification_hash": SEMANTIC_SPECIFICATION_HASH,
            "readiness_amendment_hash": READINESS_AMENDMENT_HASH,
            "development_protocol_hash": DEVELOPMENT_PROTOCOL_HASH,
            "development_evaluation_hash": DEVELOPMENT_EVALUATION_HASH,
            "development_observation_state": (
                "OBSERVED_FOR_ECONOMIC_CARRY_DEVELOPMENT"
            ),
            "development_logical_observations": 1,
            "selected_candidate": selected,
            "comparator": comparator,
            "forbidden_candidate": forbidden,
            "validation_candidate_set": (0, 1),
            "candidate_expansion_prohibited": True,
            "candidate_2_rescue_prohibited": True,
            "strategy_runtime": (
                "simple_trend_filter_exit_continuity_grace_target_percent@1.0.0"
            ),
            "strategy_version_id": STRATEGY_VERSION_ID,
            "strategy_version_status": "TESTING",
            "strategy_spec_hash": STRATEGY_SPEC_HASH,
            "strategy_code_hash": STRATEGY_CODE_HASH,
            "strategy_git_commit": STRATEGY_GIT_COMMIT,
            "mechanism_type": "EXIT_ONLY_CONTINUITY_GRACE",
            "changed_dimension": "exit_continuity_grace_bars",
            "sma_period": 5,
            "raw_regime_definition": (
                "close > visible_SMA5 => RAW_ON; close <= visible_SMA5 => RAW_OFF"
            ),
            "entry_rule": "OFF_AND_RAW_ON_TRANSITIONS_IMMEDIATELY_TO_ON",
            "on_raw_on_rule": "RESET_COUNT_TO_ZERO_AND_REMAIN_ON",
            "on_raw_off_rule": (
                "INCREMENT_COUNT_THEN_OFF_IFF_COUNT_STRICTLY_EXCEEDS_GRACE"
            ),
            "allowed_state": ("ON_OFF", "consecutive_raw_off_count"),
            "anti_combination_constraints": (
                "position_age_dependency=NONE",
                "entry_timestamp_dependency=NONE",
                "pnl_dependency=NONE",
                "equity_dependency=NONE",
                "drawdown_dependency=NONE",
                "signal_persistence=DISABLED",
                "holding_constraint=DISABLED",
                "exposure_control=DISABLED",
                "turnover_control=DISABLED",
            ),
            "on_target_percent": 1,
            "off_target_percent": 0,
            "execution_mode": "NEXT_BAR_CLOSE",
            "position_sizing": "TARGET_PERCENT v1",
            "execution_cost_hash": EXECUTION_COST_HASH,
            "adjustment": "NONE",
            "corporate_action_runtime_blind": True,
            "forbidden_corporate_action_inputs": FORBIDDEN_CORPORATE_ACTION_INPUTS,
            "accounting_sequence": ACCOUNTING_SEQUENCE,
            "corporate_action_qualification_hash": (
                CORPORATE_ACTION_QUALIFICATION_HASH
            ),
            "corporate_action_binding_hash": CORPORATE_ACTION_BINDING_HASH,
            "validation_revision_binding_hash": VALIDATION_REVISION_BINDING_HASH,
            "corporate_action_component_hashes": CORPORATE_ACTION_COMPONENT_HASHES,
            "development_execution_ca_component_hashes": (
                DEVELOPMENT_EXECUTION_CA_COMPONENT_HASHES
            ),
            "corporate_action_source": "tiingo:eod:v1",
            "corporate_action_accounting": "Corporate Action Accounting v1",
            "validation_snapshot_id": VALIDATION_SNAPSHOT_ID,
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
                "2018-2021 was observed by Hypothesis 1.",
                "2018-2021 was observed by Hypothesis 2.",
                "2018-2021 was observed by Hypothesis 4.",
                "Hypothesis 5 Validation has not been executed.",
            ),
            "universe": VALIDATION_UNIVERSE,
            "future_strategy_run_matrix": matrix,
            "future_benchmark_runs": 0,
            "primary_validation_metric": "dividend_entitlement_event_count",
            "strict_entitlement_criterion": (
                "candidate1 dividend_entitlement_event_count > "
                "candidate0 dividend_entitlement_event_count"
            ),
            "equality_state": "VALIDATION_CLAIM_NOT_SUPPORTED",
            "below_baseline_state": (
                "ACCOUNTING_OR_MECHANISM_IMPLEMENTATION_ANOMALY"
            ),
            "baseline_guard": (
                "GRACE0_COMPLETE_SEQUENCE_MUST_MATCH_SIMPLE_TREND_FILTER_BASELINE"
            ),
            "invested_bar_sanity": (
                "CANDIDATE1_CONTINUOUS_INVESTED_BARS_GTE_COMPARATOR"
            ),
            "transition_sanity": (
                "CANDIDATE1_EXECUTED_TRANSITIONS_LTE_COMPARATOR"
            ),
            "entitlement_sanity": (
                "CANDIDATE1_ENTITLEMENT_EVENTS_GTE_COMPARATOR"
            ),
            "per_instrument_criterion": (
                "NO_ANOMALY_AND_CA_BLIND_AND_SAME_ACCOUNTING_IDENTITY_AND_"
                "STRICT_ENTITLEMENT_INCREASE"
            ),
            "minimum_supporting_instruments": 2,
            "pass_outcome": "MECHANISM_CONFIRMED",
            "fail_outcome": "MECHANISM_NOT_CONFIRMED",
            "anomaly_outcome": (
                "VALIDATION_BLOCKED_BY_MECHANISM_OR_ACCOUNTING_ANOMALY"
            ),
            "no_rescue_rule": (
                "CANDIDATE1_FAILURE_MUST_NOT_TRIGGER_CANDIDATE2_OR_ANY_NEW_"
                "CANDIDATE"
            ),
            "diagnostic_metrics": DIAGNOSTIC_METRICS,
            "economic_metrics": ECONOMIC_METRICS,
            "economic_metrics_role": "DESCRIPTIVE_ONLY",
            "dividend_income_override_allowed": False,
            "economic_override_allowed": False,
            "benchmark_policy": "NO_NEW_VALIDATION_BENCHMARK_RUNS",
            "authorization_required_before_first_performance_bar": True,
            "authorization_single_use": True,
            "replay_consumes_second_authorization": False,
            "future_replay_strategy_runs": 6,
            "future_replay_benchmark_runs": 0,
            "current_strategy_runs": 0,
            "current_benchmark_runs": 0,
            "backtest_delta": 0,
            "metrics_delta": 0,
            "replay_runs": 0,
            "provider_calls": 0,
            "snapshot_delta": 0,
            "strategy_version_delta": 0,
            "approval_delta": 0,
            "production_delta": 0,
            "validation_performance_access": 0,
            "validation_accounting_runs": 0,
            "validation_entitlement_metrics": 0,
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
            (instrument.symbol, candidate)
            for instrument in VALIDATION_UNIVERSE
            for candidate in (0, 1)
        )
        actual_matrix = tuple(
            (item.instrument.symbol, item.exit_continuity_grace_bars)
            for item in self.future_strategy_run_matrix
        )
        exact = (
            self.hypothesis_hash == HYPOTHESIS_HASH
            and self.ledger_hash == LEDGER_HASH
            and self.semantic_specification_hash == SEMANTIC_SPECIFICATION_HASH
            and self.readiness_amendment_hash == READINESS_AMENDMENT_HASH
            and self.development_protocol_hash == DEVELOPMENT_PROTOCOL_HASH
            and self.development_evaluation_hash == DEVELOPMENT_EVALUATION_HASH
            and self.validation_snapshot_id == VALIDATION_SNAPSHOT_ID
            and self.validation_snapshot_hash == VALIDATION_SNAPSHOT_HASH
            and self.strategy_version_id == STRATEGY_VERSION_ID
            and self.strategy_spec_hash == STRATEGY_SPEC_HASH
            and self.strategy_code_hash == STRATEGY_CODE_HASH
            and self.strategy_git_commit == STRATEGY_GIT_COMMIT
            and self.execution_cost_hash == EXECUTION_COST_HASH
            and self.corporate_action_qualification_hash
            == CORPORATE_ACTION_QUALIFICATION_HASH
            and self.corporate_action_binding_hash == CORPORATE_ACTION_BINDING_HASH
            and self.validation_revision_binding_hash
            == VALIDATION_REVISION_BINDING_HASH
            and self.corporate_action_component_hashes
            == CORPORATE_ACTION_COMPONENT_HASHES
            and self.development_execution_ca_component_hashes
            == DEVELOPMENT_EXECUTION_CA_COMPONENT_HASHES
            and self.validation_candidate_set == (0, 1)
            and self.selected_candidate.exit_continuity_grace_bars == 1
            and self.comparator.exit_continuity_grace_bars == 0
            and self.forbidden_candidate.exit_continuity_grace_bars == 2
            and self.universe == VALIDATION_UNIVERSE
            and actual_matrix == expected_matrix
            and self.diagnostic_metrics == DIAGNOSTIC_METRICS
            and self.economic_metrics == ECONOMIC_METRICS
            and self.forbidden_corporate_action_inputs
            == FORBIDDEN_CORPORATE_ACTION_INPUTS
            and self.accounting_sequence == ACCOUNTING_SEQUENCE
            and self.validation_range
            == ProtocolRange(start=date(2018, 1, 1), end_exclusive=date(2022, 1, 1))
            and self.technical_context_range
            == ProtocolRange(start=date(2017, 12, 1), end_exclusive=date(2018, 1, 1))
        )
        if not exact:
            raise ValueError("Economic Carry Validation protocol identity changed.")
        expected_hash = compute_protocol_hash(self)
        if self.protocol_hash != expected_hash:
            raise ValueError("Economic Carry Validation protocol hash is inconsistent.")
        if self.protocol_id != uuid5(PROTOCOL_NAMESPACE, expected_hash):
            raise ValueError("Economic Carry Validation protocol ID is inconsistent.")
        return self


def protocol_document(protocol: EconomicCarryValidationProtocol) -> dict[str, object]:
    return protocol.model_dump(mode="json", exclude={"protocol_id", "protocol_hash"})


def compute_protocol_hash(protocol: EconomicCarryValidationProtocol) -> str:
    return hashlib.sha256(canonical_json_bytes(protocol_document(protocol))).hexdigest()


class EconomicCarryValidationSeal(DomainModel):
    seal_version: Literal[1] = ECONOMIC_CARRY_VALIDATION_SEAL_VERSION
    sealed_at: UtcDateTime
    protocol_hash: Sha256Hex
    validation_snapshot_id: UUID
    validation_snapshot_hash: Sha256Hex
    comparator_parameter_hash: Sha256Hex
    selected_parameter_hash: Sha256Hex
    forbidden_parameter_hash: Sha256Hex
    forbidden_candidate_status: Literal["NOT_AUTHORIZED_FOR_VALIDATION"]
    strategy_version_id: UUID
    runtime: Literal[
        "simple_trend_filter_exit_continuity_grace_target_percent@1.0.0"
    ]
    corporate_action_qualification_hash: Sha256Hex
    corporate_action_binding_hash: Sha256Hex
    validation_revision_binding_hash: Sha256Hex
    corporate_action_component_hashes: tuple[Sha256Hex, Sha256Hex, Sha256Hex]
    corporate_action_accounting: Literal["Corporate Action Accounting v1"]
    execution_cost_hash: Sha256Hex
    future_strategy_run_matrix: tuple[ValidationStrategyRunLock, ...]
    future_benchmark_runs: Literal[0]
    authorization_state: Literal["NOT_ISSUED"]
    protocol_state: Literal["VALIDATION_PROTOCOL_SEALED_UNOPENED"]
    first_validation_performance_bar_consumed: Literal[False]
    validation_observation_count: Literal[0]
    seal_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        protocol: EconomicCarryValidationProtocol,
        *,
        sealed_at: datetime,
    ) -> EconomicCarryValidationSeal:
        values: dict[str, object] = {
            "sealed_at": sealed_at,
            "protocol_hash": protocol.protocol_hash,
            "validation_snapshot_id": protocol.validation_snapshot_id,
            "validation_snapshot_hash": protocol.validation_snapshot_hash,
            "comparator_parameter_hash": protocol.comparator.parameter_hash,
            "selected_parameter_hash": protocol.selected_candidate.parameter_hash,
            "forbidden_parameter_hash": protocol.forbidden_candidate.parameter_hash,
            "forbidden_candidate_status": (
                protocol.forbidden_candidate.validation_status
            ),
            "strategy_version_id": protocol.strategy_version_id,
            "runtime": protocol.strategy_runtime,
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
            "future_strategy_run_matrix": protocol.future_strategy_run_matrix,
            "future_benchmark_runs": 0,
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
            self.validation_snapshot_id != VALIDATION_SNAPSHOT_ID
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
            or self.seal_hash != compute_seal_hash(self)
        ):
            raise ValueError("Economic Carry Validation Seal identity changed.")
        return self


def compute_seal_hash(seal: EconomicCarryValidationSeal) -> str:
    payload = seal.model_dump(mode="json", exclude={"sealed_at", "seal_hash"})
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


class EconomicCarryValidationExecutionAuthorization(DomainModel):
    """Future single-use M1-45 grant; M1-44 never creates an instance."""

    authorization_version: Literal[1] = (
        ECONOMIC_CARRY_VALIDATION_AUTHORIZATION_VERSION
    )
    authorization_id: UUID
    issued_at: UtcDateTime
    protocol_hash: Sha256Hex
    seal_hash: Sha256Hex
    validation_snapshot_id: UUID
    validation_snapshot_hash: Sha256Hex
    comparator_parameter_hash: Sha256Hex
    selected_parameter_hash: Sha256Hex
    forbidden_parameter_hash: Sha256Hex
    forbidden_candidate_status: Literal["NOT_AUTHORIZED_FOR_VALIDATION"]
    strategy_version_id: UUID
    runtime: Literal[
        "simple_trend_filter_exit_continuity_grace_target_percent@1.0.0"
    ]
    corporate_action_qualification_hash: Sha256Hex
    corporate_action_binding_hash: Sha256Hex
    validation_revision_binding_hash: Sha256Hex
    corporate_action_component_hashes: tuple[Sha256Hex, Sha256Hex, Sha256Hex]
    corporate_action_accounting: Literal["Corporate Action Accounting v1"]
    execution_cost_hash: Sha256Hex
    strategy_matrix: tuple[ValidationStrategyRunLock, ...] = Field(
        min_length=6, max_length=6
    )
    expected_git_commit: GitCommitHex
    expected_code_hash: Sha256Hex
    issued_state: Literal["ISSUED"]
    used_state: Literal["UNUSED"]
    one_time: Literal[True]
    replay_consumes_second_authorization: Literal[False]
    provider_access: Literal["PROHIBITED"]
    year_2027_access: Literal["PROHIBITED"]
    purpose: Literal["ECONOMIC_CARRY_VALIDATION_EXECUTION"]
    authorization_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        protocol: EconomicCarryValidationProtocol,
        seal: EconomicCarryValidationSeal,
        *,
        issued_at: datetime,
        expected_git_commit: str,
        expected_code_hash: str,
    ) -> EconomicCarryValidationExecutionAuthorization:
        if seal.protocol_hash != protocol.protocol_hash or issued_at < seal.sealed_at:
            raise ValueError("Authorization cannot precede or differ from its Seal.")
        values: dict[str, object] = {
            "authorization_id": uuid4(),
            "issued_at": issued_at,
            "protocol_hash": protocol.protocol_hash,
            "seal_hash": seal.seal_hash,
            "validation_snapshot_id": protocol.validation_snapshot_id,
            "validation_snapshot_hash": protocol.validation_snapshot_hash,
            "comparator_parameter_hash": protocol.comparator.parameter_hash,
            "selected_parameter_hash": protocol.selected_candidate.parameter_hash,
            "forbidden_parameter_hash": protocol.forbidden_candidate.parameter_hash,
            "forbidden_candidate_status": (
                protocol.forbidden_candidate.validation_status
            ),
            "strategy_version_id": protocol.strategy_version_id,
            "runtime": protocol.strategy_runtime,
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
            "expected_git_commit": expected_git_commit,
            "expected_code_hash": expected_code_hash,
            "issued_state": "ISSUED",
            "used_state": "UNUSED",
            "one_time": True,
            "replay_consumes_second_authorization": False,
            "provider_access": "PROHIBITED",
            "year_2027_access": "PROHIBITED",
            "purpose": "ECONOMIC_CARRY_VALIDATION_EXECUTION",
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
            self.validation_snapshot_id != VALIDATION_SNAPSHOT_ID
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
            or self.authorization_hash != compute_authorization_hash(self)
        ):
            raise ValueError("Economic Carry Validation authorization changed.")
        return self


def compute_authorization_hash(
    authorization: EconomicCarryValidationExecutionAuthorization,
) -> str:
    payload = authorization.model_dump(
        mode="json",
        exclude={"authorization_id", "issued_at", "authorization_hash"},
    )
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


class EconomicCarryValidationAccessGuard:
    """Reject Validation access until the exact future one-time grant exists."""

    @staticmethod
    def require_strategy_access(
        *,
        protocol: EconomicCarryValidationProtocol,
        seal: EconomicCarryValidationSeal | None,
        authorization: EconomicCarryValidationExecutionAuthorization | None,
        snapshot_id: UUID,
        snapshot_hash: str,
        strategy_version_id: UUID,
        parameter_hash: str,
        role: str,
        instrument: ValidationInstrument,
        range_: ProtocolRange,
        access_source: str,
    ) -> None:
        if parameter_hash == FORBIDDEN_PARAMETER_HASH:
            raise ResearchProtocolError(
                "Candidate 2 is not authorized for Validation rescue."
            )
        expected_role = {
            COMPARATOR_PARAMETER_HASH: "FIXED_VALIDATION_COMPARATOR",
            SELECTED_PARAMETER_HASH: "DEVELOPMENT_SELECTED_VALIDATION_CANDIDATE",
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
            or snapshot_id != protocol.validation_snapshot_id
            or authorization.validation_snapshot_id != snapshot_id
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
            or authorization.forbidden_candidate_status
            != "NOT_AUTHORIZED_FOR_VALIDATION"
        ):
            raise ResearchProtocolError("Validation exact authorization differs.")
        if not any(
            item.instrument == instrument
            and item.parameter_hash == parameter_hash
            and item.role == role
            for item in authorization.strategy_matrix
        ):
            raise ResearchProtocolError("Validation run matrix identity differs.")
