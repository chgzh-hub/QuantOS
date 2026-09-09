"""Atomic immutable storage for the M1-16 research-hypothesis ledger."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.post_holdout_hypotheses_models import (
    ResearchHypothesisLedger,
)

HYPOTHESIS_LEDGER_FILENAME = "hypotheses.json"


class ResearchHypothesisArtifactStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def path(self) -> Path:
        return self._root / HYPOTHESIS_LEDGER_FILENAME

    def load(self) -> ResearchHypothesisLedger:
        path = self.path.resolve()
        if (
            not path.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError(
                "Research Hypothesis Ledger artifact is absent or unsafe."
            )
        try:
            return ResearchHypothesisLedger.model_validate_json(path.read_bytes())
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "Research Hypothesis Ledger failed integrity validation."
            ) from error

    def write(self, ledger: ResearchHypothesisLedger) -> Path:
        path = self.path.resolve()
        if not path.is_relative_to(self._root):
            raise ResearchProtocolError("Unsafe Research Hypothesis Ledger path.")
        content = ledger.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if path.read_bytes() != content:
                raise ResearchProtocolError(
                    "Research Hypothesis Ledger artifact identity conflict."
                )
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError("Research Hypothesis Ledger staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError(
                "Research Hypothesis Ledger write failed."
            ) from error
        return path
