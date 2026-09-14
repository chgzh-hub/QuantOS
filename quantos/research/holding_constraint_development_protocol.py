"""Immutable M1-24 Holding Constraint Development protocol."""

from __future__ import annotations

import hashlib
from datetime import date
from typing import Any, Literal, Self, cast
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import GitCommitHex, Sha256Hex
from quantos.core.types import NonEmptyStr
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.holding_constraint_readiness_models import (
    HoldingCounterSemantics,
)
from quantos.strategy.research.holding_constraint_specification import (
    HOLDING_CONSTRAINT_CODE,
    HOLDING_CONSTRAINT_VERSION,
)

HOLDING_CONSTRAINT_DEVELOPMENT_PROTOCOL_VERSION: Literal[1] = 1
PROTOCOL_NAMESPACE = UUID("77c8ac50-7876-4b0f-8db2-3e4585453a7a")
HYPOTHESIS_1_CLOSURE_HASH = (
    "afcd33caa749a12ae711af83b68294f02efd78ed039d885608ece580c35c1717"
)
HOLDING_CONSTRAINT_READINESS_HASH = (
    "6edfe58c0f101ad25c9c3f6c414126c62a2191fe7d801ec67cd9119ed523f48f"
)
HOLDING_CONSTRAINT_HYPOTHESIS_HASH = (
    "a383114b7db79f2c4bcb95066665b9437087da8f11b23386bf4afedcc784c6a2"
)
M1_16_LEDGER_HASH = (
    "5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb"
)
DEVELOPMENT_SNAPSHOT_HASH = (
    "9d6fb8c1a13b7e4c8785ec3da1e75d2ec6d35dddf676020a3d2a7fcf6dba0f60"
)
VALIDATION_SNAPSHOT_HASH = (
    "1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6"
)
EXECUTION_COST_HASH = (
    "62610d477ccd0d90910d7a69837a8f4c1257a252685900814f417d9e7a8cd133"
)
HOLDING_CANDIDATES = (0, 2, 3)
PRIMARY_MECHANISM_METRICS = (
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
FIXED_VARIABLES = (
    "sma_period=5",
    "target_percent=1",
    "baseline entry condition",
    "cost_hash=" + EXECUTION_COST_HASH,
    "execution=NEXT_BAR_CLOSE",
    "position_sizing=TARGET_PERCENT v1",
    "initial_cash=10000 USD per independent run",
    "benchmark=fully_invested_buy_and_hold@1.0.0",
    "adjustment=NONE",
    "corporate_action_accounting=v1",
    "long-only, cash-only, no leverage, no short",
)
SELECTION_RULES = (
    "candidate must not increase short_cycle_count",
    "candidate must not increase short_cycle_ratio",
    "candidate must not increase turnover",
    "candidate must not increase execution_cost",
    "candidate average_holding_duration must not decrease",
    "mechanism directions must hold on at least 2 of 3 instruments",
    "if only candidate 2 qualifies, select 2",
    "if only candidate 3 qualifies, select 3",
    "if candidates 2 and 3 qualify, select 2 as the smaller change",
    "if neither candidate qualifies, select NONE",
    "return, CAGR, Sharpe, and Benchmark-relative return cannot override",
)


class ProtocolRange(DomainModel):
    start: date
    end_exclusive: date

    @model_validator(mode="after")
    def validate_range(self) -> Self:
        if self.end_exclusive <= self.start:
            raise ValueError("Protocol range must be positive and end-exclusive.")
        return self


class HoldingCandidateLock(DomainModel):
    minimum_holding_bars: Literal[0, 2, 3]
    parameter_hash: Sha256Hex

    @classmethod
    def create(
        cls, minimum_holding_bars: Literal[0, 2, 3]
    ) -> HoldingCandidateLock:
        return cls(
            minimum_holding_bars=minimum_holding_bars,
            parameter_hash=holding_parameter_hash(minimum_holding_bars),
        )

    @model_validator(mode="after")
    def validate_hash(self) -> Self:
        if self.parameter_hash != holding_parameter_hash(
            self.minimum_holding_bars
        ):
            raise ValueError("Holding candidate parameter hash is inconsistent.")
        return self


class HoldingConstraintDevelopmentProtocol(DomainModel):
    """A deterministic reservation artifact that does not execute research."""

    protocol_version: Literal[1] = HOLDING_CONSTRAINT_DEVELOPMENT_PROTOCOL_VERSION
    protocol_id: UUID
    hypothesis_1_closure_hash: Sha256Hex
    hypothesis_hash: Sha256Hex
    ledger_hash: Sha256Hex
    readiness_hash: Sha256Hex
    baseline_runtime: Literal["simple_trend_filter_target_percent@1.0.0"]
    runtime_id: Literal["simple_trend_filter_min_holding_target_percent"]
    runtime_version: Literal["1.0.0"]
    strategy_version_id: UUID
    strategy_version_status: Literal["TESTING"]
    strategy_spec_hash: Sha256Hex
    strategy_code_hash: Sha256Hex
    strategy_git_commit: GitCommitHex
    universe: tuple[Literal["SPY", "QQQ", "IWM"], ...]
    candidates: tuple[HoldingCandidateLock, ...]
    only_independent_variable: Literal["minimum_holding_bars"]
    baseline_minimum_holding_bars: Literal[0]
    candidate_1_exclusion_reason: NonEmptyStr
    candidate_5_exclusion_reason: NonEmptyStr
    entry_semantics: Literal["UNCHANGED_BASELINE_SMA5_ENTRY"]
    counter_semantics: HoldingCounterSemantics
    exit_gate_semantics: Literal[
        "CURRENT_RAW_OFF_EXIT_ELIGIBLE_ONLY_WHEN_COUNTER_GTE_MINIMUM"
    ]
    suppressed_exit_definition: Literal[
        "RAW_OFF_BASELINE_EXIT_CALLBACK_BLOCKED_BEFORE_MINIMUM_IS_MET"
    ]
    suppressed_exits_queued: Literal[False]
    counter_resets_after_filled_exit: Literal[True]
    multi_instrument_state_isolated: Literal[True]
    signal_persistence_enabled: Literal[False]
    whipsaw_definition: Literal["CLOSED_CYCLE_EXIT_WITHIN_5_EVALUATION_BARS"]
    fixed_variables: tuple[NonEmptyStr, ...]
    primary_mechanism_metrics: tuple[NonEmptyStr, ...]
    economic_metrics: tuple[NonEmptyStr, ...]
    selection_rules: tuple[NonEmptyStr, ...]
    minimum_supporting_instruments: Literal[2]
    economic_override_allowed: Literal[False]
    anti_combination_rule: Literal[
        "SIGNAL_PERSISTENCE_COMBINATION_REQUIRES_NEW_PREREGISTERED_HYPOTHESIS"
    ]
    development_snapshot_hash: Sha256Hex
    development_range: ProtocolRange
    technical_context_range: ProtocolRange
    development_dataset_status: Literal["REUSED_OBSERVED_RESEARCH_DATASET"]
    validation_snapshot_hash: Sha256Hex
    validation_status: Literal["NOT_EXECUTED_FOR_HOLDING_CONSTRAINT"]
    contamination_disclosure: tuple[NonEmptyStr, ...] = Field(min_length=1)
    benchmark_runtime: Literal["fully_invested_buy_and_hold@1.0.0"]
    initial_cash: Literal["10000 USD"]
    execution_cost_hash: Sha256Hex
    execution: Literal["NEXT_BAR_CLOSE"]
    position_sizing: Literal["TARGET_PERCENT v1"]
    adjustment: Literal["NONE"]
    corporate_action_accounting: Literal["v1"]
    development_reservation: Literal["HOLDING_CONSTRAINT_DEVELOPMENT_RESERVED"]
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_metadata_count: Literal[0]
    approval_count: Literal[0]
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
    ) -> HoldingConstraintDevelopmentProtocol:
        values: dict[str, object] = {
            "protocol_version": 1,
            "hypothesis_1_closure_hash": HYPOTHESIS_1_CLOSURE_HASH,
            "hypothesis_hash": HOLDING_CONSTRAINT_HYPOTHESIS_HASH,
            "ledger_hash": M1_16_LEDGER_HASH,
            "readiness_hash": HOLDING_CONSTRAINT_READINESS_HASH,
            "baseline_runtime": "simple_trend_filter_target_percent@1.0.0",
            "runtime_id": HOLDING_CONSTRAINT_CODE,
            "runtime_version": HOLDING_CONSTRAINT_VERSION,
            "strategy_version_id": strategy_version_id,
            "strategy_version_status": "TESTING",
            "strategy_spec_hash": strategy_spec_hash,
            "strategy_code_hash": strategy_code_hash,
            "strategy_git_commit": strategy_git_commit,
            "universe": ("SPY", "QQQ", "IWM"),
            "candidates": (
                HoldingCandidateLock.create(0),
                HoldingCandidateLock.create(2),
                HoldingCandidateLock.create(3),
            ),
            "only_independent_variable": "minimum_holding_bars",
            "baseline_minimum_holding_bars": 0,
            "candidate_1_exclusion_reason": (
                "E1 already reaches a minimum of one, so behavior may degenerate "
                "to baseline without meaningful additional exit suppression."
            ),
            "candidate_5_exclusion_reason": (
                "A minimum of five approaches mechanical elimination of the "
                "<=5-bar whipsaw definition and risks a self-proving metric."
            ),
            "entry_semantics": "UNCHANGED_BASELINE_SMA5_ENTRY",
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
            "exit_gate_semantics": (
                "CURRENT_RAW_OFF_EXIT_ELIGIBLE_ONLY_WHEN_COUNTER_GTE_MINIMUM"
            ),
            "suppressed_exit_definition": (
                "RAW_OFF_BASELINE_EXIT_CALLBACK_BLOCKED_BEFORE_MINIMUM_IS_MET"
            ),
            "suppressed_exits_queued": False,
            "counter_resets_after_filled_exit": True,
            "multi_instrument_state_isolated": True,
            "signal_persistence_enabled": False,
            "whipsaw_definition": "CLOSED_CYCLE_EXIT_WITHIN_5_EVALUATION_BARS",
            "fixed_variables": FIXED_VARIABLES,
            "primary_mechanism_metrics": PRIMARY_MECHANISM_METRICS,
            "economic_metrics": ECONOMIC_METRICS,
            "selection_rules": SELECTION_RULES,
            "minimum_supporting_instruments": 2,
            "economic_override_allowed": False,
            "anti_combination_rule": (
                "SIGNAL_PERSISTENCE_COMBINATION_REQUIRES_NEW_PREREGISTERED_HYPOTHESIS"
            ),
            "development_snapshot_hash": DEVELOPMENT_SNAPSHOT_HASH,
            "development_range": ProtocolRange(
                start=date(2010, 1, 1), end_exclusive=date(2018, 1, 1)
            ),
            "technical_context_range": ProtocolRange(
                start=date(2009, 12, 1), end_exclusive=date(2010, 1, 1)
            ),
            "development_dataset_status": "REUSED_OBSERVED_RESEARCH_DATASET",
            "validation_snapshot_hash": VALIDATION_SNAPSHOT_HASH,
            "validation_status": "NOT_EXECUTED_FOR_HOLDING_CONSTRAINT",
            "contamination_disclosure": (
                "Market history was observed under Hypothesis 1.",
                "Hypothesis 2 was listed in M1-16 before its Development execution.",
                "This independent candidate set is frozen before Development.",
                "Development and Validation are not globally unseen datasets.",
            ),
            "benchmark_runtime": "fully_invested_buy_and_hold@1.0.0",
            "initial_cash": "10000 USD",
            "execution_cost_hash": EXECUTION_COST_HASH,
            "execution": "NEXT_BAR_CLOSE",
            "position_sizing": "TARGET_PERCENT v1",
            "adjustment": "NONE",
            "corporate_action_accounting": "v1",
            "development_reservation": "HOLDING_CONSTRAINT_DEVELOPMENT_RESERVED",
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "approval_count": 0,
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
        if (
            tuple(item.minimum_holding_bars for item in self.candidates)
            != HOLDING_CANDIDATES
            or self.primary_mechanism_metrics != PRIMARY_MECHANISM_METRICS
            or self.economic_metrics != ECONOMIC_METRICS
            or self.fixed_variables != FIXED_VARIABLES
            or self.selection_rules != SELECTION_RULES
            or self.execution_cost_hash != EXECUTION_COST_HASH
        ):
            raise ValueError("Holding Constraint protocol freeze differs.")
        expected = compute_protocol_hash(self)
        if self.protocol_hash != expected:
            raise ValueError("Holding Constraint protocol hash is inconsistent.")
        if self.protocol_id != uuid5(PROTOCOL_NAMESPACE, expected):
            raise ValueError("Holding Constraint protocol ID is inconsistent.")
        return self


def protocol_document(
    protocol: HoldingConstraintDevelopmentProtocol,
) -> dict[str, object]:
    return protocol.model_dump(mode="json", exclude={"protocol_id", "protocol_hash"})


def compute_protocol_hash(protocol: HoldingConstraintDevelopmentProtocol) -> str:
    return _hash(protocol_document(protocol))


def holding_parameter_hash(minimum_holding_bars: int) -> str:
    if type(minimum_holding_bars) is not int or minimum_holding_bars not in (
        HOLDING_CANDIDATES
    ):
        raise ValueError("Holding parameter identity must be one of {0,2,3}.")
    payload = {
        "parameter_schema_version": 1,
        "parameters": [
            {
                "name": "minimum_holding_bars",
                "type": "integer",
                "value": minimum_holding_bars,
            },
            {"name": "sma_period", "type": "integer", "value": 5},
            {"name": "target_percent", "type": "decimal", "value": "1"},
        ],
        "runtime_id": HOLDING_CONSTRAINT_CODE,
        "runtime_version": HOLDING_CONSTRAINT_VERSION,
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


def _json_value(value: object) -> object:
    if isinstance(value, DomainModel):
        return value.model_dump(mode="json")
    if isinstance(value, tuple):
        return [_json_value(item) for item in value]
    return value


def _hash(document: dict[str, object]) -> str:
    payload = {key: _json_value(value) for key, value in document.items()}
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()
