"""Immutable M1-43 Economic Carry Development evaluation facts."""

from __future__ import annotations

import hashlib
from datetime import date
from decimal import Decimal
from typing import Any, Literal, Self, cast
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.economic_carry_development_protocol import (
    CORPORATE_ACTION_COMPONENT_HASHES,
    DEVELOPMENT_SNAPSHOT_HASH,
    HYPOTHESIS_5_HASH,
    M1_16_LEDGER_HASH,
    M1_41_READINESS_AMENDMENT_HASH,
    M1_41_SEMANTIC_SPECIFICATION_HASH,
    VALIDATION_SNAPSHOT_HASH,
    EconomicCarryCandidateClaimDecision,
    EconomicCarryEconomicMetrics,
    EconomicCarryEntitlementMetrics,
    EconomicCarryInstrumentClaimDecision,
    EconomicCarryMechanismDiagnostics,
    economic_carry_parameter_hash,
    select_development_candidate,
)
from quantos.research.exceptions import ResearchProtocolError

EVALUATION_VERSION: Literal[1] = 1
REPLAY_VERSION: Literal[1] = 1
EVALUATION_NAMESPACE = UUID("a38a781c-333b-58ef-8730-1e96011a2934")
REPLAY_NAMESPACE = UUID("4da26a57-c0a4-5277-bd9b-644f89babf7a")
EXPECTED_PROTOCOL_HASH = (
    "3aea90eb7eb5f50f72be645ecf9947980a1e7f54fa6c560b89ceb628e9720b7d"
)
DEVELOPMENT_EXECUTION_CA_COMPONENT_HASHES = (
    "272bb4977f310ad9592b8b2b2eaba4d3e0bb60fc70b3e7213baa6eedeb3071ea",
    "ba98f7ff5d2444d41cbb68648945d76cd75dcd56bc17cba434a3133ed26c91e0",
    "4b7feafc1282fb0485c5bc0925d06dfc91e1d19b9951b03f7967bf91b264156c",
)
InstrumentSymbol = Literal["SPY", "QQQ", "IWM"]
CandidateNumber = Literal[0, 1, 2]
SelectedCandidate = Literal[
    1,
    2,
    "NONE",
    "DEVELOPMENT_BLOCKED_BY_MECHANISM_IMPLEMENTATION_ANOMALY",
]
AnomalyState = Literal[
    "NO_IMPLEMENTATION_OR_ACCOUNTING_ANOMALY",
    "ACCOUNTING_OR_MECHANISM_IMPLEMENTATION_ANOMALY",
]
SanityState = Literal[
    "MECHANISM_AND_ACCOUNTING_SANITY_PASS",
    "ACCOUNTING_OR_MECHANISM_IMPLEMENTATION_ANOMALY",
]


class EconomicCarryDevelopmentAccessGuard:
    """Permit only the preregistered H5 Development identity and interval."""

    @staticmethod
    def require_access(*, snapshot_hash: str, start: date, end_exclusive: date) -> None:
        if snapshot_hash == VALIDATION_SNAPSHOT_HASH:
            raise ResearchProtocolError("Economic Carry Validation remains unexecuted.")
        if snapshot_hash != DEVELOPMENT_SNAPSHOT_HASH:
            raise ResearchProtocolError(
                "Only the frozen Economic Carry Development Snapshot is allowed."
            )
        if (start, end_exclusive) != (date(2010, 1, 1), date(2018, 1, 1)):
            raise ResearchProtocolError(
                "Economic Carry Development interval differs from protocol."
            )


