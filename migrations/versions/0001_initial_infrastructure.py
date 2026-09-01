"""Initial infrastructure without business tables."""

from collections.abc import Sequence

revision: str = "0001_initial_infrastructure"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Keep the initial revision intentionally empty."""


def downgrade() -> None:
    """Keep the initial downgrade intentionally empty."""
