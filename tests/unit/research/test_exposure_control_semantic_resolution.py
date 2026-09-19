"""Synthetic-only M1-30 semantic resolution and readiness tests."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.exposure_control_readiness_models import ReadinessSideEffects
from quantos.research.exposure_control_semantic_artifacts import (
    ExposureControlSemanticArtifactStore,
)
from quantos.research.exposure_control_semantic_models import (
    CANDIDATE_DESIGN_CONSTRAINTS,
    HYPOTHESIS_3_HASH,
    LEDGER_HASH,
    M1_28_SYNTHESIS_HASH,
    M1_29_HOLDING_CLOSURE_HASH,
    M1_29_READINESS_HASH,
    ORIGINAL_HYPOTHESIS_STATEMENT,
    RESOLVED_SEMANTIC_FIELDS,
    ExposureControlCandidateValue,
    ExposureControlReadinessAmendment,
    ExposureControlSemanticSpecification,
)
from scripts.amend_exposure_control_readiness import (
    _amendment,
    _specification,
)


def _hypothesis() -> Any:
    return SimpleNamespace(
        mechanism=SimpleNamespace(value="Exposure Control"),
        hypothesis_hash=HYPOTHESIS_3_HASH,
        statement=ORIGINAL_HYPOTHESIS_STATEMENT,
        falsifiable_prediction=(
            "On predeclared independent data, an exposure-control-only variant "
            "changes time invested and average capital deployed in its declared "
            "direction; absent that exposure change, the mechanism is falsified."
        ),
    )


def _artifacts() -> tuple[
    ExposureControlSemanticSpecification, ExposureControlReadinessAmendment
]:
    specification = _specification(_hypothesis(), "synthetic-code")
    amendment = _amendment(specification, "synthetic-code")
    return specification, amendment


def test_exact_hypothesis_3_and_authority_identities() -> None:
    specification, amendment = _artifacts()
    assert specification.hypothesis_name == "Exposure Control"
    assert specification.hypothesis_hash == HYPOTHESIS_3_HASH
    assert amendment.hypothesis_hash == HYPOTHESIS_3_HASH
    assert specification.ledger_hash == LEDGER_HASH
    assert specification.previous_readiness_hash == M1_29_READINESS_HASH
    assert specification.holding_constraint_closure_hash == (M1_29_HOLDING_CLOSURE_HASH)
    assert specification.holding_constraint_synthesis_hash == M1_28_SYNTHESIS_HASH


def test_original_ledger_statement_is_preserved_verbatim() -> None:
    specification, _ = _artifacts()
    assert specification.original_ledger_statement == ORIGINAL_HYPOTHESIS_STATEMENT


def test_semantic_supplement_is_architecture_approved_not_ledger_sourced() -> None:
    specification, _ = _artifacts()
    assert specification.semantic_supplement_provenance == (
        "M1-30_ARCHITECTURE_APPROVED_SEMANTIC_SUPPLEMENT"
    )


def test_only_changed_dimension_is_off_state_target_percent() -> None:
    specification, _ = _artifacts()
    assert specification.changed_dimension == "off_state_target_percent"


def test_baseline_is_zero_and_reproduces_binary_off_mapping() -> None:
    specification, _ = _artifacts()
    assert specification.baseline_value == Decimal("0")
    assert (
        ExposureControlCandidateValue(
            role="BASELINE", off_state_target_percent=Decimal("0")
        ).off_state_target_percent
        == 0
    )


def test_on_mapping_is_one_and_off_mapping_is_the_variable() -> None:
    specification, _ = _artifacts()
    assert specification.on_state_target == Decimal("1")
    assert specification.off_state_target == "off_state_target_percent"


def test_control_is_fixed_and_not_dynamic() -> None:
    specification, _ = _artifacts()
    assert specification.control_type == "FIXED_TWO_STATE_EXPOSURE_MAPPING"
    assert specification.dynamic_control_prohibited is True


def test_volatility_dependency_is_none() -> None:
    specification, _ = _artifacts()
    assert specification.volatility_dependency == "NONE"


def test_raw_sma5_regime_and_signal_semantics_are_unchanged() -> None:
    specification, _ = _artifacts()
    assert specification.raw_sma5_regime_rule == (
        "CLOSE_GREATER_THAN_VISIBLE_SMA5_IS_ON_OTHERWISE_OFF"
    )
    assert specification.signal_semantics == "RAW_SMA5_REGIME_UNCHANGED"


def test_signal_persistence_is_disabled() -> None:
    specification, _ = _artifacts()
    assert specification.signal_persistence == "DISABLED"


def test_holding_constraint_is_disabled() -> None:
    specification, _ = _artifacts()
    assert specification.holding_constraint == "DISABLED"


def test_mechanism_has_no_path_dependence() -> None:
    specification, _ = _artifacts()
    assert specification.path_dependence == "NONE"


def test_initial_off_uses_the_same_exposure_floor() -> None:
    specification, _ = _artifacts()
    assert specification.initial_off_behavior == (
        "TARGET_PERCENT_EQUALS_OFF_STATE_TARGET_PERCENT"
    )


def test_entry_exit_interpretation_is_regime_to_target_mapping() -> None:
    specification, _ = _artifacts()
    assert specification.entry_exit_interpretation == (
        "REGIME_TO_TARGET_MAPPING_NOT_BINARY_ENTRY_EXIT"
    )


def test_candidate_values_are_not_frozen_or_selected() -> None:
    specification, amendment = _artifacts()
    assert specification.candidate_values_frozen is False
    assert specification.candidate_values == ()
    assert amendment.candidate_values_selected is False
    assert amendment.candidate_values == ()
    assert specification.candidate_design_constraints == CANDIDATE_DESIGN_CONSTRAINTS


@pytest.mark.parametrize("value", (Decimal("-0.01"), Decimal("1"), Decimal("2")))
def test_invalid_candidate_ratio_outside_bounds_is_rejected(value: Decimal) -> None:
    with pytest.raises(ValidationError):
        ExposureControlCandidateValue(
            role="NONBASELINE", off_state_target_percent=value
        )


def test_nonbaseline_zero_is_rejected() -> None:
    with pytest.raises(ValidationError, match="must exceed zero"):
        ExposureControlCandidateValue(
            role="NONBASELINE", off_state_target_percent=Decimal("0")
        )


def test_nonzero_baseline_is_rejected() -> None:
    with pytest.raises(ValidationError, match="must equal zero"):
        ExposureControlCandidateValue(
            role="BASELINE", off_state_target_percent=Decimal("0.5")
        )


def test_previous_m1_29_state_remains_historically_not_ready() -> None:
    _, amendment = _artifacts()
    assert amendment.previous_readiness_hash == M1_29_READINESS_HASH
    assert amendment.previous_readiness_state == "NOT_READY"
    assert amendment.historical_readiness_preserved is True


def test_all_six_fields_are_resolved_exactly() -> None:
    _, amendment = _artifacts()
    actual = tuple(
        (item.field_name, item.resolved_value)
        for item in amendment.resolved_semantic_fields
    )
    assert actual == RESOLVED_SEMANTIC_FIELDS
    assert amendment.unresolved_semantic_fields == ()


def test_complete_amendment_computes_ready_without_hardcoding() -> None:
    _, amendment = _artifacts()
    assert amendment.new_readiness_state == ("READY_FOR_DEVELOPMENT_PROTOCOL_FREEZE")


def test_dataset_contamination_is_exact_and_h3_is_unexecuted() -> None:
    specification, _ = _artifacts()
    states = {item.interval: item.state for item in specification.contamination_map}
    assert states == {
        "2010-2017": "OBSERVED_BY_HYPOTHESIS_1_AND_HYPOTHESIS_2",
        "2018-2021": "OBSERVED_BY_HYPOTHESIS_1_AND_HYPOTHESIS_2",
        "2025": "EVALUATED / STRICT_HOLDOUT_CONSUMED",
        "2026": "CONTAMINATED / PARTIALLY_EVALUATED",
        "2027": "NOT_FETCHED / NOT_OBSERVED",
    }
    assert all(
        not item.hypothesis_3_executed for item in specification.contamination_map
    )


def test_2027_is_untouched_and_provider_calls_are_zero() -> None:
    specification, amendment = _artifacts()
    assert specification.year_2027_state == "NOT_FETCHED / NOT_OBSERVED"
    assert specification.year_2027_metadata_count == 0
    assert amendment.year_2027_metadata_count == 0
    assert specification.provider_calls == 0


def test_side_effect_deltas_are_all_zero() -> None:
    _, amendment = _artifacts()
    assert amendment.real_research_executed is False
    assert amendment.side_effects == ReadinessSideEffects()


def test_specification_and_amendment_are_deterministic() -> None:
    first = _artifacts()
    second = _artifacts()
    assert first == second
    assert first[0].specification_hash == second[0].specification_hash
    assert first[1].amendment_hash == second[1].amendment_hash


def test_artifacts_reload_and_cross_reference(tmp_path: Path) -> None:
    specification, amendment = _artifacts()
    store = ExposureControlSemanticArtifactStore(tmp_path)
    store.write_specification(specification)
    store.write_amendment(amendment)
    assert store.load_specification() == specification
    assert store.load_amendment() == amendment


def test_artifact_tampering_is_detected(tmp_path: Path) -> None:
    specification, amendment = _artifacts()
    store = ExposureControlSemanticArtifactStore(tmp_path)
    store.write_specification(specification)
    store.write_amendment(amendment)
    store.specification_path.write_text(
        store.specification_path.read_text().replace(
            '"baseline_value": "0"', '"baseline_value": "0.5"'
        )
    )
    with pytest.raises(ResearchProtocolError, match="integrity"):
        store.load_specification()


def test_historical_artifact_outside_m1_30_is_not_overwritten(tmp_path: Path) -> None:
    historical = tmp_path / "m1-29" / "exposure_control_readiness.json"
    historical.parent.mkdir()
    historical.write_text("historical-not-ready")
    specification, amendment = _artifacts()
    store = ExposureControlSemanticArtifactStore(tmp_path / "m1-30")
    store.write_specification(specification)
    store.write_amendment(amendment)
    assert historical.read_text() == "historical-not-ready"