class StrategyRunFacts(DomainModel):
    instrument: InstrumentSymbol
    exchange: Literal["ARCX", "XNAS"]
    candidate: CandidateNumber
    candidate_parameter_hash: Sha256Hex
    runtime_parameter_hash: Sha256Hex
    input_hash: Sha256Hex
    result_hash: Sha256Hex
    metrics_hash: Sha256Hex
    corporate_action_component_hash: Sha256Hex
    corporate_action_accounting_version: Literal[1]
    corporate_action_source: Literal["tiingo:eod:v1"]
    strategy_corporate_action_reads: Literal[0]
    position_path_frozen_before_accounting: Literal[True]
    diagnostics: EconomicCarryMechanismDiagnostics
    entitlement: EconomicCarryEntitlementMetrics
    economic: EconomicCarryEconomicMetrics

    @model_validator(mode="after")
    def validate_candidate(self) -> Self:
        if self.candidate_parameter_hash != economic_carry_parameter_hash(
            self.candidate
        ):
            raise ValueError("Economic Carry run candidate identity differs.")
        return self


class ResultDelta(DomainModel):
    raw_regime_transition_count: int
    executed_state_transition_count: int
    executed_off_transition_count: int
    exit_deferral_count: int
    deferred_exit_bar_count: int
    continuous_invested_bar_count: int
    time_invested: Decimal
    average_holding_duration: Decimal
    dividend_entitlement_event_count: int
    dividend_entitled_share_quantity: Decimal
    dividend_income: Decimal
    total_return: Decimal
    cagr: Decimal | None
    max_drawdown: Decimal
    annualized_volatility: Decimal
    sharpe_ratio: Decimal | None
    turnover: Decimal
    execution_cost: Decimal
    ending_equity: Decimal


class CandidateDelta(DomainModel):
    instrument: InstrumentSymbol
    candidate: Literal[1, 2]
    delta: ResultDelta


class GraceZeroRealDataIdentity(DomainModel):
    instrument: InstrumentSymbol
    evaluation_bar_count: int = Field(gt=0)
    equality_bar_count: int = Field(ge=0)
    baseline_sequence_hash: Sha256Hex
    candidate_zero_sequence_hash: Sha256Hex
    baseline_transition_count: int = Field(ge=0)
    candidate_zero_transition_count: int = Field(ge=0)
    first_evaluation_state: Literal["ON", "OFF"]
    final_state: Literal["ON", "OFF"]
    equality_semantics_verified: Literal[True]
    complete_sequence_equal: bool
    passed: bool

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        expected = (
            self.baseline_sequence_hash == self.candidate_zero_sequence_hash
            and self.baseline_transition_count == self.candidate_zero_transition_count
            and self.complete_sequence_equal
            and self.equality_semantics_verified
        )
        if self.passed != expected:
            raise ValueError("Grace-zero real-data identity decision is inconsistent.")
        return self


class CorporateActionBlindAudit(DomainModel):
    strategy_corporate_action_reads: Literal[0]
    runtime_parameter_fields: tuple[
        Literal["exit_continuity_grace_bars"], Literal["sma_period"]
    ]
    forbidden_runtime_inputs_absent: Literal[True]
    position_path_frozen_before_accounting: Literal[True]
    accounting_sequence_verified: Literal[True]
    same_corporate_action_identity_across_candidates: Literal[True]
    passed: Literal[True]


class MechanismAccountingSanity(DomainModel):
    instrument: InstrumentSymbol
    candidate: Literal[1, 2]
    continuous_invested_non_decreasing: bool
    executed_transitions_non_increasing: bool
    executed_off_transitions_non_increasing: bool
    entitlement_not_decreased: bool
    accounting_identity_consistent: bool
    state: SanityState

    @classmethod
    def create(
        cls,
        *,
        instrument: InstrumentSymbol,
        candidate: Literal[1, 2],
        baseline: StrategyRunFacts,
        candidate_run: StrategyRunFacts,
    ) -> MechanismAccountingSanity:
        if (
            baseline.instrument != instrument
            or candidate_run.instrument != instrument
            or baseline.candidate != 0
            or candidate_run.candidate != candidate
        ):
            raise ValueError("Sanity comparison requires the same-instrument baseline.")
        invested = (
            candidate_run.diagnostics.continuous_invested_bar_count
            >= baseline.diagnostics.continuous_invested_bar_count
        )
        transitions = (
            candidate_run.diagnostics.executed_state_transition_count
            <= baseline.diagnostics.executed_state_transition_count
        )
        off_transitions = (
            candidate_run.diagnostics.executed_off_transition_count
            <= baseline.diagnostics.executed_off_transition_count
        )
        entitlement = (
            candidate_run.entitlement.dividend_entitlement_event_count
            >= baseline.entitlement.dividend_entitlement_event_count
        )
        accounting = (
            candidate_run.corporate_action_component_hash
            == baseline.corporate_action_component_hash
            and candidate_run.corporate_action_accounting_version
            == baseline.corporate_action_accounting_version
            and candidate_run.corporate_action_source
            == baseline.corporate_action_source
        )
        passed = (
            invested and transitions and off_transitions and entitlement and accounting
        )
        return cls(
            instrument=instrument,
            candidate=candidate,
            continuous_invested_non_decreasing=invested,
            executed_transitions_non_increasing=transitions,
            executed_off_transitions_non_increasing=off_transitions,
            entitlement_not_decreased=entitlement,
            accounting_identity_consistent=accounting,
            state=(
                "MECHANISM_AND_ACCOUNTING_SANITY_PASS"
                if passed
                else "ACCOUNTING_OR_MECHANISM_IMPLEMENTATION_ANOMALY"
            ),
        )


