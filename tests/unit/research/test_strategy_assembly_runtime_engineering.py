"""Synthetic-only M2-07 Assembly runtime engineering regression tests."""

from decimal import Decimal

from quantos.research.strategy_assembly_development_evaluation_models import (
    sequence_hash,
)


def test_decimal_target_sequence_has_deterministic_hash() -> None:
    """The M2-05 diagnostics path must serialize Decimal targets safely."""

    first = sequence_hash((Decimal("0"), Decimal("1"), Decimal("1.00")))
    second = sequence_hash((Decimal("0"), Decimal("1"), Decimal("1.00")))
    assert first == second
