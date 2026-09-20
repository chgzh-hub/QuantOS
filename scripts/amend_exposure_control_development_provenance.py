"""Append the authorized M1-32 accounting-source provenance correction."""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path
from uuid import UUID

from quantos.research.exposure_control_development_evaluation_artifacts import (
    ExposureControlDevelopmentEvaluationStore,
)
from quantos.research.exposure_control_development_provenance_artifacts import (
    ExposureControlDevelopmentProvenanceStore,
)
from quantos.research.exposure_control_development_provenance_models import (
    BASE_GIT_COMMIT,
    finalize_provenance_amendment,
)

ROOT = Path(__file__).resolve().parents[1]
M1_32_ROOT = ROOT / "data" / "parquet" / "research" / "m1-32"
PORTFOLIO_PATH = ROOT / "quantos" / "backtest" / "portfolio.py"
EXPECTED_EVALUATION_ID = UUID("88e2dd1d-ec16-56fd-8682-bcc2c715166d")
EXPECTED_EVALUATION_HASH = (
    "89fb167ac7afe3ecde5fdf486c4265a1a4c048a72306d478b6cf57bfa505820d"
)
EXPECTED_BASE_PORTFOLIO_SHA256 = (
    "d8f3f0e38d0721abab4dba4eaf8d0f20f89547976138c61c6293b3c5ea98ead6"
)
EXPECTED_EXECUTED_PORTFOLIO_SHA256 = (
    "685ff7a721368bfd937e02bb0534866bd254a03c5f3abc76417884f48c9d24f8"
)


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _base_portfolio_content() -> bytes:
    completed = subprocess.run(
        [
            "git",
            "show",
            f"{BASE_GIT_COMMIT}:quantos/backtest/portfolio.py",
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    return completed.stdout


def main() -> None:
    evaluation = ExposureControlDevelopmentEvaluationStore(M1_32_ROOT).load()
    if (
        evaluation.evaluation_id != EXPECTED_EVALUATION_ID
        or evaluation.evaluation_hash != EXPECTED_EVALUATION_HASH
    ):
        raise RuntimeError("The immutable M1-32 evaluation identity changed.")
    base_hash = _sha256(_base_portfolio_content())
    executed_hash = _sha256(PORTFOLIO_PATH.read_bytes())
    if base_hash != EXPECTED_BASE_PORTFOLIO_SHA256:
        raise RuntimeError("The M1-31 base PortfolioAccounting source changed.")
    if executed_hash != EXPECTED_EXECUTED_PORTFOLIO_SHA256:
        raise RuntimeError("The executed PortfolioAccounting source changed.")

    amendment = finalize_provenance_amendment(
        evaluation,
        base_portfolio_sha256=base_hash,
        executed_portfolio_sha256=executed_hash,
    )
    store = ExposureControlDevelopmentProvenanceStore(M1_32_ROOT)
    store.write(evaluation, amendment)
    reloaded = store.load(evaluation)
    if reloaded != amendment:
        raise RuntimeError("M1-32 provenance amendment reload differs.")

    print("M1-32 provenance amendment: frozen")
    print(f"amendment_id={amendment.amendment_id}")
    print(f"amendment_hash={amendment.amendment_hash}")
    print("original_evaluation_preserved=true")
    print("formal_run_repeated=false")
    print("database_rows_rewritten=false")


if __name__ == "__main__":
    main()