class EconomicCarryDevelopmentEvaluation(DomainModel):
    evaluation_version: Literal[1] = EVALUATION_VERSION
    evaluation_id: UUID
    hypothesis_hash: Sha256Hex
    ledger_hash: Sha256Hex
    semantic_specification_hash: Sha256Hex
    readiness_amendment_hash: Sha256Hex
    development_protocol_hash: Sha256Hex
    development_snapshot_hash: Sha256Hex
    corporate_action_qualification_hash: Sha256Hex
    corporate_action_binding_hash: Sha256Hex
    corporate_action_component_hashes: tuple[Sha256Hex, Sha256Hex, Sha256Hex]
    execution_corporate_action_component_hashes: tuple[Sha256Hex, Sha256Hex, Sha256Hex]
    corporate_action_accounting: Literal["Corporate Action Accounting v1"]
    strategy_version_id: UUID
    strategy_version_status: Literal["TESTING"]
    runtime_identity: Literal[
        "simple_trend_filter_exit_continuity_grace_target_percent@1.0.0"
    ]
    candidate_parameter_hashes: tuple[Sha256Hex, Sha256Hex, Sha256Hex]
    universe: tuple[InstrumentSymbol, InstrumentSymbol, InstrumentSymbol]
    formal_strategy_runs: tuple[StrategyRunFacts, ...]
    formal_benchmark_run_count: Literal[0]
    grace_zero_identity: tuple[
        GraceZeroRealDataIdentity,
        GraceZeroRealDataIdentity,
        GraceZeroRealDataIdentity,
    ]
    corporate_action_blind_audit: CorporateActionBlindAudit
    candidate_deltas: tuple[CandidateDelta, ...]
    mechanism_accounting_sanity: tuple[MechanismAccountingSanity, ...]
    instrument_claim_decisions: tuple[EconomicCarryInstrumentClaimDecision, ...]
    candidate_claim_decisions: tuple[
        EconomicCarryCandidateClaimDecision,
        EconomicCarryCandidateClaimDecision,
    ]
    anomaly_state: AnomalyState
    selected_candidate: SelectedCandidate
    selection_rationale: str = Field(min_length=1)
    no_post_hoc_candidate_expansion: Literal[True]
    entitlement_metric_role: Literal["SOLE_PRIMARY_CLAIM_CRITERION"]
    economic_metrics_role: Literal["DESCRIPTIVE_ONLY"]
    contamination_disclosure: tuple[str, ...] = Field(min_length=1)
    development_state: Literal["OBSERVED_FOR_ECONOMIC_CARRY_DEVELOPMENT"]
    logical_observations: Literal[1]
    validation_state: Literal["NOT_EXECUTED_FOR_ECONOMIC_CARRY"]
    validation_bars_access: Literal[0]
    validation_strategy_runs: Literal[0]
    validation_accounting_runs: Literal[0]
    validation_entitlement_metrics: Literal[0]
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_metadata_count: Literal[0]
    provider_calls: Literal[0]
    code_provenance: str = Field(min_length=1)
    evaluation_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_evaluation(self) -> Self:
        expected_matrix = tuple(
            (instrument, candidate)
            for instrument in ("SPY", "QQQ", "IWM")
            for candidate in (0, 1, 2)
        )
        actual_matrix = tuple(
            (item.instrument, item.candidate) for item in self.formal_strategy_runs
        )
        expected_nonbaseline = tuple(
            (candidate, instrument)
            for candidate in (1, 2)
            for instrument in ("SPY", "QQQ", "IWM")
        )
        actual_sanity = tuple(
            (item.candidate, item.instrument)
            for item in self.mechanism_accounting_sanity
        )
        actual_decisions = tuple(
            (item.candidate, item.instrument)
            for item in self.instrument_claim_decisions
        )
        if actual_matrix != expected_matrix or len(self.formal_strategy_runs) != 9:
            raise ValueError("Formal Economic Carry matrix is not exact.")
        if self.universe != ("SPY", "QQQ", "IWM"):
            raise ValueError("Economic Carry universe differs.")
        if (
            actual_sanity != expected_nonbaseline
            or actual_decisions != expected_nonbaseline
        ):
            raise ValueError("Economic Carry comparison matrix is not exact.")
        if tuple(item.instrument for item in self.grace_zero_identity) != (
            "SPY",
            "QQQ",
            "IWM",
        ):
            raise ValueError("Grace-zero identity universe is incomplete.")
        if (
            self.hypothesis_hash != HYPOTHESIS_5_HASH
            or self.ledger_hash != M1_16_LEDGER_HASH
            or self.semantic_specification_hash != M1_41_SEMANTIC_SPECIFICATION_HASH
            or self.readiness_amendment_hash != M1_41_READINESS_AMENDMENT_HASH
            or self.development_protocol_hash != EXPECTED_PROTOCOL_HASH
            or self.development_snapshot_hash != DEVELOPMENT_SNAPSHOT_HASH
            or self.corporate_action_component_hashes
            != CORPORATE_ACTION_COMPONENT_HASHES
            or self.execution_corporate_action_component_hashes
            != DEVELOPMENT_EXECUTION_CA_COMPONENT_HASHES
        ):
            raise ValueError("Economic Carry evaluation authority differs.")
        if self.candidate_parameter_hashes != tuple(
            economic_carry_parameter_hash(value) for value in (0, 1, 2)
        ):
            raise ValueError("Economic Carry candidate hashes differ.")
        expected_components = dict(
            zip(
                ("SPY", "QQQ", "IWM"),
                DEVELOPMENT_EXECUTION_CA_COMPONENT_HASHES,
                strict=True,
            )
        )
        if any(
            item.corporate_action_component_hash != expected_components[item.instrument]
            for item in self.formal_strategy_runs
        ):
            raise ValueError("Economic Carry Corporate Action identity differs.")
        anomaly = (
            not all(item.passed for item in self.grace_zero_identity)
            or any(
                item.state == "ACCOUNTING_OR_MECHANISM_IMPLEMENTATION_ANOMALY"
                for item in self.mechanism_accounting_sanity
            )
            or any(
                item.state == "MECHANISM_IMPLEMENTATION_ANOMALY"
                for item in self.instrument_claim_decisions
            )
            or any(
                item.state == "MECHANISM_IMPLEMENTATION_ANOMALY"
                for item in self.candidate_claim_decisions
            )
        )
        expected_anomaly: AnomalyState = (
            "ACCOUNTING_OR_MECHANISM_IMPLEMENTATION_ANOMALY"
            if anomaly
            else "NO_IMPLEMENTATION_OR_ACCOUNTING_ANOMALY"
        )
        if self.anomaly_state != expected_anomaly:
            raise ValueError("Economic Carry anomaly state is inconsistent.")
        if anomaly:
            if self.selected_candidate != (
                "DEVELOPMENT_BLOCKED_BY_MECHANISM_IMPLEMENTATION_ANOMALY"
            ):
                raise ValueError("An anomaly must block Economic Carry selection.")
        else:
            selected = select_development_candidate(*self.candidate_claim_decisions)
            if selected == "MECHANISM_IMPLEMENTATION_ANOMALY":
                raise ValueError("Unexpected Economic Carry candidate anomaly.")
            if self.selected_candidate != selected:
                raise ValueError("Selected candidate violates preregistered rules.")
        expected_hash = compute_evaluation_hash(self)
        if self.evaluation_hash != expected_hash:
            raise ValueError("Economic Carry evaluation hash is inconsistent.")
        if self.evaluation_id != uuid5(EVALUATION_NAMESPACE, expected_hash):
            raise ValueError("Economic Carry evaluation ID is inconsistent.")
        return self


