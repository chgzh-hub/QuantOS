"""Immutable M1-39 Turnover Control evidence-synthesis contracts."""

from __future__ import annotations

import hashlib
from decimal import Decimal
from typing import Any, Literal, Self, cast
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.turnover_control_development_protocol import (
    TurnoverEconomicMetrics,
    TurnoverMechanismMetrics,
)

SYNTHESIS_VERSION: Literal[1] = 1
SYNTHESIS_NAMESPACE = UUID("68cc64a9-0d47-5edf-81bd-d05ad329081a")

HYPOTHESIS_NAME = "Turnover Control"
HYPOTHESIS_HASH = "a63b046fbf587a0a9f2aa6fbd9214397a2e869b863306bc80017a7a4c06c92e8"
LEDGER_HASH = "5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb"
SEMANTIC_SPECIFICATION_HASH = (
    "128c0e40988fcb88c0a7e25654ac29d2538d868aa01a9bbb3794aaed8aa49cc1"
)
DEVELOPMENT_PROTOCOL_HASH = (
    "b7813f6549d535e7e3f13dde778fda9694999ceb29286eee0d789c1815b8dd9b"
)
DEVELOPMENT_EVALUATION_HASH = (
    "bb268dd473fe35816dbe6dc50f65e18505ffc75053004f9bc07545b417844166"
)
VALIDATION_PROTOCOL_HASH = (
    "0b96383df8ee4e613d059ef3daa7a6f1c6757d27b3b19c48cf923f14a58e01c4"
)
VALIDATION_SEAL_HASH = (
    "6727545dcedc57e8a1f5962547e219f692707b4d194a3fdade800fecf3232bb8"
)
VALIDATION_EVALUATION_HASH = (
    "db52fb23a54f3231bf900b55e86d489b9e5e87b04d0fdc5a11c4a07f5b9baeeb"
)

Period = Literal["DEVELOPMENT", "VALIDATION"]
Instrument = Literal["SPY", "QQQ", "IWM"]
MechanismState = Literal["MECHANISM_REPLICATED"]
EconomicState = Literal["ECONOMICALLY_POSITIVE_VS_BASELINE_BUT_BENCHMARK_LAGGING"]
FutureHoldoutDecision = Literal["DEFER_FUTURE_STRICT_HOLDOUT_PREREGISTRATION"]
OverallState = Literal["MECHANISM_REPLICATED_FUTURE_HOLDOUT_DEFERRED"]


class MechanismEvidence(DomainModel):
    period: Period
    instrument: Instrument
    comparator: TurnoverMechanismMetrics
    candidate: TurnoverMechanismMetrics
    raw_transition_delta: int
    turnover_delta: Decimal
    execution_cost_delta: Decimal
    transition_sanity: bool
    direction_integrity: bool
    supported: bool

    @model_validator(mode="after")
    def validate_evidence(self) -> Self:
        transition_delta = (
            self.candidate.raw_regime_transition_count
            - self.comparator.raw_regime_transition_count
        )
        turnover_delta = self.candidate.turnover - self.comparator.turnover
        cost_delta = self.candidate.execution_cost - self.comparator.execution_cost
        transition_sanity = transition_delta <= 0
        direction_integrity = (
            self.comparator.direction_integrity and self.candidate.direction_integrity
        )
        supported = (
            transition_sanity
            and direction_integrity
            and turnover_delta < 0
            and cost_delta < 0
        )
        if (
            self.raw_transition_delta != transition_delta
            or self.turnover_delta != turnover_delta
            or self.execution_cost_delta != cost_delta
            or self.transition_sanity != transition_sanity
            or self.direction_integrity != direction_integrity
            or self.supported != supported
        ):
            raise ValueError("Turnover mechanism evidence is inconsistent.")
        return self


class EconomicDelta(DomainModel):
    total_return: Decimal
    cagr: Decimal | None
    max_drawdown: Decimal
    annualized_volatility: Decimal
    sharpe_ratio: Decimal | None
    dividend_income: Decimal
    ending_equity: Decimal


class EconomicEvidence(DomainModel):
    period: Period
    instrument: Instrument
    candidate: TurnoverEconomicMetrics
    comparator: TurnoverEconomicMetrics
    benchmark: TurnoverEconomicMetrics
    candidate_minus_comparator: EconomicDelta
    candidate_return_above_comparator: bool
    benchmark_return_above_candidate: bool
    role: Literal["DESCRIPTIVE_ECONOMIC_EVIDENCE"]

    @model_validator(mode="after")
    def validate_evidence(self) -> Self:
        expected = economic_delta(self.candidate, self.comparator)
        if (
            self.candidate_minus_comparator != expected
            or self.candidate_return_above_comparator
            != (self.candidate.total_return > self.comparator.total_return)
            or self.benchmark_return_above_candidate
            != (self.benchmark.total_return > self.candidate.total_return)
        ):
            raise ValueError("Turnover economic evidence is inconsistent.")
        return self


