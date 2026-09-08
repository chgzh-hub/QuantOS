"""Fail-closed guard for ordinary research over reserved holdout ranges."""

from __future__ import annotations

from datetime import datetime

from quantos.research.exceptions import ResearchProtocolError
from quantos.research.holdout_artifacts import HoldoutProtocolArtifactStore


class HoldoutResearchGuard:
    """Block reserved ranges until a future bound execution plan is supported."""

    def __init__(self, artifacts: HoldoutProtocolArtifactStore) -> None:
        self._artifacts = artifacts

    def require_ordinary_research_allowed(
        self,
        *,
        start: datetime,
        end: datetime,
    ) -> None:
        lock = self._artifacts.load()
        reservation = lock.reservation
        if start < reservation.end and reservation.start < end:
            raise ResearchProtocolError(
                "Ordinary research cannot evaluate a reserved unseen holdout."
            )

    def require_bound_execution_allowed(
        self,
        *,
        protocol_hash: str,
        dataset_snapshot_hash: str | None,
    ) -> None:
        lock = self._artifacts.load()
        if protocol_hash != lock.protocol.protocol_hash:
            raise ResearchProtocolError("Bound holdout protocol identity differs.")
        if dataset_snapshot_hash is None:
            raise ResearchProtocolError("Bound holdout Snapshot identity is absent.")
        raise ResearchProtocolError(
            "Bound holdout execution is not enabled before the later execution stage."
        )