class EconomicCarryReplayVerification(DomainModel):
    replay_version: Literal[1] = REPLAY_VERSION
    replay_id: UUID
    evaluation_hash: Sha256Hex
    formal_strategy_runs: tuple[StrategyRunFacts, ...]
    replay_strategy_runs: tuple[StrategyRunFacts, ...]
    replayed_evaluation_hash: Sha256Hex
    strategy_result_hashes_equal: bool
    strategy_metrics_hashes_equal: bool
    diagnostics_equal: bool
    entitlement_metrics_equal: bool
    economic_metrics_equal: bool
    decisions_equal: bool
    selection_equal: bool
    logical_observation_delta: Literal[0]
    replay_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_replay(self) -> Self:
        exact_runs = self.formal_strategy_runs == self.replay_strategy_runs
        result_equal = tuple(
            item.result_hash for item in self.formal_strategy_runs
        ) == tuple(item.result_hash for item in self.replay_strategy_runs)
        metrics_equal = tuple(
            item.metrics_hash for item in self.formal_strategy_runs
        ) == tuple(item.metrics_hash for item in self.replay_strategy_runs)
        diagnostics_equal = tuple(
            item.diagnostics for item in self.formal_strategy_runs
        ) == tuple(item.diagnostics for item in self.replay_strategy_runs)
        entitlement_equal = tuple(
            item.entitlement for item in self.formal_strategy_runs
        ) == tuple(item.entitlement for item in self.replay_strategy_runs)
        economic_equal = tuple(
            item.economic for item in self.formal_strategy_runs
        ) == tuple(item.economic for item in self.replay_strategy_runs)
        if not (
            exact_runs
            and result_equal == self.strategy_result_hashes_equal
            and metrics_equal == self.strategy_metrics_hashes_equal
            and diagnostics_equal == self.diagnostics_equal
            and entitlement_equal == self.entitlement_metrics_equal
            and economic_equal == self.economic_metrics_equal
            and self.decisions_equal
            and self.selection_equal
            and self.replayed_evaluation_hash == self.evaluation_hash
        ):
            raise ValueError("Economic Carry replay differs from formal evaluation.")
        expected_hash = compute_replay_hash(self)
        if self.replay_hash != expected_hash:
            raise ValueError("Economic Carry replay hash is inconsistent.")
        if self.replay_id != uuid5(REPLAY_NAMESPACE, expected_hash):
            raise ValueError("Economic Carry replay ID is inconsistent.")
        return self


