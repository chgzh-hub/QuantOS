"""Freeze M2-02 without executing an assembled strategy or reading market data."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

from quantos.research.m1_engineering_closure_artifacts import (
    M1EngineeringClosureStore,
)
from quantos.research.strategy_assembly_architecture_artifacts import (
    StrategyAssemblyArchitectureStore,
)
from quantos.research.strategy_assembly_development_protocol_artifacts import (
    StrategyAssemblyDevelopmentProtocolStore,
)
from quantos.research.strategy_assembly_development_protocol_models import (
    DECISION_HASH,
    HANDOFF_HASH,
    SPECIFICATION_HASH,
    StrategyAssemblyDevelopmentProtocol,
)

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M1_48_ROOT = RESEARCH_ROOT / "m1-48"
M2_01_ROOT = RESEARCH_ROOT / "m2-01"
M2_02_ROOT = RESEARCH_ROOT / "m2-02"
INITIAL_HEAD = "39af49d5cc946cf083396d9f6204b1d8e17d2fc9"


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
    rows: list[tuple[str, int, str]] = []
    for path in RESEARCH_ROOT.rglob("*"):
        if not path.is_file() or path.is_relative_to(M2_02_ROOT):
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


def freeze_strategy_assembly_development_protocol() -> dict[str, object]:
    if _git_head() != INITIAL_HEAD:
        raise RuntimeError("M2-02 Git baseline changed.")

    output_store = StrategyAssemblyDevelopmentProtocolStore(M2_02_ROOT)
    if not output_store.is_empty():
        raise RuntimeError("M2-02 artifact exists; replacement is prohibited.")

    handoff = M1EngineeringClosureStore(M1_48_ROOT).load_handoff()
    architecture_store = StrategyAssemblyArchitectureStore(M2_01_ROOT)
    decision = architecture_store.load_decision()
    specification = architecture_store.load_specification()
    if (
        handoff.handoff_hash != HANDOFF_HASH
        or decision.decision_hash != DECISION_HASH
        or specification.specification_hash != SPECIFICATION_HASH
        or decision.selected_architecture != "H4_THEN_H1_THEN_H2"
    ):
        raise RuntimeError("M2-02 authority differs from frozen upstream artifacts.")

    _assert_2027_untouched()
    upstream_before = _upstream_metadata()
    protocol = StrategyAssemblyDevelopmentProtocol.create(
        handoff, decision, specification
    )
    output_store.write(protocol)
    if _upstream_metadata() != upstream_before:
        raise RuntimeError("M2-02 changed an upstream research artifact.")

    final = output_store.load()
    return {
        "status": "succeeded",
        "protocol_state": final.protocol_state,
        "protocol_hash": final.protocol_hash,
        "configuration_hashes": {
            item.code: item.configuration_hash for item in final.configurations
        },
        "strategy_runs": final.strategy_runs,
        "backtests": final.backtests,
        "replay_runs": final.replay_runs,
        "metrics_runs": final.metrics_runs,
        "provider_calls": final.provider_calls,
        "snapshot_delta": final.snapshot_delta,
        "approval_delta": final.approval_delta,
        "paper_live_delta": final.paper_live_delta,
        "future_2027_access": final.future_2027_access,
    }


def main() -> int:
    try:
        result = freeze_strategy_assembly_development_protocol()
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
