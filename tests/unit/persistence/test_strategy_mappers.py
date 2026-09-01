"""Round-trip tests for all M0-10 strategy governance mappers."""

from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

from quantos.core.enums import (
    AssetType,
    StrategyApprovalAction,
    StrategyStatus,
    Timeframe,
)
from quantos.core.models import (
    FrequencySpec,
    ParameterSpec,
    Strategy,
    StrategyApprovalRecord,
    StrategySpecification,
    StrategyVersion,
    UniverseSpec,
)
from quantos.persistence.mappers import (
    strategy_approval_record_to_domain,
    strategy_approval_record_to_orm,
    strategy_specification_to_domain,
    strategy_specification_to_orm,
    strategy_to_domain,
    strategy_to_orm,
    strategy_version_to_domain,
    strategy_version_to_orm,
)

NOW = datetime(2026, 9, 2, tzinfo=timezone.utc)


def test_strategy_mapper_round_trip() -> None:
    entity = Strategy(
        strategy_code="example_strategy",
        name="Example Strategy",
        description="No trading logic.",
        created_at=NOW,
    )

    assert strategy_to_domain(strategy_to_orm(entity)) == entity


def test_strategy_version_mapper_round_trip() -> None:
    entity = StrategyVersion(
        strategy_id=uuid4(),
        version="1.2.3",
        status=StrategyStatus.APPROVED,
        spec_hash="a" * 64,
        code_hash="b" * 64,
        git_commit="c" * 40,
        created_at=NOW,
        approved_at=NOW,
        approved_by="human:reviewer",
    )

    assert strategy_version_to_domain(strategy_version_to_orm(entity)) == entity


def test_strategy_specification_mapper_round_trip_preserves_decimal() -> None:
    entity = StrategySpecification(
        strategy_id=uuid4(),
        version="1.0.0",
        hypothesis="Demonstration only.",
        universe=UniverseSpec(asset_types=(AssetType.ETF,)),
        frequency=FrequencySpec(bar=Timeframe.ONE_DAY),
        parameters=(ParameterSpec(name="decimal", value=Decimal("1.2300")),),
        created_at=NOW,
    )
    row = strategy_specification_to_orm(entity, uuid4(), "a" * 64)

    restored = strategy_specification_to_domain(row)
    assert restored == entity
    assert restored.parameters[0].value == Decimal("1.2300")
    assert row.specification_hash == "a" * 64


def test_strategy_approval_record_mapper_round_trip() -> None:
    entity = StrategyApprovalRecord(
        strategy_version_id=uuid4(),
        action=StrategyApprovalAction.APPROVE,
        actor="human:reviewer",
        timestamp=NOW,
        reason="Manual review completed.",
        correlation_id=uuid4(),
    )

    assert (
        strategy_approval_record_to_domain(strategy_approval_record_to_orm(entity))
        == entity
    )