def compare_to_baseline(
    baseline: StrategyRunFacts,
    candidate: StrategyRunFacts,
) -> CandidateDelta:
    if baseline.instrument != candidate.instrument or baseline.candidate != 0:
        raise ValueError("Comparison requires its same-instrument Candidate 0.")
    if candidate.candidate not in (1, 2):
        raise ValueError("Only nonbaseline candidates can be compared.")
    base_d, item_d = baseline.diagnostics, candidate.diagnostics
    base_n, item_n = baseline.entitlement, candidate.entitlement
    base_e, item_e = baseline.economic, candidate.economic
    return CandidateDelta(
        instrument=candidate.instrument,
        candidate=candidate.candidate,
        delta=ResultDelta(
            raw_regime_transition_count=(
                item_d.raw_regime_transition_count - base_d.raw_regime_transition_count
            ),
            executed_state_transition_count=(
                item_d.executed_state_transition_count
                - base_d.executed_state_transition_count
            ),
            executed_off_transition_count=(
                item_d.executed_off_transition_count
                - base_d.executed_off_transition_count
            ),
            exit_deferral_count=(
                item_d.exit_deferral_count - base_d.exit_deferral_count
            ),
            deferred_exit_bar_count=(
                item_d.deferred_exit_bar_count - base_d.deferred_exit_bar_count
            ),
            continuous_invested_bar_count=(
                item_d.continuous_invested_bar_count
                - base_d.continuous_invested_bar_count
            ),
            time_invested=item_d.time_invested - base_d.time_invested,
            average_holding_duration=(
                item_d.average_holding_duration - base_d.average_holding_duration
            ),
            dividend_entitlement_event_count=(
                item_n.dividend_entitlement_event_count
                - base_n.dividend_entitlement_event_count
            ),
            dividend_entitled_share_quantity=(
                item_n.dividend_entitled_share_quantity
                - base_n.dividend_entitled_share_quantity
            ),
            dividend_income=item_n.dividend_income - base_n.dividend_income,
            total_return=item_e.total_return - base_e.total_return,
            cagr=_optional_delta(item_e.cagr, base_e.cagr),
            max_drawdown=item_e.max_drawdown - base_e.max_drawdown,
            annualized_volatility=(
                item_e.annualized_volatility - base_e.annualized_volatility
            ),
            sharpe_ratio=_optional_delta(item_e.sharpe_ratio, base_e.sharpe_ratio),
            turnover=item_e.turnover - base_e.turnover,
            execution_cost=item_e.execution_cost - base_e.execution_cost,
            ending_equity=item_e.ending_equity - base_e.ending_equity,
        ),
    )


