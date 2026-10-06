"""CN/US provider mapping and QMT gateway authority persistence."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0021_dual_market_feed_authority"
down_revision = "0020_paper_market_feed_scope"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "provider_instrument_mappings",
        sa.Column("mapping_hash", sa.String(64), primary_key=True),
        sa.Column("mapping_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.String(64), nullable=False),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("provider_symbol", sa.String(128), nullable=False),
        sa.Column("instrument_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(64), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "mapping_id", "version", name="uq_provider_mapping_version"
        ),
        sa.UniqueConstraint(
            "provider", "provider_symbol", "version", name="uq_provider_symbol_version"
        ),
        sa.UniqueConstraint(
            "instrument_id",
            "provider",
            "version",
            name="uq_instrument_provider_version",
        ),
    )
    op.create_table(
        "paper_gateway_identities",
        sa.Column("gateway_hash", sa.String(64), primary_key=True),
        sa.Column("gateway_id", sa.Uuid(), nullable=False),
        sa.Column("boot_id", sa.Uuid(), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("gateway_id", "boot_id", name="uq_gateway_boot_identity"),
    )
    op.create_table(
        "paper_gateway_audits",
        sa.Column("audit_id", sa.Uuid(), primary_key=True),
        sa.Column(
            "gateway_hash",
            sa.String(64),
            sa.ForeignKey("paper_gateway_identities.gateway_hash", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("record_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_table("paper_gateway_audits")
    op.drop_table("paper_gateway_identities")
    op.drop_table("provider_instrument_mappings")