class CandidateGovernance(DomainModel):
    candidate_25_bps: Literal["FROZEN_AFTER_DEVELOPMENT_AND_VALIDATION"]
    candidate_50_bps: Literal[
        "DEVELOPMENT_SUPPORTED_NOT_SELECTED_VALIDATION_NOT_AUTHORIZED"
    ]
    candidate_50_development_supported: Literal[True]
    candidate_50_validation_strategy_runs: Literal[0]
    candidate_50_validation_performance_reads: Literal[0]
    candidate_50_validation_metrics: Literal[0]
    candidate_50_rescue_prohibited: Literal[True]


class ContaminationStatus(DomainModel):
    year: Literal[2025, 2026, 2027]
    state: str = Field(min_length=1)
    role: str = Field(min_length=1)


class SynthesisSideEffects(DomainModel):
    provider_calls: Literal[0] = 0
    strategy_runs: Literal[0] = 0
    benchmark_runs: Literal[0] = 0
    replay_runs: Literal[0] = 0
    backtest_delta: Literal[0] = 0
    metrics_delta: Literal[0] = 0
    snapshot_delta: Literal[0] = 0
    strategy_version_delta: Literal[0] = 0
    approval_delta: Literal[0] = 0
    production_side_effects: Literal[0] = 0


class TurnoverControlEvidenceSynthesis(DomainModel):
    synthesis_version: Literal[1] = SYNTHESIS_VERSION
    synthesis_id: UUID
    hypothesis_name: Literal["Turnover Control"]
    hypothesis_hash: Sha256Hex
    ledger_hash: Sha256Hex
    semantic_specification_hash: Sha256Hex
    development_protocol_hash: Sha256Hex
    development_evaluation_hash: Sha256Hex
    validation_protocol_hash: Sha256Hex
    validation_seal_hash: Sha256Hex
    validation_evaluation_hash: Sha256Hex
    mechanism: Literal["SYMMETRIC_SMA_HYSTERESIS_BAND"]
    selected_candidate_bps: Literal[25]
    candidate_governance: CandidateGovernance
    development_evidence: tuple[MechanismEvidence, MechanismEvidence, MechanismEvidence]
    validation_evidence: tuple[MechanismEvidence, MechanismEvidence, MechanismEvidence]
    development_supported_count: Literal[3]
    validation_supported_count: Literal[3]
    development_mechanism_state: Literal["SUPPORTED"]
    validation_outcome: Literal["MECHANISM_CONFIRMED"]
    validation_classification: Literal["HYPOTHESIS_SPECIFIC_VALIDATION"]
    mechanism_replication_state: MechanismState
    development_economic_summary: tuple[
        EconomicEvidence, EconomicEvidence, EconomicEvidence
    ]
    validation_economic_summary: tuple[
        EconomicEvidence, EconomicEvidence, EconomicEvidence
    ]
    benchmark_context: Literal[
        "FULLY_INVESTED_BENCHMARK_RETURN_HIGHER_ON_ALL_SIX_COMPARISONS"
    ]
    economic_evidence_state: EconomicState
    economic_metrics_affect_mechanism_decision: Literal[False]
    contamination_classification: tuple[
        ContaminationStatus, ContaminationStatus, ContaminationStatus
    ]
    future_strict_holdout_decision: FutureHoldoutDecision
    year_2027_state: Literal["NOT_FETCHED / NOT_OBSERVED"]
    year_2027_metadata_count: Literal[0]
    year_2027_protection: Literal["PROTECTED_AND_DEFERRED"]
    overall_research_state: OverallState
    side_effects: SynthesisSideEffects
    code_provenance: str = Field(min_length=1)
    synthesis_hash: Sha256Hex

    @model_validator(mode="after")
    def validate_synthesis(self) -> Self:
        if (
            self.hypothesis_hash != HYPOTHESIS_HASH
            or self.ledger_hash != LEDGER_HASH
            or self.semantic_specification_hash != SEMANTIC_SPECIFICATION_HASH
            or self.development_protocol_hash != DEVELOPMENT_PROTOCOL_HASH
            or self.development_evaluation_hash != DEVELOPMENT_EVALUATION_HASH
            or self.validation_protocol_hash != VALIDATION_PROTOCOL_HASH
            or self.validation_seal_hash != VALIDATION_SEAL_HASH
            or self.validation_evaluation_hash != VALIDATION_EVALUATION_HASH
        ):
            raise ValueError("Turnover synthesis authority identity differs.")
        if tuple(item.instrument for item in self.development_evidence) != (
            "SPY",
            "QQQ",
            "IWM",
        ) or tuple(item.instrument for item in self.validation_evidence) != (
            "SPY",
            "QQQ",
            "IWM",
        ):
            raise ValueError("Turnover synthesis universe is incomplete.")
        if any(
            item.period != "DEVELOPMENT" or not item.supported
            for item in self.development_evidence
        ) or any(
            item.period != "VALIDATION" or not item.supported
            for item in self.validation_evidence
        ):
            raise ValueError("Turnover mechanism is not replicated 3 of 3.")
        all_economic = (
            *self.development_economic_summary,
            *self.validation_economic_summary,
        )
        if (
            not all(item.candidate_return_above_comparator for item in all_economic)
            or not all(item.benchmark_return_above_candidate for item in all_economic)
            or tuple(item.year for item in self.contamination_classification)
            != (2025, 2026, 2027)
            or self.contamination_classification[0].state
            != "EVALUATED / STRICT_HOLDOUT_CONSUMED"
            or self.contamination_classification[1].state
            != "CONTAMINATED / PARTIALLY_EVALUATED"
            or self.contamination_classification[2].state
            != "NOT_FETCHED / NOT_OBSERVED"
        ):
            raise ValueError("Economic or contamination classification differs.")
        expected_hash = compute_synthesis_hash(self)
        if self.synthesis_hash != expected_hash:
            raise ValueError("Turnover synthesis hash is inconsistent.")
        if self.synthesis_id != uuid5(SYNTHESIS_NAMESPACE, expected_hash):
            raise ValueError("Turnover synthesis ID is inconsistent.")
        return self