def evaluation_document(
    evaluation: EconomicCarryDevelopmentEvaluation,
) -> dict[str, object]:
    return evaluation.model_dump(
        mode="json", exclude={"evaluation_id", "evaluation_hash"}
    )


def compute_evaluation_hash(
    evaluation: EconomicCarryDevelopmentEvaluation,
) -> str:
    return hashlib.sha256(
        canonical_json_bytes(evaluation_document(evaluation))
    ).hexdigest()


def finalize_evaluation(
    values: dict[str, object],
) -> EconomicCarryDevelopmentEvaluation:
    provisional = EconomicCarryDevelopmentEvaluation.model_construct(
        **cast(Any, values),
        evaluation_id=UUID(int=0),
        evaluation_hash="0" * 64,
    )
    evaluation_hash = compute_evaluation_hash(provisional)
    return EconomicCarryDevelopmentEvaluation.model_validate(
        {
            **values,
            "evaluation_id": uuid5(EVALUATION_NAMESPACE, evaluation_hash),
            "evaluation_hash": evaluation_hash,
        }
    )


def replay_document(
    replay: EconomicCarryReplayVerification,
) -> dict[str, object]:
    return replay.model_dump(mode="json", exclude={"replay_id", "replay_hash"})


def compute_replay_hash(replay: EconomicCarryReplayVerification) -> str:
    return hashlib.sha256(canonical_json_bytes(replay_document(replay))).hexdigest()


def finalize_replay(values: dict[str, object]) -> EconomicCarryReplayVerification:
    provisional = EconomicCarryReplayVerification.model_construct(
        **cast(Any, values), replay_id=UUID(int=0), replay_hash="0" * 64
    )
    replay_hash = compute_replay_hash(provisional)
    return EconomicCarryReplayVerification.model_validate(
        {
            **values,
            "replay_id": uuid5(REPLAY_NAMESPACE, replay_hash),
            "replay_hash": replay_hash,
        }
    )


def sequence_hash(states: tuple[Literal["ON", "OFF"], ...]) -> str:
    return hashlib.sha256(canonical_json_bytes(states)).hexdigest()


def _optional_delta(value: Decimal | None, baseline: Decimal | None) -> Decimal | None:
    if value is None or baseline is None:
        return None
    return value - baseline
