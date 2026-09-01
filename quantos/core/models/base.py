"""Shared behavior for immutable, database-independent domain models."""

from pydantic import BaseModel, ConfigDict


class DomainModel(BaseModel):
    """Strict immutable base for all core domain facts and snapshots."""

    model_config = ConfigDict(extra="forbid", frozen=True)