class TurnoverControlEvidenceSynthesisGuard:
    """Fail closed for any operation beyond immutable evidence synthesis."""

    @staticmethod
    def reject_prohibited_action(action: str, *, year: int | None = None) -> None:
        prohibited = {
            "PROVIDER_ACCESS",
            "SNAPSHOT_CREATION",
            "STRATEGY_RUN",
            "BENCHMARK_RUN",
            "BACKTEST_RUN",
            "REPLAY_RUN",
            "METRICS_RUN",
            "CANDIDATE_50_VALIDATION_ACCESS",
            "PARAMETER_ADJUSTMENT",
            "STRATEGY_VERSION_CREATION",
            "APPROVAL",
            "PAPER",
            "LIVE",
        }
        if action in prohibited or year == 2027:
            raise ValueError("M1-39 permits frozen-artifact synthesis only.")


def economic_delta(
    candidate: TurnoverEconomicMetrics,
    comparator: TurnoverEconomicMetrics,
) -> EconomicDelta:
    return EconomicDelta(
        total_return=candidate.total_return - comparator.total_return,
        cagr=_optional_delta(candidate.cagr, comparator.cagr),
        max_drawdown=candidate.max_drawdown - comparator.max_drawdown,
        annualized_volatility=(
            candidate.annualized_volatility - comparator.annualized_volatility
        ),
        sharpe_ratio=_optional_delta(candidate.sharpe_ratio, comparator.sharpe_ratio),
        dividend_income=candidate.dividend_income - comparator.dividend_income,
        ending_equity=candidate.ending_equity - comparator.ending_equity,
    )


def synthesis_document(
    synthesis: TurnoverControlEvidenceSynthesis,
) -> dict[str, object]:
    return synthesis.model_dump(mode="json", exclude={"synthesis_id", "synthesis_hash"})


def compute_synthesis_hash(synthesis: TurnoverControlEvidenceSynthesis) -> str:
    return hashlib.sha256(
        canonical_json_bytes(synthesis_document(synthesis))
    ).hexdigest()


def finalize_synthesis(values: dict[str, object]) -> TurnoverControlEvidenceSynthesis:
    provisional = TurnoverControlEvidenceSynthesis.model_construct(
        **cast(Any, values), synthesis_id=UUID(int=0), synthesis_hash="0" * 64
    )
    synthesis_hash = compute_synthesis_hash(provisional)
    return TurnoverControlEvidenceSynthesis.model_validate(
        {
            **values,
            "synthesis_id": uuid5(SYNTHESIS_NAMESPACE, synthesis_hash),
            "synthesis_hash": synthesis_hash,
        }
    )


def _optional_delta(value: Decimal | None, baseline: Decimal | None) -> Decimal | None:
    if value is None or baseline is None:
        return None
    return value - baseline
