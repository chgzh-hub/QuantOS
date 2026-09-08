"""Atomic artifact-backed persistence for strict holdout reservations."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from pydantic import ValidationError

from quantos.data.snapshot.hashing import canonical_json_bytes
from quantos.research.exceptions import ResearchProtocolError
from quantos.research.holdout_models import (
    HoldoutObservation,
    HoldoutObservationState,
    HoldoutProtocolLockArtifact,
    HoldoutReservation,
    StrictHoldoutResearchProtocol,
)

HOLDOUT_LOCK_FILENAME = "spy-arcx-2025-strict-holdout.json"


class HoldoutProtocolArtifactStore:
    """Persist one immutable protocol and reservation without a database table."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def lock_path(self) -> Path:
        return self._root / HOLDOUT_LOCK_FILENAME

    def reserve(
        self,
        protocol: StrictHoldoutResearchProtocol,
        *,
        observed_intervals: tuple[HoldoutObservation, ...] = (),
    ) -> HoldoutProtocolLockArtifact:
        self._reject_observed_overlap(protocol, observed_intervals)
        if self.lock_path.exists():
            existing = self.load()
            if existing.protocol.protocol_hash == protocol.protocol_hash:
                return existing
            if _overlaps(
                existing.reservation.start,
                existing.reservation.end,
                protocol.evaluation_start,
                protocol.evaluation_end,
            ):
                raise ResearchProtocolError(
                    "A conflicting strict holdout reservation already exists."
                )
        reservation = HoldoutReservation.create(protocol)
        artifact = HoldoutProtocolLockArtifact.create(protocol, reservation)
        self._write_immutable(artifact)
        return artifact

    def load(self) -> HoldoutProtocolLockArtifact:
        path = self.lock_path
        if (
            not path.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError("Strict holdout lock artifact is missing.")
        try:
            return HoldoutProtocolLockArtifact.model_validate_json(
                path.read_text(encoding="utf-8")
            )
        except (OSError, ValidationError) as error:
            raise ResearchProtocolError(
                "Strict holdout lock artifact failed integrity validation."
            ) from error

    def _write_immutable(self, artifact: HoldoutProtocolLockArtifact) -> None:
        self._root.mkdir(parents=True, exist_ok=True)
        if self.lock_path.exists():
            raise ResearchProtocolError("Strict holdout lock already exists.")
        temporary = self._root / f".{HOLDOUT_LOCK_FILENAME}.tmp"
        if temporary.exists():
            raise ResearchProtocolError("Strict holdout staging conflict.")
        content = canonical_json_bytes(artifact.model_dump(mode="json"))
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.lock_path)
        except OSError as error:
            raise ResearchProtocolError(
                "Strict holdout lock could not be persisted atomically."
            ) from error

    @staticmethod
    def _reject_observed_overlap(
        protocol: StrictHoldoutResearchProtocol,
        observed: tuple[HoldoutObservation, ...],
    ) -> None:
        for item in observed:
            if (
                item.instrument == protocol.instrument
                and item.state is HoldoutObservationState.EVALUATED
                and _overlaps(
                    item.start,
                    item.end,
                    protocol.evaluation_start,
                    protocol.evaluation_end,
                )
            ):
                raise ResearchProtocolError(
                    "An evaluated interval cannot be reserved as strictly unseen."
                )


def _overlaps(
    left_start: datetime,
    left_end: datetime,
    right_start: datetime,
    right_end: datetime,
) -> bool:
    return left_start < right_end and right_start < left_end
