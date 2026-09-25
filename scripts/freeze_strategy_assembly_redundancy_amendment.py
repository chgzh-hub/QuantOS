"""Freeze the pre-observation M2-04 redundancy amendment without market data."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

from quantos.research.strategy_assembly_development_protocol_artifacts import (
    StrategyAssemblyDevelopmentProtocolStore,
)
from quantos.research.strategy_assembly_redundancy_amendment_artifacts import (
    StrategyAssemblyRedundancyAmendmentStore,
)
from quantos.research.strategy_assembly_redundancy_amendment_models import (
    ORIGINAL_PROTOCOL_HASH,
    StrategyAssemblyDevelopmentBlockedAttempt,
    StrategyAssemblyDevelopmentEffectiveProtocol,
    StrategyAssemblyDevelopmentProtocolAmendment,
)

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M2_02_ROOT = RESEARCH_ROOT / "m2-02"
M2_03_ROOT = RESEARCH_ROOT / "m2-03"
M2_04_ROOT = RESEARCH_ROOT / "m2-04"
INITIAL_HEAD = "473d5298e8afbcd5a50d3fe55830cd7863a321c0"
ORIGINAL_PROTOCOL_FILE_SHA256 = (
    "276074131e322a9adf749d22c704af773a8b203505cbdf2e9e5705b6940458c7"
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


def _upstream_research_metadata() -> tuple[tuple[str, int, str], ...]:
    rows: list[tuple[str, int, str]] = []
    for path in RESEARCH_ROOT.rglob("*"):
        if not path.is_file() or path.is_relative_to(M2_04_ROOT):
            continue
        rows.append(
            (
                path.relative_to(RESEARCH_ROOT).as_posix(),
                path.stat().st_size,
                _sha256(path),
            )
        )
    return tuple(sorted(rows))


def _assert_no_m2_03_result_artifact() -> None:
    if M2_03_ROOT.exists() and any(M2_03_ROOT.rglob("*")):
        raise RuntimeError("M2-03 artifacts exist; exposure audit must fail closed.")


def freeze_strategy_assembly_redundancy_amendment() -> dict[str, object]:
    if _git_head() != INITIAL_HEAD:
        raise RuntimeError("M2-04 Git baseline changed.")

    original_store = StrategyAssemblyDevelopmentProtocolStore(M2_02_ROOT)
    original = original_store.load()
    original_path = original_store.protocol_path
    if (
        original.protocol_hash != ORIGINAL_PROTOCOL_HASH
        or original.protocol_state != "ASSEMBLY_DEVELOPMENT_RESERVED"
        or _sha256(original_path) != ORIGINAL_PROTOCOL_FILE_SHA256
    ):
        raise RuntimeError("Original M2-02 protocol identity changed.")
    if any(
        (
            original.strategy_runs,
            original.backtests,
            original.replay_runs,
            original.metrics_runs,
            original.provider_calls,
            original.snapshot_delta,
            original.approval_delta,
            original.paper_live_delta,
            original.future_2027_access,
        )
    ):
        raise RuntimeError("Original protocol no longer proves a zero-execution state.")

    _assert_no_m2_03_result_artifact()
    output_store = StrategyAssemblyRedundancyAmendmentStore(M2_04_ROOT)
    if not output_store.is_empty():
        raise RuntimeError("M2-04 artifacts exist; replacement is prohibited.")

    upstream_before = _upstream_research_metadata()
    blocked = StrategyAssemblyDevelopmentBlockedAttempt.create(original)
    output_store.write_blocked_attempt(blocked)
    amendment = StrategyAssemblyDevelopmentProtocolAmendment.create(original, blocked)
    output_store.write_amendment(amendment)
    effective = StrategyAssemblyDevelopmentEffectiveProtocol.create(original, amendment)
    output_store.write_effective_protocol(effective)

    if _upstream_research_metadata() != upstream_before:
        raise RuntimeError("M2-04 changed an upstream research artifact.")
    if _sha256(original_path) != ORIGINAL_PROTOCOL_FILE_SHA256:
        raise RuntimeError("M2-04 changed the original M2-02 protocol.")

    final_blocked = output_store.load_blocked_attempt()
    final_amendment = output_store.load_amendment()
    final_effective = output_store.load_effective_protocol()
    return {
        "status": "succeeded",
        "blocked_attempt_hash": final_blocked.blocked_attempt_hash,
        "exposure_classification": final_blocked.exposure_classification,
        "amendment_hash": final_amendment.amendment_hash,
        "effective_protocol_hash": final_effective.effective_protocol_hash,
        "effective_protocol_state": final_effective.effective_protocol_state,
        "strategy_runs": final_amendment.strategy_runs,
        "backtests": final_amendment.backtests,
        "replay_runs": final_amendment.replay_runs,
        "metrics_runs": final_amendment.metrics_runs,
        "provider_calls": final_amendment.provider_calls,
        "snapshot_delta": final_amendment.snapshot_delta,
        "strategy_version_delta": final_amendment.strategy_version_delta,
        "logical_observations": final_amendment.logical_observations,
        "validation_performance_access": (
            final_amendment.validation_performance_access
        ),
        "future_2027_access": final_amendment.future_2027_access,
    }


def main() -> int:
    try:
        result = freeze_strategy_assembly_redundancy_amendment()
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
