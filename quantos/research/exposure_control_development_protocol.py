"""Immutable M1-31 Exposure Control Development protocol and decision rules."""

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
from quantos.strategy.research.exposure_control import (
    FORMAL_EXPOSURE_CONTROL_CANDIDATES,
)
from quantos.strategy.research.exposure_control_specification import (
    EXPOSURE_CONTROL_CODE,
    EXPOSURE_CONTROL_VERSION,
)

EXPOSURE_CONTROL_DEVELOPMENT_PROTOCOL_VERSION: Literal[1] = 1
PROTOCOL_NAMESPACE = UUID("2c637f43-eeba-53bb-9541-c7d4db1175d0")
HYPOTHESIS_3_HASH = "1a9a9fdee69fad4b484184c3c1568588c425128b9a663b355d85d422d7c99085"
M1_16_LEDGER_HASH = "5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb"
M1_29_READINESS_HASH = (
    "c115da0d43eee6898c1570e29722af08342831b542d634de91e60942500521ba"
)
M1_30_SEMANTIC_SPECIFICATION_HASH = (
    "8dd885e4b9042b10fe75a0ffc4d1e8ab0ba45f32b061414222a43f02f5ace62a"
)
M1_30_READINESS_AMENDMENT_HASH = (
    "6a765eaad5fb32105985d4e8eb9443f33e6b831ef37d9e2b39505ba455232a3e"
)
DEVELOPMENT_SNAPSHOT_HASH = (
    "9d6fb8c1a13b7e4c8785ec3da1e75d2ec6d35dddf676020a3d2a7fcf6dba0f60"
)
VALIDATION_SNAPSHOT_HASH = (
    "1ab949c87dc4c7604e4f5363aeb93ca41f9245a567529e0cf45d1b742a7556d6"
)
EXECUTION_COST_HASH = "62610d477ccd0d90910d7a69837a8f4c1257a252685900814f417d9e7a8cd133"
ORIGINAL_HYPOTHESIS_STATEMENT = (
    "A predeclared exposure-control mechanism may preserve some risk reduction "
    "while making the opportunity cost of cash explicit."
)
PRIMARY_EXPOSURE_METRICS = (
    "raw_regime_transition_count",
    "on_regime_bar_count",
    "off_regime_bar_count",
    "average_target_exposure",
    "average_capital_deployed",
    "average_cash_fraction",
    "minimum_capital_deployed",
    "maximum_capital_deployed",
    "time_with_nonzero_market_exposure",
    "target_exposure_change_count",
    "turnover",
    "execution_cost",
)
ECONOMIC_RISK_METRICS = (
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
    "on_state_target_percent=1",
    "raw_regime=close > visible SMA5",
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
    "candidate requires tradeoff support on at least 2 of 3 instruments",
    "if only 0.25 passes, select 0.25",
    "if only 0.50 passes, select 0.50",
    "if both pass, select 0.25 as the smaller exposure change",
    "if neither passes, select NONE",
    "implementation anomaly blocks normal selection",
    "return ranking cannot override the rule",
    "Sharpe and CAGR are descriptive and cannot override the rule",
)

Instrument = Literal["SPY", "QQQ", "IWM"]
CandidateRole = Literal[
    "FIXED_BASELINE", "MODEST_EXPOSURE_FLOOR", "MODERATE_EXPOSURE_FLOOR"
]
InstrumentTradeoffState = Literal[
    "EXPOSURE_CONTROL_TRADEOFF_SUPPORTED",
    "EXPOSURE_CONTROL_TRADEOFF_NOT_SUPPORTED",
    "MECHANISM_IMPLEMENTATION_ANOMALY",
]
CandidateTradeoffState = Literal[
    "MULTI_INSTRUMENT_TRADEOFF_CRITERION_PASS",
    "MULTI_INSTRUMENT_TRADEOFF_CRITERION_FAIL",
    "MECHANISM_IMPLEMENTATION_ANOMALY",
]
CandidateSelection = Literal["0.25", "0.50", "NONE", "MECHANISM_IMPLEMENTATION_ANOMALY"]


class ProtocolRange(DomainModel):
    start: date
    end_exclusive: date

    @model_validator(mode="after")
    def validate_range(self) -> Self:
        if self.end_exclusive <= self.start:
            raise ValueError("Protocol range must be positive and end-exclusive.")
        return self


