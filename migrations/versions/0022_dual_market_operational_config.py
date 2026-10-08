"""Non-secret dual-market operational configuration persistence."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0022_dual_market_operational_config"
down_revision = "0021_dual_market_feed_authority"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "alembic_version",
        "version_num",
        existing_type=sa.String(32),
        type_=sa.String(64),
        existing_nullable=False,
    )
    op.create_table(
        "dual_market_operational_configurations",
        sa.Column("configuration_hash", sa.String(64), primary_key=True),
        sa.Column("configuration_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.String(64), nullable=False),
        sa.Column("state", sa.String(64), nullable=False),
        sa.Column(
            "allowlist_hash",
            sa.String(64),
            sa.ForeignKey(
                "paper_instrument_allowlists.allowlist_hash", ondelete="RESTRICT"
            ),
            nullable=False,
        ),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "configuration_id",
            "version",
            name="uq_dual_market_configuration_version",
        ),
    )
    op.create_table(
        "operational_provider_validation_audits",
        sa.Column("audit_id", sa.Uuid(), primary_key=True),
        sa.Column(
            "configuration_hash",
            sa.String(64),
            sa.ForeignKey(
                "dual_market_operational_configurations.configuration_hash",
                ondelete="RESTRICT",
            ),
            nullable=False,
        ),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("outcome", sa.String(64), nullable=False),
        sa.Column("evidence_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_table("operational_provider_validation_audits")
    op.drop_table("dual_market_operational_configurations")
