"""Freeze M2-01 architecture without market data or research execution."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

from quantos.research.m1_engineering_closure_artifacts import (
    M1EngineeringClosureStore,
)
from quantos.research.m1_engineering_closure_models import (
    M1EngineeringClosure,
    M1ToM2Handoff,
)
from quantos.research.m1_program_closure_artifacts import (
    M1ResearchProgramClosureStore,
)
from quantos.research.strategy_assembly_architecture_artifacts import (
    StrategyAssemblyArchitectureStore,
)
from quantos.research.strategy_assembly_architecture_models import (
    StrategyAssemblyArchitectureDecision,
    StrategyAssemblySemanticSpecification,
)

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M1_47_ROOT = RESEARCH_ROOT / "m1-47"
M1_48_ROOT = RESEARCH_ROOT / "m1-48"
M2_01_ROOT = RESEARCH_ROOT / "m2-01"
INITIAL_HEAD = "7f8d3f1b018cb866f17aa23b99d364d82ab6cce1"
EXPECTED_PROGRAM_SYNTHESIS_HASH = (
    "741b831e347086e1b8103ccec7a483d092117838e70a59e6bc41cd8280974f5c"
)
EXPECTED_PROGRAM_CLOSURE_HASH = (
    "a169c87c02b58f7856a4e28f764ea931c7d2193eec6201e69200d6856049dca9"
)
EXPECTED_HANDOFF_HASH = (
    "cc6cb1631309d016546d15c848bbb7e012625361b08ff6e7ab55ac9ed05fc118"
)
EXPECTED_ENGINEERING_CLOSURE_HASH = (
    "abeb6210d1fb6f225d6c4233a725570881c7102f1366cb24ff3f012c8a98c481"
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _git_head() -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _upstream_metadata() -> tuple[tuple[str, int, str], ...]:
    rows = []
    for path in RESEARCH_ROOT.rglob("*"):
        if not path.is_file() or path.is_relative_to(M2_01_ROOT):
            continue
        rows.append(
            (
                path.relative_to(RESEARCH_ROOT).as_posix(),
                path.stat().st_size,
                _sha256(path),
            )
        )
    return tuple(sorted(rows))


def _assert_2027_untouched() -> None:
    manifest = json.loads((DATA_ROOT / "manifest.json").read_text())
    files = manifest.get("files")
    if not isinstance(files, list):
        raise RuntimeError("Local market-data manifest is malformed.")
    if any(
        isinstance(item, dict) and item.get("partition_year") == 2027 for item in files
    ):
        raise RuntimeError("2027 market-data metadata exists; fail closed.")


def _assert_authority() -> tuple[M1ToM2Handoff, M1EngineeringClosure]:
    program_store = M1ResearchProgramClosureStore(M1_47_ROOT)
    synthesis = program_store.load_synthesis()
    program_closure = program_store.load_closure()
    engineering_store = M1EngineeringClosureStore(M1_48_ROOT)
    handoff = engineering_store.load_handoff()
    engineering_closure = engineering_store.load_closure()
    if (
        synthesis.synthesis_hash != EXPECTED_PROGRAM_SYNTHESIS_HASH
        or program_closure.closure_hash != EXPECTED_PROGRAM_CLOSURE_HASH
        or handoff.handoff_hash != EXPECTED_HANDOFF_HASH
        or engineering_closure.closure_hash != EXPECTED_ENGINEERING_CLOSURE_HASH
        or engineering_closure.overall_state != "M1_COMPLETE"
        or handoff.future_2027_state != "NOT_FETCHED / NOT_OBSERVED"
    ):
        raise RuntimeError("M2-01 authority differs from the frozen M1 handoff.")
    return handoff, engineering_closure


def freeze_strategy_assembly_architecture() -> dict[str, object]:
    if _git_head() != INITIAL_HEAD:
        raise RuntimeError("M2-01 Git baseline changed.")
    store = StrategyAssemblyArchitectureStore(M2_01_ROOT)
    if not store.is_empty():
        raise RuntimeError("M2-01 artifacts exist; replacement is prohibited.")

    handoff, _ = _assert_authority()
    _assert_2027_untouched()
    upstream_before = _upstream_metadata()

    decision = StrategyAssemblyArchitectureDecision.create()
    store.write_decision(decision)
    specification = StrategyAssemblySemanticSpecification.create(handoff, decision)
    store.write_specification(specification)

    if _upstream_metadata() != upstream_before:
        raise RuntimeError("M2-01 changed an upstream research artifact.")
    final_decision = store.load_decision()
    final_specification = store.load_specification()
    return {
        "status": "succeeded",
        "selected_architecture": final_decision.selected_architecture,
        "architecture_decision_hash": final_decision.decision_hash,
        "semantic_specification_hash": final_specification.specification_hash,
        "performance_access": 0,
        "strategy_runs": 0,
        "backtests": 0,
        "replay": 0,
        "metrics": 0,
        "provider_calls": 0,
        "snapshot_delta": 0,
        "approval_delta": 0,
        "production_side_effects": 0,
        "future_2027_access": 0,
    }


def main() -> int:
    try:
        result = freeze_strategy_assembly_architecture()
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
