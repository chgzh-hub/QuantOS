"""Close M1 engineering and freeze the M2 handoff without research execution."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import cast

from quantos.research.m1_engineering_closure_artifacts import (
    M1EngineeringClosureStore,
)
from quantos.research.m1_engineering_closure_models import (
    M1EngineeringClosure,
    M1ToM2Handoff,
    TypeDebtRepairRecord,
)
from quantos.research.m1_program_closure_artifacts import (
    M1ResearchProgramClosureStore,
)
from quantos.research.m1_program_closure_models import (
    LEDGER_HASH,
    M1ResearchProgramSynthesis,
    authority_records,
)

ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data" / "parquet"
RESEARCH_ROOT = DATA_ROOT / "research"
M1_47_ROOT = RESEARCH_ROOT / "m1-47"
M1_48_ROOT = RESEARCH_ROOT / "m1-48"
INITIAL_HEAD = "973ea61d55b8672917fc7ae0cb0fdfa581ed3bae"
EXPECTED_SYNTHESIS_HASH = (
    "741b831e347086e1b8103ccec7a483d092117838e70a59e6bc41cd8280974f5c"
)
EXPECTED_CLOSURE_HASH = (
    "a169c87c02b58f7856a4e28f764ea931c7d2193eec6201e69200d6856049dca9"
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


def _research_metadata() -> tuple[tuple[str, int, str], ...]:
    rows = []
    for path in RESEARCH_ROOT.rglob("*"):
        if not path.is_file() or path.is_relative_to(M1_48_ROOT):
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
    manifest_path = DATA_ROOT / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    files = manifest.get("files")
    if not isinstance(files, list):
        raise RuntimeError("Local market-data manifest is malformed.")
    if any(
        isinstance(item, dict) and item.get("partition_year") == 2027
        for item in files
    ):
        raise RuntimeError("2027 market-data metadata exists; fail closed.")


def _type_repairs() -> tuple[
    TypeDebtRepairRecord,
    TypeDebtRepairRecord,
    TypeDebtRepairRecord,
    TypeDebtRepairRecord,
    TypeDebtRepairRecord,
]:
    rows = (
        (
            "scripts/synthesize_signal_persistence_evidence.py",
            "381242bedd44fceba1f7d9ec129fd663b3b2ce40576a66ed349fef5cc320c94a",
            "377ca79d29eb4b75a65d22dc813f5b0dd5e1a45c2611f440ce85e33fe3560916",
            1,
            (
                "Named the already-fixed Development/Validation tuple with "
                "its Period type."
            ),
        ),
        (
            "scripts/execute_signal_persistence_development.py",
            "0fdb03a4ee489c41af81b322e57602ccbeb3cfcfc08be7618a4df519bad84efe",
            "e622b5107fc203dbb99ebf0487e605010d6e54d076cd58e2bbd0cca2a5d31f14",
            3,
            "Annotated the immutable lookup key and statically typed two decisions.",
        ),
        (
            "scripts/execute_holding_constraint_development.py",
            "d62e1c182f6b4a64e8d8b364de219a20929549ab6775c7a1bc5eb5a2bf9b5b53",
            "9d68158ef5f2fd9a7f9969031ccf0a7a903277221565957d03bab472aae9332c",
            9,
            "Annotated the existing lookup key and statically typed two decisions.",
        ),
        (
            "scripts/execute_exposure_control_development.py",
            "afe90ae8951488871cf1f5483347f72c188c2c6809f96d07bb923339c2941297",
            "1b70c59519eb8095ddc50c1a01567747731d82ff521d20b17f33bb9f90c7f26d",
            9,
            "Widened lookup annotations to their proven string/Decimal key interfaces.",
        ),
        (
            "scripts/freeze_exposure_closure_and_turnover_readiness.py",
            "3f1b19707a5421ff498d7fd66a05ad2bc4fe69d71276857bcf3a7e71fd85695a",
            "eee736693a07ded38e242f93865f8c5ea3c3828579aca9a8aca984461b86972c",
            2,
            "Typed semantic-question rows and risk-map instrument literals.",
        ),
    )
    repairs = tuple(
        TypeDebtRepairRecord(
            path=path,
            original_file_hash=original_hash,
            repaired_file_hash=repaired_hash,
            issue_count=issue_count,
            repair_summary=summary,
            repair_classification="NON_BEHAVIORAL_ENGINEERING_REPAIR",
            behavioral_logic_changed=False,
        )
        for path, original_hash, repaired_hash, issue_count, summary in rows
    )
    return cast(
        tuple[
            TypeDebtRepairRecord,
            TypeDebtRepairRecord,
            TypeDebtRepairRecord,
            TypeDebtRepairRecord,
            TypeDebtRepairRecord,
        ],
        repairs,
    )


def _assert_authority(
    synthesis: M1ResearchProgramSynthesis,
    closure_hash: str,
) -> None:
    if (
        synthesis.ledger_hash != LEDGER_HASH
        or synthesis.synthesis_hash != EXPECTED_SYNTHESIS_HASH
        or closure_hash != EXPECTED_CLOSURE_HASH
        or synthesis.hypotheses != authority_records()
        or synthesis.active_m1_hypotheses != 0
        or synthesis.year_2027_state != "NOT_FETCHED / NOT_OBSERVED"
    ):
        raise RuntimeError("M1-48 upstream research authority changed.")


def close_m1_engineering_and_handoff() -> dict[str, object]:
    if _git_head() != INITIAL_HEAD:
        raise RuntimeError("M1-48 Git baseline changed.")
    store = M1EngineeringClosureStore(M1_48_ROOT)
    if not store.is_empty():
        raise RuntimeError("M1-48 artifacts exist; replacement is prohibited.")

    program_store = M1ResearchProgramClosureStore(M1_47_ROOT)
    synthesis = program_store.load_synthesis()
    program_closure = program_store.load_closure()
    _assert_authority(synthesis, program_closure.closure_hash)
    _assert_2027_untouched()
    prior_artifacts = _research_metadata()

    repairs = _type_repairs()
    for repair in repairs:
        if _sha256(ROOT / repair.path) != repair.repaired_file_hash:
            raise RuntimeError(f"Type repair identity differs: {repair.path}")

    handoff = M1ToM2Handoff.create(synthesis, program_closure)
    store.write_handoff(handoff)
    closure = M1EngineeringClosure.create(handoff, repairs)
    store.write_closure(closure)

    if _research_metadata() != prior_artifacts:
        raise RuntimeError("M1-48 changed an upstream research artifact.")
    final_handoff = store.load_handoff()
    final_closure = store.load_closure()
    return {
        "status": "succeeded",
        "handoff_hash": final_handoff.handoff_hash,
        "engineering_closure_hash": final_closure.closure_hash,
        "research_state": final_closure.research_state,
        "engineering_state": final_closure.engineering_state,
        "overall_state": final_closure.overall_state,
        "handoff_state": final_closure.handoff_state,
        "active_m1_hypotheses": 0,
        "research_execution": 0,
        "provider_calls": 0,
        "future_2027_access": 0,
    }


def main() -> int:
    try:
        result = close_m1_engineering_and_handoff()
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
