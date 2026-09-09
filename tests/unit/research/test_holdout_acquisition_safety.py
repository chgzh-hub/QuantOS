"""Static safety boundary for the formal M1-13 acquisition script."""

import ast
from pathlib import Path


def test_formal_acquisition_does_not_import_behavior_or_performance_modules() -> None:
    path = Path("scripts/acquire_2025_holdout_dataset.py")
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imported = {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    }

    assert not any(module.startswith("quantos.strategy") for module in imported)
    assert not any(module.startswith("quantos.backtest") for module in imported)
    assert "quantos.research.comparison" not in imported
    assert "quantos.backtest.performance" not in imported
