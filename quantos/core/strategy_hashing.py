"""Stable, non-executing hashes for strategy specifications and source text."""

import hashlib
import json

from quantos.core.models.strategy import StrategySpecification

SPECIFICATION_HASH_FIELDS = {
        "hypothesis",
        "universe",
        "frequency",
        "parameters",
        "entry_rules",
        "exit_rules",
        "position_rules",
        "risk_requirements",
}


def hash_strategy_specification(specification: StrategySpecification) -> str:
    """Hash canonical behavioral JSON while excluding identity and timestamps."""
    dumped = specification.model_dump(mode="json", include=SPECIFICATION_HASH_FIELDS)
    canonical = json.dumps(
        dumped,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def hash_strategy_code(source: str | bytes) -> str:
    """Hash supplied source bytes without executing or scanning the repository."""
    encoded = source.encode("utf-8") if isinstance(source, str) else source
    return hashlib.sha256(encoded).hexdigest()