def _candidate_role(value: Decimal) -> CandidateRole:
    roles: dict[Decimal, CandidateRole] = {
        Decimal("0"): "FIXED_BASELINE",
        Decimal("0.25"): "MODEST_EXPOSURE_FLOOR",
        Decimal("0.50"): "MODERATE_EXPOSURE_FLOOR",
    }
    try:
        return roles[value]
    except KeyError:
        raise ValueError("Formal Exposure Control candidate is not frozen.") from None


class ExposureCandidateLock(DomainModel):
    off_state_target_percent: Decimal
    role: CandidateRole
    parameter_hash: Sha256Hex

    @classmethod
    def create(cls, value: Decimal) -> ExposureCandidateLock:
        return cls(
            off_state_target_percent=value,
            role=_candidate_role(value),
            parameter_hash=exposure_control_parameter_hash(value),
        )

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        if self.role != _candidate_role(
            self.off_state_target_percent
        ) or self.parameter_hash != exposure_control_parameter_hash(
            self.off_state_target_percent
        ):
            raise ValueError("Exposure Control candidate identity differs.")
        return self


class ExposureMechanismMetrics(DomainModel):
    raw_regime_transition_count: int = Field(ge=0)
    on_regime_bar_count: int = Field(ge=0)
    off_regime_bar_count: int = Field(ge=0)
    average_target_exposure: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    average_capital_deployed: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    average_cash_fraction: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    minimum_capital_deployed: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    maximum_capital_deployed: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    time_with_nonzero_market_exposure: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    target_exposure_change_count: int = Field(ge=0)
    turnover: Decimal = Field(ge=Decimal("0"))
    execution_cost: Decimal = Field(ge=Decimal("0"))

    @model_validator(mode="after")
    def validate_bounds(self) -> Self:
        if self.minimum_capital_deployed > self.maximum_capital_deployed:
            raise ValueError("Capital-deployment bounds are inconsistent.")
        return self


class EconomicRiskMetrics(DomainModel):
    total_return: Decimal
    cagr: Decimal | None
    max_drawdown: Decimal = Field(le=Decimal("0"))
    annualized_volatility: Decimal = Field(ge=Decimal("0"))
    sharpe_ratio: Decimal | None
    dividend_income: Decimal = Field(ge=Decimal("0"))
    ending_equity: Decimal = Field(gt=Decimal("0"))


class InstrumentTradeoffDecision(DomainModel):
    instrument: Instrument
    candidate: Decimal
    raw_regime_invariant: bool
    exposure_mapping_integrity: bool
    fully_invested_boundary_preserved: bool
    opportunity_cost_direction_supported: bool
    volatility_boundary_preserved: bool
    max_drawdown_boundary_preserved: bool
    risk_reduction_preserved: bool
    state: InstrumentTradeoffState


class CandidateTradeoffDecision(DomainModel):
    candidate: Decimal
    instruments: tuple[
        InstrumentTradeoffDecision,
        InstrumentTradeoffDecision,
        InstrumentTradeoffDecision,
    ]
    supported_instrument_count: int = Field(ge=0, le=3)
    state: CandidateTradeoffState

    @classmethod
    def create(
        cls,
        candidate: Decimal,
        instruments: tuple[
            InstrumentTradeoffDecision,
            InstrumentTradeoffDecision,
            InstrumentTradeoffDecision,
        ],
    ) -> CandidateTradeoffDecision:
        if candidate not in (Decimal("0.25"), Decimal("0.50")):
            raise ValueError("Only nonbaseline frozen candidates are selectable.")
        if tuple(item.instrument for item in instruments) != ("SPY", "QQQ", "IWM"):
            raise ValueError("Tradeoff decision universe must be SPY, QQQ, IWM.")
        if any(item.candidate != candidate for item in instruments):
            raise ValueError("Instrument decisions use another candidate.")
        anomaly = any(
            item.state == "MECHANISM_IMPLEMENTATION_ANOMALY" for item in instruments
        )
        supported = sum(
            item.state == "EXPOSURE_CONTROL_TRADEOFF_SUPPORTED" for item in instruments
        )
        state: CandidateTradeoffState = (
            "MECHANISM_IMPLEMENTATION_ANOMALY"
            if anomaly
            else "MULTI_INSTRUMENT_TRADEOFF_CRITERION_PASS"
            if supported >= 2
            else "MULTI_INSTRUMENT_TRADEOFF_CRITERION_FAIL"
        )
        return cls(
            candidate=candidate,
            instruments=instruments,
            supported_instrument_count=supported,
            state=state,
        )


