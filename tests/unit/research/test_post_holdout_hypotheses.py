"""M1-16 post-holdout hypothesis, contamination, and safety tests."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

import scripts.design_post_holdout_research as design_script
from quantos.research.exceptions import ResearchProtocolError
from quantos.research.post_holdout_hypotheses_artifacts import (
    ResearchHypothesisArtifactStore,
)
from quantos.research.post_holdout_hypotheses_models import (
    DatasetRole,
    FutureResearchExperimentTemplate,
    HypothesisStatus,
    ResearchContaminationMap,
    ResearchDatasetRequirement,
    ResearchDataState,
    ResearchEvidenceSource,
    ResearchHypothesis,
    ResearchHypothesisLedger,
    ResearchMechanism,
    ResearchObservationState,
    ResearchYearStatus,
    compute_hypothesis_hash,
    compute_ledger_hash,
    require_full_year_strict_candidate,
    require_no_local_price_metadata,
)

FORMAL_HASH = "1" * 64
ATTRIBUTION_HASH = "2" * 64


def _evidence(attribution_hash: str = ATTRIBUTION_HASH) -> ResearchEvidenceSource:
    return ResearchEvidenceSource(
        formal_result_hash=FORMAL_HASH,
        attribution_hash=attribution_hash,
        observed_facts=("one already-observed attribution fact",),
    )


def _hypothesis(
    index: int = 1,
    *,
    mechanism: ResearchMechanism = ResearchMechanism.SIGNAL_PERSISTENCE,
    attribution_hash: str = ATTRIBUTION_HASH,
) -> ResearchHypothesis:
    return ResearchHypothesis.create(
        statement=f"Falsifiable hypothesis {index}.",
        mechanism=mechanism,
        evidence_source=_evidence(attribution_hash),
        potential_benefit="A measurable mechanism benefit.",
        potential_downside="A measurable mechanism downside.",
        falsifiable_prediction="Metric A must decrease on independent data.",
        allowed_future_changes=("one declared mechanism change",),
        forbidden_posthoc_changes=("no post hoc range changes",),
        required_dataset_properties=("independent chronological data",),
        required_metrics=("metric_a",),
        status=HypothesisStatus.PROPOSED,
    )


def _dataset(role: DatasetRole) -> ResearchDatasetRequirement:
    ranges = {
        DatasetRole.DEVELOPMENT: (date(2010, 1, 1), date(2017, 12, 31)),
        DatasetRole.VALIDATION: (date(2018, 1, 1), date(2021, 12, 31)),
        DatasetRole.FUTURE_STRICT_HOLDOUT_CANDIDATE: (
            date(2027, 1, 1),
            date(2027, 12, 31),
        ),
    }
    start, end = ranges[role]
    return ResearchDatasetRequirement(
        role=role,
        start=start,
        end=end,
        instruments=("SPY", "QQQ", "IWM"),
    )


def _contamination_map() -> ResearchContaminationMap:
    return ResearchContaminationMap(
        years=(
            ResearchYearStatus(
                year=2022,
                data_state=ResearchDataState.OBSERVED,
                observation_state=ResearchObservationState.DEVELOPMENT,
            ),
            ResearchYearStatus(
                year=2023,
                data_state=ResearchDataState.OBSERVED,
                observation_state=ResearchObservationState.VALIDATION,
            ),
            ResearchYearStatus(
                year=2024,
                data_state=ResearchDataState.OBSERVED,
                observation_state=ResearchObservationState.OOS,
            ),
            ResearchYearStatus(
                year=2025,
                data_state=ResearchDataState.EVALUATED,
                observation_state=(ResearchObservationState.STRICT_HOLDOUT_CONSUMED),
            ),
            ResearchYearStatus(
                year=2026,
                data_state=ResearchDataState.CONTAMINATED,
                observation_state=ResearchObservationState.PARTIALLY_EVALUATED,
                provenance=("Alpha Vantage", "SPY / ARCX", "2026-08", "M1-07"),
            ),
            ResearchYearStatus(
                year=2027,
                data_state=ResearchDataState.NOT_FETCHED,
                observation_state=ResearchObservationState.NOT_OBSERVED,
                designation=DatasetRole.FUTURE_STRICT_HOLDOUT_CANDIDATE,
            ),
        )
    )


def _ledger(
    hypotheses: tuple[ResearchHypothesis, ...] | None = None,
) -> ResearchHypothesisLedger:
    selected = hypotheses or (_hypothesis(),)
    development = _dataset(DatasetRole.DEVELOPMENT)
    templates = tuple(
        FutureResearchExperimentTemplate.create(
            hypothesis_hash=item.hypothesis_hash,
            independent_variable=item.mechanism,
            fixed_variables=("all non-principal mechanisms fixed",),
            required_dataset=development,
            anti_leakage_rules=("do not use 2025 or 2027",),
        )
        for item in selected
    )
    return ResearchHypothesisLedger.create(
        formal_result_hash=FORMAL_HASH,
        attribution_hash=ATTRIBUTION_HASH,
        hypotheses=selected,
        experiments=templates,
        development_dataset=development,
        validation_dataset=_dataset(DatasetRole.VALIDATION),
        future_strict_holdout=_dataset(DatasetRole.FUTURE_STRICT_HOLDOUT_CANDIDATE),
        contamination_map=_contamination_map(),
    )


def test_hypothesis_is_immutable_falsifiable_and_deterministic() -> None:
    first = _hypothesis()
    second = _hypothesis()
    assert first == second
    assert first.hypothesis_hash == second.hypothesis_hash
    assert first.hypothesis_id == second.hypothesis_id
    assert first.hypothesis_hash == compute_hypothesis_hash(first)
    assert first.falsifiable_prediction
    with pytest.raises(ValidationError):
        first.statement = "mutated"


def test_hypothesis_requires_falsifiable_prediction_and_binds_source() -> None:
    invalid = _hypothesis().model_dump(mode="json")
    invalid["falsifiable_prediction"] = ""
    with pytest.raises(ValidationError):
        ResearchHypothesis.model_validate(invalid)
    changed = _hypothesis(attribution_hash="3" * 64)
    assert changed.hypothesis_hash != _hypothesis().hypothesis_hash


def test_ledger_maximum_five_hypotheses_and_rejects_duplicates() -> None:
    five = tuple(_hypothesis(index) for index in range(1, 6))
    ledger = _ledger(five)
    assert len(ledger.hypotheses) == 5
    with pytest.raises(ValidationError):
        ResearchHypothesisLedger.model_validate(
            {
                **ledger.model_dump(mode="json"),
                "hypotheses": [
                    *ledger.model_dump(mode="json")["hypotheses"],
                    _hypothesis(6).model_dump(mode="json"),
                ],
            }
        )
    with pytest.raises(ValidationError, match="duplicates"):
        _ledger((_hypothesis(), _hypothesis()))


def test_ledger_is_immutable_deterministic_and_reloadable(tmp_path: Path) -> None:
    first = _ledger()
    second = _ledger()
    assert first.ledger_hash == second.ledger_hash
    assert first.ledger_hash == compute_ledger_hash(first)
    with pytest.raises(ValidationError):
        first.ledger_hash = "f" * 64
    store = ResearchHypothesisArtifactStore(tmp_path)
    store.write(first)
    assert store.load() == first


def test_template_is_design_only_with_one_independent_mechanism() -> None:
    ledger = _ledger()
    template = ledger.experiments[0]
    assert template.independent_variable is ResearchMechanism.SIGNAL_PERSISTENCE
    assert template.fixed_variables
    assert template.creates_strategy_version is False
    assert template.executable is False


def test_contamination_map_never_marks_2026_unobserved() -> None:
    document = _contamination_map().model_dump(mode="json")
    document["years"][4]["data_state"] = ResearchDataState.NOT_FETCHED.value
    document["years"][4]["observation_state"] = (
        ResearchObservationState.NOT_OBSERVED.value
    )
    with pytest.raises(ValidationError, match="2026"):
        ResearchContaminationMap.model_validate(document)


def test_partially_evaluated_year_cannot_be_full_strict_candidate() -> None:
    status = _contamination_map().status_for(2026)
    with pytest.raises(ResearchProtocolError):
        require_full_year_strict_candidate(status)


def test_2027_metadata_gate_allows_absence_and_fails_closed_on_presence() -> None:
    require_no_local_price_metadata({"files": []}, 2027)
    with pytest.raises(ResearchProtocolError, match="2027"):
        require_no_local_price_metadata(
            {"files": [{"partition_year": 2027, "relative_path": "hidden"}]},
            2027,
        )


def test_design_reads_no_2026_price_parquet(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_read_bytes = Path.read_bytes

    def guarded_read_bytes(path: Path) -> bytes:
        if path.suffix == ".parquet":
            raise AssertionError("M1-16 must not read price Parquet.")
        return real_read_bytes(path)

    monkeypatch.setattr(Path, "read_bytes", guarded_read_bytes)
    monkeypatch.setattr(design_script, "OUTPUT_ROOT", tmp_path)
    monkeypatch.setattr(design_script, "ROOT", tmp_path.parent)
    result = design_script.design_offline()
    assert result["year_statuses"] == {
        "2022": "OBSERVED / DEVELOPMENT",
        "2023": "OBSERVED / VALIDATION",
        "2024": "OBSERVED / OOS",
        "2025": "EVALUATED / STRICT_HOLDOUT_CONSUMED",
        "2026": "CONTAMINATED / PARTIALLY_EVALUATED",
        "2027": "NOT_FETCHED / NOT_OBSERVED",
    }


def test_zero_side_effect_contract_and_no_execution_imports() -> None:
    guard = _ledger().side_effects
    assert guard.provider_calls == 0
    assert guard.backtest_run_delta == 0
    assert guard.metrics_delta == 0
    assert guard.snapshot_delta == 0
    assert guard.governance_delta == 0
    assert guard.production_fact_delta == 0
    source = Path(design_script.__file__).read_text(encoding="utf-8")
    forbidden = (
        "BacktestEngine",
        "BacktestService",
        "SnapshotDataProvider",
        "TiingoAdapter",
        "AlphaVantageAdapter",
        "StrategyVersionORM",
    )
    assert not any(item in source for item in forbidden)
