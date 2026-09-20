"""Immutable storage for the append-only M1-32 provenance correction."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from pydantic import ValidationError

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.exposure_control_development_evaluation_models import (
    ExposureControlDevelopmentEvaluation,
)
from quantos.research.exposure_control_development_provenance_models import (
    ExposureControlDevelopmentProvenanceAmendment,
)


class ExposureControlDevelopmentProvenanceStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def path(self) -> Path:
        return self._root / "provenance_amendment.json"

    def write(
        self,
        evaluation: ExposureControlDevelopmentEvaluation,
        amendment: ExposureControlDevelopmentProvenanceAmendment,
    ) -> Path:
        self._validate_link(evaluation, amendment)
        path = self.path.resolve()
        if not path.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe M1-32 provenance amendment path.")
        content = amendment.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if path.read_bytes() != content:
                raise ResearchProtocolError(
                    "M1-32 provenance amendment identity conflict."
                )
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError(
                "M1-32 provenance amendment staging conflict."
            )
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError(
                "M1-32 provenance amendment write failed."
            ) from error
        return path

    def load(
        self, evaluation: ExposureControlDevelopmentEvaluation
    ) -> ExposureControlDevelopmentProvenanceAmendment:
        path = self.path.resolve()
        if (
            not path.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError(
                "M1-32 provenance amendment is absent or unsafe."
            )
        try:
            amendment = (
                ExposureControlDevelopmentProvenanceAmendment.model_validate_json(
                    path.read_bytes()
                )
            )
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "M1-32 provenance amendment failed integrity validation."
            ) from error
        self._validate_link(evaluation, amendment)
        return amendment

    @staticmethod
    def _validate_link(
        evaluation: ExposureControlDevelopmentEvaluation,
        amendment: ExposureControlDevelopmentProvenanceAmendment,
    ) -> None:
        provenance_hash = hashlib.sha256(
            evaluation.code_provenance.encode("utf-8")
        ).hexdigest()
        if (
            amendment.original_evaluation_id != evaluation.evaluation_id
            or amendment.original_evaluation_hash != evaluation.evaluation_hash
            or amendment.original_code_provenance_hash != provenance_hash
            or amendment.selected_candidate != evaluation.selected_candidate
            or amendment.validation_state != evaluation.validation_state
            or amendment.validation_strategy_runs != evaluation.validation_strategy_runs
            or amendment.year_2027_state != evaluation.year_2027_state
            or amendment.provider_calls != evaluation.provider_calls
        ):
            raise ResearchProtocolError(
                "M1-32 provenance amendment references a different evaluation."
            )