class ExposureControlDevelopmentProtocol(DomainModel):
    protocol_version: Literal[1] = EXPOSURE_CONTROL_DEVELOPMENT_PROTOCOL_VERSION
    protocol_id: UUID
    hypothesis_name: Literal["Exposure Control"]
    hypothesis_hash: Sha256Hex
    original_hypothesis_statement: NonEmptyStr
    ledger_hash: Sha256Hex
    historical_m1_29_readiness_hash: Sha256Hex
    historical_m1_29_readiness_state: Literal["NOT_READY"]
    semantic_specification_hash: Sha256Hex
    semantic_supplement_provenance: Literal[
        "M1-30_ARCHITECTURE_APPROVED_SEMANTIC_SUPPLEMENT"
    ]
    readiness_amendment_hash: Sha256Hex
    current_readiness_state: Literal["READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE"]
    strategy_version_id: UUID
    strategy_version_status: Literal["TESTING"]
    strategy_spec_hash: Sha256Hex
    strategy_code_hash: Sha256Hex
    strategy_git_commit: GitCommitHex
    runtime_id: Literal["simple_trend_filter_exposure_control_target_percent"]
    runtime_version: Literal["1.0.0"]
    baseline_identity: Literal["simple_trend_filter_target_percent@1.0.0"]
    only_independent_variable: Literal["off_state_target_percent"]
    candidates: tuple[ExposureCandidateLock, ...]
    candidate_expansion_prohibited: Literal[True]
    candidate_075_exclusion_reason: NonEmptyStr
    candidate_100_exclusion_reason: NonEmptyStr
    raw_regime_semantics: Literal["CLOSE_GREATER_THAN_VISIBLE_SMA5_IS_ON_OTHERWISE_OFF"]
    on_state_target_percent: Decimal
    off_state_mapping: Literal["TARGET_PERCENT_EQUALS_FROZEN_OFF_STATE_TARGET_PERCENT"]
    initial_off_behavior: Literal["FIRST_FORMAL_OFF_BAR_USES_FROZEN_OFF_STATE_TARGET"]
    on_to_off_behavior: Literal["TARGET_CHANGES_TO_FROZEN_OFF_STATE_TARGET"]
    off_to_on_behavior: Literal["TARGET_CHANGES_TO_1"]
    same_state_idempotency: Literal["UNCHANGED_TARGET_DOES_NOT_EMIT_REDUNDANT_INTENT"]
    path_dependence: Literal["NONE"]
    volatility_dependency: Literal["NONE"]
    signal_persistence: Literal["DISABLED"]
    holding_constraint: Literal["DISABLED"]
    combination_authorized: Literal[False]
    fixed_variables: tuple[NonEmptyStr, ...]
    primary_exposure_metrics: tuple[NonEmptyStr, ...]
    economic_risk_metrics: tuple[NonEmptyStr, ...]
    raw_regime_invariance_rule: NonEmptyStr
    exposure_mapping_integrity_rule: NonEmptyStr
    opportunity_cost_criterion: NonEmptyStr
    risk_preservation_criterion: NonEmptyStr
    per_instrument_tradeoff_criterion: NonEmptyStr
    minimum_supporting_instruments: Literal[2]
    selection_rules: tuple[NonEmptyStr, ...]
    smaller_change_preference: Literal["SELECT_0.25_WHEN_0.25_AND_0.50_BOTH_PASS"]
    return_ranking_allowed: Literal[False]
    sharpe_override_allowed: Literal[False]
    cagr_override_allowed: Literal[False]
    turnover_cost_evidence_role: Literal[
        "DESCRIPTIVE_NOT_FORMAL_TRADEOFF_PASS_CONDITION"
    ]
    universe: tuple[Literal["SPY", "QQQ", "IWM"], ...]
    initial_cash: Literal["10000 USD PER INSTRUMENT_CANDIDATE_OR_BENCHMARK"]
    benchmark_runtime: Literal["fully_invested_buy_and_hold@1.0.0"]
    development_snapshot_hash: Sha256Hex
    development_range: ProtocolRange
    technical_context_range: ProtocolRange
    development_dataset_status: Literal["MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET"]
    validation_snapshot_hash: Sha256Hex
    validation_dataset_status: Literal["MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET"]
    validation_status: Literal["NOT_EXECUTED_FOR_EXPOSURE_CONTROL"]
    contamination_disclosure: tuple[NonEmptyStr, ...] = Field(min_length=1)
    execution_cost_hash: Sha256Hex
    execution: Literal["NEXT_BAR_CLOSE"]
    position_sizing: Literal["TARGET_PERCENT v1"]
    adjustment: Literal["NONE"]
    corporate_action_accounting: Literal["v1"]
    development_reservation: Literal["EXPOSURE_CONTROL_DEVELOPMENT_RESERVED"]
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
    ) -> ExposureControlDevelopmentProtocol:
        values: dict[str, object] = {
            "hypothesis_name": "Exposure Control",
            "hypothesis_hash": HYPOTHESIS_3_HASH,
            "original_hypothesis_statement": ORIGINAL_HYPOTHESIS_STATEMENT,
            "ledger_hash": M1_16_LEDGER_HASH,
            "historical_m1_29_readiness_hash": M1_29_READINESS_HASH,
            "historical_m1_29_readiness_state": "NOT_READY",
            "semantic_specification_hash": M1_30_SEMANTIC_SPECIFICATION_HASH,
            "semantic_supplement_provenance": (
                "M1-30_ARCHITECTURE_APPROVED_SEMANTIC_SUPPLEMENT"
            ),
            "readiness_amendment_hash": M1_30_READINESS_AMENDMENT_HASH,
            "current_readiness_state": "READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE",
            "strategy_version_id": strategy_version_id,
            "strategy_version_status": "TESTING",
            "strategy_spec_hash": strategy_spec_hash,
            "strategy_code_hash": strategy_code_hash,
            "strategy_git_commit": strategy_git_commit,
            "runtime_id": EXPOSURE_CONTROL_CODE,
            "runtime_version": EXPOSURE_CONTROL_VERSION,
            "baseline_identity": "simple_trend_filter_target_percent@1.0.0",
            "only_independent_variable": "off_state_target_percent",
            "candidates": tuple(
                ExposureCandidateLock.create(v)
                for v in FORMAL_EXPOSURE_CONTROL_CANDIDATES
            ),
            "candidate_expansion_prohibited": True,
            "candidate_075_exclusion_reason": (
                "0.75 is legal but too near fully invested for the first round "
                "and weakens identification of preserved risk reduction."
            ),
            "candidate_100_exclusion_reason": (
                "1.00 maps ON and OFF to fully invested, removes regime effect, "
                "and belongs only to the Benchmark."
            ),
            "raw_regime_semantics": (
                "CLOSE_GREATER_THAN_VISIBLE_SMA5_IS_ON_OTHERWISE_OFF"
            ),
            "on_state_target_percent": Decimal("1"),
            "off_state_mapping": (
                "TARGET_PERCENT_EQUALS_FROZEN_OFF_STATE_TARGET_PERCENT"
            ),
            "initial_off_behavior": "FIRST_FORMAL_OFF_BAR_USES_FROZEN_OFF_STATE_TARGET",
            "on_to_off_behavior": "TARGET_CHANGES_TO_FROZEN_OFF_STATE_TARGET",
            "off_to_on_behavior": "TARGET_CHANGES_TO_1",
            "same_state_idempotency": "UNCHANGED_TARGET_DOES_NOT_EMIT_REDUNDANT_INTENT",
            "path_dependence": "NONE",
            "volatility_dependency": "NONE",
            "signal_persistence": "DISABLED",
            "holding_constraint": "DISABLED",
            "combination_authorized": False,
            "fixed_variables": FIXED_VARIABLES,
            "primary_exposure_metrics": PRIMARY_EXPOSURE_METRICS,
            "economic_risk_metrics": ECONOMIC_RISK_METRICS,
            "raw_regime_invariance_rule": (
                "All candidates on one instrument must have identical raw "
                "transitions and ON/OFF bar counts."
            ),
            "exposure_mapping_integrity_rule": (
                "With OFF bars, a nonzero candidate must increase average target "
                "and capital deployment, reduce cash, and remain below fully "
                "invested target exposure."
            ),
            "opportunity_cost_criterion": (
                "candidate total_return >= same-instrument Candidate 0 total_return"
            ),
            "risk_preservation_criterion": (
                "candidate volatility <= fully invested Benchmark and candidate "
                "max_drawdown >= fully invested Benchmark"
            ),
            "per_instrument_tradeoff_criterion": (
                "mapping integrity, return direction, volatility boundary, and "
                "drawdown boundary all pass without anomaly"
            ),
            "minimum_supporting_instruments": 2,
            "selection_rules": SELECTION_RULES,
            "smaller_change_preference": "SELECT_0.25_WHEN_0.25_AND_0.50_BOTH_PASS",
            "return_ranking_allowed": False,
            "sharpe_override_allowed": False,
            "cagr_override_allowed": False,
            "turnover_cost_evidence_role": (
                "DESCRIPTIVE_NOT_FORMAL_TRADEOFF_PASS_CONDITION"
            ),
            "universe": ("SPY", "QQQ", "IWM"),
            "initial_cash": "10000 USD PER INSTRUMENT_CANDIDATE_OR_BENCHMARK",
            "benchmark_runtime": "fully_invested_buy_and_hold@1.0.0",
            "development_snapshot_hash": DEVELOPMENT_SNAPSHOT_HASH,
            "development_range": ProtocolRange(
                start=date(2010, 1, 1), end_exclusive=date(2018, 1, 1)
            ),
            "technical_context_range": ProtocolRange(
                start=date(2009, 12, 1), end_exclusive=date(2010, 1, 1)
            ),
            "development_dataset_status": "MULTI_HYPOTHESIS_OBSERVED_RESEARCH_DATASET",
            "validation_snapshot_hash": VALIDATION_SNAPSHOT_HASH,
            "validation_dataset_status": "MULTI_HYPOTHESIS_OBSERVED_VALIDATION_DATASET",
            "validation_status": "NOT_EXECUTED_FOR_EXPOSURE_CONTROL",
            "contamination_disclosure": (
                "2010-2017 and 2018-2021 were observed under Hypotheses 1 and 2.",
                "Hypothesis 3 has not executed on Development or Validation.",
                (
                    "Neither range is globally unseen; 2025 is consumed and "
                    "2026 partially evaluated."
                ),
            ),
            "execution_cost_hash": EXECUTION_COST_HASH,
            "execution": "NEXT_BAR_CLOSE",
            "position_sizing": "TARGET_PERCENT v1",
            "adjustment": "NONE",
            "corporate_action_accounting": "v1",
            "development_reservation": "EXPOSURE_CONTROL_DEVELOPMENT_RESERVED",
            "year_2027_state": "NOT_FETCHED / NOT_OBSERVED",
            "year_2027_metadata_count": 0,
            "approval_count": 0,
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
        if (
            tuple(item.off_state_target_percent for item in self.candidates)
            != FORMAL_EXPOSURE_CONTROL_CANDIDATES
            or self.hypothesis_hash != HYPOTHESIS_3_HASH
            or self.ledger_hash != M1_16_LEDGER_HASH
            or self.historical_m1_29_readiness_hash != M1_29_READINESS_HASH
            or self.semantic_specification_hash != M1_30_SEMANTIC_SPECIFICATION_HASH
            or self.readiness_amendment_hash != M1_30_READINESS_AMENDMENT_HASH
            or self.primary_exposure_metrics != PRIMARY_EXPOSURE_METRICS
            or self.economic_risk_metrics != ECONOMIC_RISK_METRICS
            or self.fixed_variables != FIXED_VARIABLES
            or self.selection_rules != SELECTION_RULES
            or self.execution_cost_hash != EXECUTION_COST_HASH
            or self.on_state_target_percent != 1
        ):
            raise ValueError("Exposure Control Development protocol differs.")
        expected = compute_protocol_hash(self)
        if self.protocol_hash != expected or self.protocol_id != uuid5(
            PROTOCOL_NAMESPACE, expected
        ):
            raise ValueError("Exposure Control protocol identity is inconsistent.")
        return self


def evaluate_instrument_tradeoff(
    *,
    instrument: Instrument,
    candidate: Decimal,
    baseline_mechanism: ExposureMechanismMetrics,
    candidate_mechanism: ExposureMechanismMetrics,
    baseline_economic: EconomicRiskMetrics,
    candidate_economic: EconomicRiskMetrics,
    benchmark_economic: EconomicRiskMetrics,
) -> InstrumentTradeoffDecision:
    if candidate not in (Decimal("0.25"), Decimal("0.50")):
        raise ValueError("Tradeoff evaluation requires Candidate 0.25 or 0.50.")
    raw_invariant = (
        candidate_mechanism.raw_regime_transition_count
        == baseline_mechanism.raw_regime_transition_count
        and candidate_mechanism.on_regime_bar_count
        == baseline_mechanism.on_regime_bar_count
        and candidate_mechanism.off_regime_bar_count
        == baseline_mechanism.off_regime_bar_count
    )
    mapping, boundary = True, True
    if candidate_mechanism.off_regime_bar_count > 0:
        mapping = (
            candidate_mechanism.average_target_exposure
            > baseline_mechanism.average_target_exposure
            and candidate_mechanism.average_capital_deployed
            > baseline_mechanism.average_capital_deployed
            and candidate_mechanism.average_cash_fraction
            < baseline_mechanism.average_cash_fraction
        )
        boundary = candidate_mechanism.average_target_exposure < Decimal("1")
    opportunity = candidate_economic.total_return >= baseline_economic.total_return
    volatility = (
        candidate_economic.annualized_volatility
        <= benchmark_economic.annualized_volatility
    )
    drawdown = candidate_economic.max_drawdown >= benchmark_economic.max_drawdown
    risk, anomaly = (
        volatility and drawdown,
        not raw_invariant or not mapping or not boundary,
    )
    supported = mapping and opportunity and risk and not anomaly
    state: InstrumentTradeoffState = (
        "MECHANISM_IMPLEMENTATION_ANOMALY"
        if anomaly
        else "EXPOSURE_CONTROL_TRADEOFF_SUPPORTED"
        if supported
        else "EXPOSURE_CONTROL_TRADEOFF_NOT_SUPPORTED"
    )
    return InstrumentTradeoffDecision(
        instrument=instrument,
        candidate=candidate,
        raw_regime_invariant=raw_invariant,
        exposure_mapping_integrity=mapping,
        fully_invested_boundary_preserved=boundary,
        opportunity_cost_direction_supported=opportunity,
        volatility_boundary_preserved=volatility,
        max_drawdown_boundary_preserved=drawdown,
        risk_reduction_preserved=risk,
        state=state,
    )


def select_development_candidate(
    candidate_025: CandidateTradeoffDecision, candidate_050: CandidateTradeoffDecision
) -> CandidateSelection:
    if candidate_025.candidate != Decimal("0.25") or candidate_050.candidate != Decimal(
        "0.50"
    ):
        raise ValueError("Selection requires Candidate 0.25 then Candidate 0.50.")
    if "MECHANISM_IMPLEMENTATION_ANOMALY" in (candidate_025.state, candidate_050.state):
        return "MECHANISM_IMPLEMENTATION_ANOMALY"
    if candidate_025.state == "MULTI_INSTRUMENT_TRADEOFF_CRITERION_PASS":
        return "0.25"
    if candidate_050.state == "MULTI_INSTRUMENT_TRADEOFF_CRITERION_PASS":
        return "0.50"
    return "NONE"


def protocol_document(
    protocol: ExposureControlDevelopmentProtocol,
) -> dict[str, object]:
    return protocol.model_dump(mode="json", exclude={"protocol_id", "protocol_hash"})


def compute_protocol_hash(protocol: ExposureControlDevelopmentProtocol) -> str:
    return hashlib.sha256(canonical_json_bytes(protocol_document(protocol))).hexdigest()


def exposure_control_parameter_hash(value: Decimal) -> str:
    if type(value) is not Decimal or value not in FORMAL_EXPOSURE_CONTROL_CANDIDATES:
        raise ValueError("Formal Exposure Control parameter is not frozen.")
    payload = {
        "parameter_schema_version": 1,
        "parameters": [
            {
                "name": "off_state_target_percent",
                "type": "decimal",
                "value": str(value),
            },
            {"name": "on_state_target_percent", "type": "decimal", "value": "1"},
            {"name": "sma_period", "type": "integer", "value": 5},
        ],
        "runtime_id": EXPOSURE_CONTROL_CODE,
        "runtime_version": EXPOSURE_CONTROL_VERSION,
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()
