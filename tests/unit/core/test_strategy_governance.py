"""Domain and stable-hash tests for strategy governance."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from quantos.core.enums import AssetType, StrategyStatus, Timeframe
from quantos.core.models import (
    FrequencySpec,
    ParameterSpec,
    RuleSpec,
    Strategy,
    StrategySpecification,
    StrategyVersion,
    UniverseSpec,
    is_live_eligible,
)
from quantos.core.strategy_hashing import (
    hash_strategy_code,
    hash_strategy_specification,
)

NOW = datetime(2026, 9, 2, tzinfo=timezone.utc)
SHA256_A = "a" * 64
SHA256_B = "b" * 64
GIT_SHA = "c" * 40


def make_specification(
    *,
    created_at: datetime = NOW,
    parameter_value: Decimal = Decimal("1.25"),
    entry_description: str = "Demonstration entry placeholder.",
) -> StrategySpecification:
    return StrategySpecification(
        strategy_id=uuid4(),
        version="1.0.0",
        hypothesis="Demonstration only; no trading logic.",
        universe=UniverseSpec(asset_types=(AssetType.ETF,), symbols=("DEMO",)),
        frequency=FrequencySpec(bar=Timeframe.ONE_DAY),
        parameters=(
            ParameterSpec(name="example", value=parameter_value),
        ),
        entry_rules=(RuleSpec(rule_id="entry_demo", description=entry_description),),
        created_at=created_at,
    )


def test_strategy_identity_and_version_formats_are_validated() -> None:
    entity = Strategy(strategy_code="example_strategy", name="Example Strategy")
    version = StrategyVersion(strategy_id=entity.strategy_id, version="1.0.0")

    assert entity.strategy_id.version == 4
    assert version.status is StrategyStatus.DRAFT

    for invalid_code in ("", "Example", "example strategy", "_example", "a-b"):
        with pytest.raises(ValidationError):
            Strategy(strategy_code=invalid_code, name="Invalid")
    for invalid_version in ("1", "1.0", "01.0.0", "1.0.0-beta"):
        with pytest.raises(ValidationError):
            StrategyVersion(strategy_id=entity.strategy_id, version=invalid_version)


def test_strategy_version_validates_hashes_git_sha_and_approval_facts() -> None:
    strategy_id = uuid4()
    valid = StrategyVersion(
        strategy_id=strategy_id,
        version="1.0.0",
        spec_hash=SHA256_A,
        code_hash=SHA256_B,
        git_commit=GIT_SHA,
    )

    assert valid.git_commit == GIT_SHA
    with pytest.raises(ValidationError):
        StrategyVersion(
            strategy_id=strategy_id,
            version="1.0.0",
            code_hash="short",
        )
    with pytest.raises(ValidationError):
        StrategyVersion(
            strategy_id=strategy_id,
            version="1.0.0",
            git_commit="d" * 39,
        )
    with pytest.raises(ValidationError, match="human approval facts"):
        StrategyVersion(
            strategy_id=strategy_id,
            version="1.0.0",
            status=StrategyStatus.APPROVED,
        )


def test_strategy_governance_timestamps_must_be_timezone_aware() -> None:
    with pytest.raises(ValidationError, match="timezone"):
        Strategy(
            strategy_code="example",
            name="Example",
            created_at=datetime(2026, 1, 1),
        )


def test_specification_hash_is_canonical_and_excludes_nonbehavior_fields() -> None:
    first = make_specification()
    reordered_input = {
        "risk_requirements": [],
        "position_rules": [],
        "exit_rules": [],
        "entry_rules": [
            {"description": "Demonstration entry placeholder.", "rule_id": "entry_demo"}
        ],
        "parameters": [{"value": Decimal("1.25"), "name": "example"}],
        "frequency": {"bar": "1d"},
        "universe": {"symbols": ["DEMO"], "asset_types": ["etf"]},
        "hypothesis": "Demonstration only; no trading logic.",
        "version": "1.0.0",
        "strategy_id": first.strategy_id,
        "specification_id": uuid4(),
        "created_at": NOW + timedelta(days=10),
    }
    reordered = StrategySpecification.model_validate(reordered_input)

    assert hash_strategy_specification(first) == hash_strategy_specification(reordered)


def test_specification_hash_changes_with_parameter_or_entry_rule() -> None:
    baseline = make_specification()
    changed_parameter = baseline.model_copy(
        update={
            "parameters": (ParameterSpec(name="example", value=Decimal("1.26")),)
        }
    )
    changed_rule = baseline.model_copy(
        update={
            "entry_rules": (
                RuleSpec(rule_id="entry_demo", description="Changed placeholder."),
            )
        }
    )

    assert hash_strategy_specification(baseline) != hash_strategy_specification(
        changed_parameter
    )
    assert hash_strategy_specification(baseline) != hash_strategy_specification(
        changed_rule
    )


def test_code_hash_is_stable_and_sensitive_to_one_character() -> None:
    assert hash_strategy_code("x = 1") == hash_strategy_code(b"x = 1")
    assert hash_strategy_code("x = 1") != hash_strategy_code("x = 2")


def test_live_eligibility_explains_missing_governance_facts() -> None:
    draft = StrategyVersion(strategy_id=uuid4(), version="1.0.0")
    result = is_live_eligible(draft)

    assert result.eligible is False
    assert set(result.reasons) == {
        "strategy_not_approved",
        "missing_approved_by",
        "missing_approved_at",
        "missing_spec_hash",
        "missing_code_hash",
        "missing_git_commit",
    }

    approved = StrategyVersion(
        strategy_id=draft.strategy_id,
        version="1.0.0",
        status=StrategyStatus.APPROVED,
        spec_hash=SHA256_A,
        code_hash=SHA256_B,
        git_commit=GIT_SHA,
        approved_at=NOW,
        approved_by="human:reviewer",
    )
    assert is_live_eligible(approved).eligible is True
    assert is_live_eligible(approved).reasons == ()
