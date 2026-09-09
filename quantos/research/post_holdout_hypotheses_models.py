"""Immutable M1-16 post-holdout hypothesis and experiment-design contracts."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from datetime import date
from enum import StrEnum
from typing import Any, Literal, Self
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.models.strategy import Sha256Hex
from quantos.core.types import NonEmptyStr
from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.exceptions import ResearchProtocolError

POST_HOLDOUT_HYPOTHESIS_VERSION: Literal[1] = 1
HYPOTHESIS_NAMESPACE = UUID("c6bed9a7-c105-4d52-a44d-352339840116")
REQUIRED_RESEARCH_METRICS = (
    "total_return",
    "cagr",
    "max_drawdown",
    "annualized_volatility",
    "sharpe_ratio",
    "turnover",
    "execution_cost",
    "time_invested",
    "average_capital_deployed",
    "whipsaw_count",
    "average_holding_duration",
)
REQUIRED_MECHANISM_METRICS = (
    "regime_transitions",
    "short_cycle_ratio",
)


class HypothesisStatus(StrEnum):
    PROPOSED = "PROPOSED"
    REGISTERED = "REGISTERED"
    TESTED = "TESTED"
    RETIRED = "RETIRED"


class ResearchMechanism(StrEnum):
    SIGNAL_PERSISTENCE = "Signal Persistence"
    HOLDING_CONSTRAINT = "Holding Constraint"
    EXPOSURE_CONTROL = "Exposure Control"
    TURNOVER_CONTROL = "Turnover Control"
    ECONOMIC_CARRY = "Economic Carry"


class DatasetRole(StrEnum):
    DEVELOPMENT = "DEVELOPMENT"
    VALIDATION = "VALIDATION"
    FUTURE_STRICT_HOLDOUT_CANDIDATE = "FUTURE_STRICT_HOLDOUT_CANDIDATE"


class ResearchDataState(StrEnum):
    OBSERVED = "OBSERVED"
    EVALUATED = "EVALUATED"
    CONTAMINATED = "CONTAMINATED"
    NOT_FETCHED = "NOT_FETCHED"


class ResearchObservationState(StrEnum):
    DEVELOPMENT = "DEVELOPMENT"
    VALIDATION = "VALIDATION"
    OOS = "OOS"
    STRICT_HOLDOUT_CONSUMED = "STRICT_HOLDOUT_CONSUMED"
    PARTIALLY_EVALUATED = "PARTIALLY_EVALUATED"
    NOT_OBSERVED = "NOT_OBSERVED"


class ResearchEvidenceSource(DomainModel):
    formal_result_hash: Sha256Hex
    attribution_hash: Sha256Hex
    observed_facts: tuple[NonEmptyStr, ...] = Field(min_length=1)


class ResearchHypothesis(DomainModel):
    """One falsifiable idea motivated by observed facts, never an execution plan."""

    hypothesis_version: Literal[1] = POST_HOLDOUT_HYPOTHESIS_VERSION
    hypothesis_id: UUID
    statement: NonEmptyStr
    mechanism: ResearchMechanism
    evidence_source: ResearchEvidenceSource
    potential_benefit: NonEmptyStr
    potential_downside: NonEmptyStr
    falsifiable_prediction: NonEmptyStr
    allowed_future_changes: tuple[NonEmptyStr, ...] = Field(min_length=1)
    forbidden_posthoc_changes: tuple[NonEmptyStr, ...] = Field(min_length=1)
    required_dataset_properties: tuple[NonEmptyStr, ...] = Field(min_length=1)
    required_metrics: tuple[NonEmptyStr, ...] = Field(min_length=1)
    status: HypothesisStatus
    hypothesis_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        statement: str,
        mechanism: ResearchMechanism,
        evidence_source: ResearchEvidenceSource,
        potential_benefit: str,
        potential_downside: str,
        falsifiable_prediction: str,
        allowed_future_changes: tuple[str, ...],
        forbidden_posthoc_changes: tuple[str, ...],
        required_dataset_properties: tuple[str, ...],
        required_metrics: tuple[str, ...],
        status: HypothesisStatus = HypothesisStatus.PROPOSED,
    ) -> ResearchHypothesis:
        payload: dict[str, object] = {
            "hypothesis_version": POST_HOLDOUT_HYPOTHESIS_VERSION,
            "statement": statement,
            "mechanism": mechanism,
            "evidence_source": evidence_source,
            "potential_benefit": potential_benefit,
            "potential_downside": potential_downside,
            "falsifiable_prediction": falsifiable_prediction,
            "allowed_future_changes": allowed_future_changes,
            "forbidden_posthoc_changes": forbidden_posthoc_changes,
            "required_dataset_properties": required_dataset_properties,
            "required_metrics": required_metrics,
            "status": status,
        }
        hypothesis_hash = _sha256(payload)
        return cls(
            hypothesis_version=POST_HOLDOUT_HYPOTHESIS_VERSION,
            hypothesis_id=uuid5(HYPOTHESIS_NAMESPACE, hypothesis_hash),
            statement=statement,
            mechanism=mechanism,
            evidence_source=evidence_source,
            potential_benefit=potential_benefit,
            potential_downside=potential_downside,
            falsifiable_prediction=falsifiable_prediction,
            allowed_future_changes=allowed_future_changes,
            forbidden_posthoc_changes=forbidden_posthoc_changes,
            required_dataset_properties=required_dataset_properties,
            required_metrics=required_metrics,
            status=status,
            hypothesis_hash=hypothesis_hash,
        )

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        expected_hash = compute_hypothesis_hash(self)
        if self.hypothesis_hash != expected_hash:
            raise ValueError("Research Hypothesis hash is inconsistent.")
        if self.hypothesis_id != uuid5(HYPOTHESIS_NAMESPACE, expected_hash):
            raise ValueError("Research Hypothesis ID is inconsistent.")
        return self


class ResearchDatasetRequirement(DomainModel):
    role: DatasetRole
    start: date
    end: date
    instruments: tuple[Literal["SPY", "QQQ", "IWM"], ...]
    exchange_resolution_required: Literal[True] = True
    calendar_ranges_predeclared: Literal[True] = True
    selection_by_observed_regime_forbidden: Literal[True] = True
    data_acquisition_authorized: Literal[False] = False

    @model_validator(mode="after")
    def validate_range_and_universe(self) -> Self:
        if self.end < self.start:
            raise ValueError("Research Dataset range must be positive.")
        if self.instruments != ("SPY", "QQQ", "IWM"):
            raise ValueError("Research universe must be predeclared all at once.")
        if date(2025, 1, 1) <= self.end and self.start <= date(2025, 12, 31):
            raise ValueError("2025 cannot validate post-holdout hypotheses.")
        if self.role is not DatasetRole.FUTURE_STRICT_HOLDOUT_CANDIDATE:
            if date(2027, 1, 1) <= self.end and self.start <= date(2027, 12, 31):
                raise ValueError("2027 is reserved from development and validation.")
        elif self.start != date(2027, 1, 1) or self.end != date(2027, 12, 31):
            raise ValueError("The future strict candidate must be full calendar 2027.")
        return self


class ResearchYearStatus(DomainModel):
    year: int = Field(ge=2000)
    data_state: ResearchDataState
    observation_state: ResearchObservationState
    designation: DatasetRole | None = None
    provenance: tuple[NonEmptyStr, ...] = ()


class ResearchContaminationMap(DomainModel):
    years: tuple[ResearchYearStatus, ...]

    @model_validator(mode="after")
    def validate_years(self) -> Self:
        expected = {
            2022: (ResearchDataState.OBSERVED, ResearchObservationState.DEVELOPMENT),
            2023: (ResearchDataState.OBSERVED, ResearchObservationState.VALIDATION),
            2024: (ResearchDataState.OBSERVED, ResearchObservationState.OOS),
            2025: (
                ResearchDataState.EVALUATED,
                ResearchObservationState.STRICT_HOLDOUT_CONSUMED,
            ),
            2026: (
                ResearchDataState.CONTAMINATED,
                ResearchObservationState.PARTIALLY_EVALUATED,
            ),
            2027: (
                ResearchDataState.NOT_FETCHED,
                ResearchObservationState.NOT_OBSERVED,
            ),
        }
        actual = {item.year: item for item in self.years}
        if set(actual) != set(expected):
            raise ValueError("Research Contamination Map years are incomplete.")
        for year, states in expected.items():
            item = actual[year]
            if (item.data_state, item.observation_state) != states:
                raise ValueError(f"Research Contamination Map is invalid for {year}.")
        if actual[2027].designation is not DatasetRole.FUTURE_STRICT_HOLDOUT_CANDIDATE:
            raise ValueError("2027 must be the future strict holdout candidate.")
        if actual[2026].designation is not None:
            raise ValueError("Partially evaluated 2026 cannot be a strict candidate.")
        required_2026 = {"Alpha Vantage", "SPY / ARCX", "2026-08", "M1-07"}
        if not required_2026.issubset(set(actual[2026].provenance)):
            raise ValueError("2026 partial-evaluation provenance is incomplete.")
        return self

    def status_for(self, year: int) -> ResearchYearStatus:
        matches = tuple(item for item in self.years if item.year == year)
        if len(matches) != 1:
            raise ResearchProtocolError("Research-year status is absent or ambiguous.")
        return matches[0]


class FutureResearchExperimentTemplate(DomainModel):
    """Non-executable, one-mechanism-at-a-time future experiment declaration."""

    template_version: Literal[1] = 1
    template_id: UUID
    hypothesis_hash: Sha256Hex
    independent_variable: ResearchMechanism
    fixed_variables: tuple[NonEmptyStr, ...] = Field(min_length=1)
    required_dataset: ResearchDatasetRequirement
    metrics: tuple[NonEmptyStr, ...]
    mechanism_metrics: tuple[NonEmptyStr, ...]
    anti_leakage_rules: tuple[NonEmptyStr, ...] = Field(min_length=1)
    creates_strategy_version: Literal[False] = False
    executable: Literal[False] = False
    template_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        hypothesis_hash: str,
        independent_variable: ResearchMechanism,
        fixed_variables: tuple[str, ...],
        required_dataset: ResearchDatasetRequirement,
        anti_leakage_rules: tuple[str, ...],
    ) -> FutureResearchExperimentTemplate:
        payload: dict[str, object] = {
            "template_version": 1,
            "hypothesis_hash": hypothesis_hash,
            "independent_variable": independent_variable,
            "fixed_variables": fixed_variables,
            "required_dataset": required_dataset,
            "metrics": REQUIRED_RESEARCH_METRICS,
            "mechanism_metrics": REQUIRED_MECHANISM_METRICS,
            "anti_leakage_rules": anti_leakage_rules,
            "creates_strategy_version": False,
            "executable": False,
        }
        template_hash = _sha256(payload)
        return cls(
            template_version=1,
            template_id=uuid5(HYPOTHESIS_NAMESPACE, template_hash),
            hypothesis_hash=hypothesis_hash,
            independent_variable=independent_variable,
            fixed_variables=fixed_variables,
            required_dataset=required_dataset,
            metrics=REQUIRED_RESEARCH_METRICS,
            mechanism_metrics=REQUIRED_MECHANISM_METRICS,
            anti_leakage_rules=anti_leakage_rules,
            creates_strategy_version=False,
            executable=False,
            template_hash=template_hash,
        )

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        expected_hash = compute_template_hash(self)
        if self.template_hash != expected_hash:
            raise ValueError("Future experiment template hash is inconsistent.")
        if self.template_id != uuid5(HYPOTHESIS_NAMESPACE, expected_hash):
            raise ValueError("Future experiment template ID is inconsistent.")
        return self


class ResearchSideEffectGuard(DomainModel):
    provider_calls: Literal[0] = 0
    backtest_run_delta: Literal[0] = 0
    metrics_delta: Literal[0] = 0
    snapshot_delta: Literal[0] = 0
    governance_delta: Literal[0] = 0
    production_fact_delta: Literal[0] = 0


class ResearchHypothesisLedger(DomainModel):
    ledger_version: Literal[1] = 1
    formal_result_hash: Sha256Hex
    attribution_hash: Sha256Hex
    hypotheses: tuple[ResearchHypothesis, ...] = Field(min_length=1, max_length=5)
    experiments: tuple[FutureResearchExperimentTemplate, ...]
    development_dataset: ResearchDatasetRequirement
    validation_dataset: ResearchDatasetRequirement
    future_strict_holdout: ResearchDatasetRequirement
    future_sequence: tuple[ResearchMechanism, ...]
    contamination_map: ResearchContaminationMap
    required_metrics: tuple[NonEmptyStr, ...]
    mechanism_metrics: tuple[NonEmptyStr, ...]
    composite_score: Literal[None] = None
    side_effects: ResearchSideEffectGuard
    ledger_hash: Sha256Hex

    @classmethod
    def create(
        cls,
        *,
        formal_result_hash: str,
        attribution_hash: str,
        hypotheses: tuple[ResearchHypothesis, ...],
        experiments: tuple[FutureResearchExperimentTemplate, ...],
        development_dataset: ResearchDatasetRequirement,
        validation_dataset: ResearchDatasetRequirement,
        future_strict_holdout: ResearchDatasetRequirement,
        contamination_map: ResearchContaminationMap,
    ) -> ResearchHypothesisLedger:
        payload: dict[str, object] = {
            "ledger_version": 1,
            "formal_result_hash": formal_result_hash,
            "attribution_hash": attribution_hash,
            "hypotheses": hypotheses,
            "experiments": experiments,
            "development_dataset": development_dataset,
            "validation_dataset": validation_dataset,
            "future_strict_holdout": future_strict_holdout,
            "future_sequence": tuple(item.mechanism for item in hypotheses),
            "contamination_map": contamination_map,
            "required_metrics": REQUIRED_RESEARCH_METRICS,
            "mechanism_metrics": REQUIRED_MECHANISM_METRICS,
            "composite_score": None,
            "side_effects": ResearchSideEffectGuard(),
        }
        return cls(
            ledger_version=1,
            formal_result_hash=formal_result_hash,
            attribution_hash=attribution_hash,
            hypotheses=hypotheses,
            experiments=experiments,
            development_dataset=development_dataset,
            validation_dataset=validation_dataset,
            future_strict_holdout=future_strict_holdout,
            future_sequence=tuple(item.mechanism for item in hypotheses),
            contamination_map=contamination_map,
            required_metrics=REQUIRED_RESEARCH_METRICS,
            mechanism_metrics=REQUIRED_MECHANISM_METRICS,
            composite_score=None,
            side_effects=ResearchSideEffectGuard(),
            ledger_hash=_sha256(payload),
        )

    @model_validator(mode="after")
    def validate_ledger(self) -> Self:
        hashes = tuple(item.hypothesis_hash for item in self.hypotheses)
        if len(hashes) != len(set(hashes)):
            raise ValueError("Research Hypothesis Ledger contains duplicates.")
        if any(
            item.status is not HypothesisStatus.PROPOSED for item in self.hypotheses
        ):
            raise ValueError("M1-16 may create PROPOSED hypotheses only.")
        if len(self.experiments) != len(self.hypotheses):
            raise ValueError(
                "Every hypothesis requires one future experiment template."
            )
        if tuple(item.hypothesis_hash for item in self.experiments) != hashes:
            raise ValueError("Future experiments are not bound to their hypotheses.")
        if tuple(item.independent_variable for item in self.experiments) != (
            self.future_sequence
        ):
            raise ValueError(
                "Future sequence must vary one declared mechanism at a time."
            )
        if self.development_dataset.role is not DatasetRole.DEVELOPMENT:
            raise ValueError("Development Dataset role is invalid.")
        if self.validation_dataset.role is not DatasetRole.VALIDATION:
            raise ValueError("Validation Dataset role is invalid.")
        if (
            self.future_strict_holdout.role
            is not DatasetRole.FUTURE_STRICT_HOLDOUT_CANDIDATE
        ):
            raise ValueError("Future strict holdout role is invalid.")
        require_full_year_strict_candidate(
            self.contamination_map.status_for(self.future_strict_holdout.start.year)
        )
        if self.ledger_hash != compute_ledger_hash(self):
            raise ValueError("Research Hypothesis Ledger hash is inconsistent.")
        return self


def _json_value(value: object) -> object:
    if isinstance(value, DomainModel):
        return value.model_dump(mode="json")
    if isinstance(value, tuple):
        return [_json_value(item) for item in value]
    if isinstance(value, StrEnum):
        return value.value
    return value


def _sha256(value: Mapping[str, object]) -> str:
    return hashlib.sha256(
        canonical_json_bytes({key: _json_value(item) for key, item in value.items()})
    ).hexdigest()


def hypothesis_document(hypothesis: ResearchHypothesis) -> dict[str, object]:
    return hypothesis.model_dump(
        mode="json", exclude={"hypothesis_id", "hypothesis_hash"}
    )


def compute_hypothesis_hash(hypothesis: ResearchHypothesis) -> str:
    return _sha256(hypothesis_document(hypothesis))


def template_document(
    template: FutureResearchExperimentTemplate,
) -> dict[str, object]:
    return template.model_dump(mode="json", exclude={"template_id", "template_hash"})


def compute_template_hash(template: FutureResearchExperimentTemplate) -> str:
    return _sha256(template_document(template))


def ledger_document(ledger: ResearchHypothesisLedger) -> dict[str, object]:
    return ledger.model_dump(mode="json", exclude={"ledger_hash"})


def compute_ledger_hash(ledger: ResearchHypothesisLedger) -> str:
    return _sha256(ledger_document(ledger))


def require_full_year_strict_candidate(status: ResearchYearStatus) -> None:
    if (
        status.data_state is not ResearchDataState.NOT_FETCHED
        or status.observation_state is not ResearchObservationState.NOT_OBSERVED
        or status.designation is not DatasetRole.FUTURE_STRICT_HOLDOUT_CANDIDATE
    ):
        raise ResearchProtocolError(
            "A fetched, contaminated, or observed year cannot be a full-year strict "
            "holdout candidate."
        )


def require_no_local_price_metadata(manifest: Mapping[str, Any], year: int) -> None:
    files = manifest.get("files")
    if not isinstance(files, list):
        raise ResearchProtocolError("Local market-data manifest is malformed.")
    for item in files:
        if not isinstance(item, Mapping):
            raise ResearchProtocolError("Local market-data manifest is malformed.")
        if item.get("partition_year") == year:
            raise ResearchProtocolError(
                f"Local price metadata already exists for candidate year {year}."
            )
