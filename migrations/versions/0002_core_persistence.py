"""Create the approved M0-08 core persistence tables.

Revision ID: 0002_core_persistence
Revises: 0001_initial_infrastructure
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_core_persistence"
down_revision: str | None = "0001_initial_infrastructure"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NUMERIC = sa.Numeric(38, 18)


def upgrade() -> None:
    """Create exactly the eight approved core business tables."""
    op.create_table(
        "instruments",
        sa.Column("instrument_id", sa.Uuid(), nullable=False),
        sa.Column("symbol", sa.String(64), nullable=False),
        sa.Column("exchange", sa.String(32), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("asset_type", sa.String(32), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("lot_size", NUMERIC, nullable=False),
        sa.Column("tick_size", NUMERIC, nullable=False),
        sa.Column("listing_date", sa.Date(), nullable=True),
        sa.Column("delisting_date", sa.Date(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("lot_size > 0", name="ck_instruments_lot_size_positive"),
        sa.CheckConstraint(
            "tick_size > 0", name="ck_instruments_tick_size_positive"
        ),
        sa.PrimaryKeyConstraint("instrument_id"),
        sa.UniqueConstraint(
            "symbol", "exchange", name="uq_instruments_symbol_exchange"
        ),
    )

    op.create_table(
        "signals",
        sa.Column("signal_id", sa.Uuid(), nullable=False),
        sa.Column("strategy_id", sa.String(128), nullable=False),
        sa.Column("strategy_version", sa.String(64), nullable=False),
        sa.Column("symbol", sa.String(64), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("signal_type", sa.String(32), nullable=False),
        sa.Column("value", NUMERIC, nullable=False),
        sa.Column("reason", sa.String(1024), nullable=False),
        sa.PrimaryKeyConstraint("signal_id"),
    )
    op.create_index("ix_signals_strategy_id", "signals", ["strategy_id"])
    op.create_index("ix_signals_symbol", "signals", ["symbol"])
    op.create_index("ix_signals_timestamp", "signals", ["timestamp"])

    op.create_table(
        "order_intents",
        sa.Column("order_intent_id", sa.Uuid(), nullable=False),
        sa.Column("strategy_id", sa.String(128), nullable=False),
        sa.Column("symbol", sa.String(64), nullable=False),
        sa.Column("side", sa.String(16), nullable=False),
        sa.Column("order_type", sa.String(16), nullable=False),
        sa.Column("intent_type", sa.String(32), nullable=False),
        sa.Column("quantity", NUMERIC, nullable=True),
        sa.Column("target_quantity", NUMERIC, nullable=True),
        sa.Column("target_percent", NUMERIC, nullable=True),
        sa.Column("limit_price", NUMERIC, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "quantity IS NULL OR quantity > 0", name="ck_intent_quantity"
        ),
        sa.CheckConstraint(
            "target_quantity IS NULL OR target_quantity >= 0",
            name="ck_intent_target_quantity",
        ),
        sa.CheckConstraint(
            "target_percent IS NULL OR (target_percent >= 0 AND target_percent <= 1)",
            name="ck_intent_target_percent",
        ),
        sa.CheckConstraint(
            "limit_price IS NULL OR limit_price > 0",
            name="ck_intent_limit_price",
        ),
        sa.CheckConstraint(
            "(intent_type = 'quantity' AND quantity IS NOT NULL "
            "AND target_quantity IS NULL AND target_percent IS NULL) OR "
            "(intent_type = 'target_position' AND quantity IS NULL "
            "AND target_quantity IS NOT NULL AND target_percent IS NULL) OR "
            "(intent_type = 'target_percent' AND quantity IS NULL "
            "AND target_quantity IS NULL AND target_percent IS NOT NULL)",
            name="ck_intent_matching_value",
        ),
        sa.CheckConstraint(
            "order_type <> 'limit' OR limit_price IS NOT NULL",
            name="ck_intent_limit_requires_price",
        ),
        sa.PrimaryKeyConstraint("order_intent_id"),
    )
    op.create_index(
        "ix_order_intents_strategy_id", "order_intents", ["strategy_id"]
    )
    op.create_index("ix_order_intents_symbol", "order_intents", ["symbol"])

    op.create_table(
        "positions",
        sa.Column("position_id", sa.Uuid(), nullable=False),
        sa.Column("portfolio_id", sa.Uuid(), nullable=False),
        sa.Column("symbol", sa.String(64), nullable=False),
        sa.Column("position_side", sa.String(16), nullable=False),
        sa.Column("quantity", NUMERIC, nullable=False),
        sa.Column("average_price", NUMERIC, nullable=False),
        sa.Column("market_price", NUMERIC, nullable=False),
        sa.Column("unrealized_pnl", NUMERIC, nullable=False),
        sa.Column("realized_pnl", NUMERIC, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "average_price >= 0", name="ck_positions_average_price"
        ),
        sa.CheckConstraint("market_price >= 0", name="ck_positions_market_price"),
        sa.CheckConstraint(
            "(position_side <> 'long' OR quantity >= 0) AND "
            "(position_side <> 'short' OR quantity <= 0)",
            name="ck_positions_quantity_side",
        ),
        sa.PrimaryKeyConstraint("position_id"),
        sa.UniqueConstraint(
            "portfolio_id",
            "symbol",
            "position_side",
            name="uq_positions_portfolio_symbol_side",
        ),
    )
    op.create_index("ix_positions_portfolio_id", "positions", ["portfolio_id"])

    op.create_table(
        "portfolio_snapshots",
        sa.Column("portfolio_snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("portfolio_id", sa.Uuid(), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("cash", NUMERIC, nullable=False),
        sa.Column("market_value", NUMERIC, nullable=False),
        sa.Column("total_equity", NUMERIC, nullable=False),
        sa.Column("unrealized_pnl", NUMERIC, nullable=False),
        sa.Column("realized_pnl", NUMERIC, nullable=False),
        sa.PrimaryKeyConstraint("portfolio_snapshot_id"),
    )
    op.create_index(
        "ix_portfolio_snapshots_portfolio_timestamp",
        "portfolio_snapshots",
        ["portfolio_id", "timestamp"],
    )

    op.create_table(
        "risk_decisions",
        sa.Column("risk_decision_id", sa.Uuid(), nullable=False),
        sa.Column("order_intent_id", sa.Uuid(), nullable=False),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.String(1024), nullable=False),
        sa.Column("modified_quantity", NUMERIC, nullable=True),
        sa.Column("modified_target_quantity", NUMERIC, nullable=True),
        sa.Column("modified_target_percent", NUMERIC, nullable=True),
        sa.Column("modified_limit_price", NUMERIC, nullable=True),
        sa.CheckConstraint(
            "modified_quantity IS NULL OR modified_quantity > 0",
            name="ck_risk_modified_quantity",
        ),
        sa.CheckConstraint(
            "modified_target_quantity IS NULL OR modified_target_quantity >= 0",
            name="ck_risk_modified_target_quantity",
        ),
        sa.CheckConstraint(
            "modified_target_percent IS NULL OR "
            "(modified_target_percent >= 0 AND modified_target_percent <= 1)",
            name="ck_risk_modified_target_percent",
        ),
        sa.CheckConstraint(
            "modified_limit_price IS NULL OR modified_limit_price > 0",
            name="ck_risk_modified_limit_price",
        ),
        sa.ForeignKeyConstraint(
            ["order_intent_id"],
            ["order_intents.order_intent_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("risk_decision_id"),
    )
    op.create_index(
        "ix_risk_decisions_order_intent_id",
        "risk_decisions",
        ["order_intent_id"],
    )

    op.create_table(
        "orders",
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("order_intent_id", sa.Uuid(), nullable=False),
        sa.Column("strategy_id", sa.String(128), nullable=False),
        sa.Column("symbol", sa.String(64), nullable=False),
        sa.Column("side", sa.String(16), nullable=False),
        sa.Column("order_type", sa.String(16), nullable=False),
        sa.Column("quantity", NUMERIC, nullable=False),
        sa.Column("filled_quantity", NUMERIC, nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("limit_price", NUMERIC, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("quantity > 0", name="ck_orders_quantity_positive"),
        sa.CheckConstraint(
            "filled_quantity >= 0", name="ck_orders_filled_nonnegative"
        ),
        sa.CheckConstraint(
            "filled_quantity <= quantity", name="ck_orders_filled_not_over_quantity"
        ),
        sa.CheckConstraint(
            "limit_price IS NULL OR limit_price > 0",
            name="ck_orders_limit_price",
        ),
        sa.CheckConstraint(
            "order_type <> 'limit' OR limit_price IS NOT NULL",
            name="ck_orders_limit_requires_price",
        ),
        sa.ForeignKeyConstraint(
            ["order_intent_id"],
            ["order_intents.order_intent_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("order_id"),
    )
    op.create_index("ix_orders_strategy_id", "orders", ["strategy_id"])
    op.create_index("ix_orders_symbol", "orders", ["symbol"])
    op.create_index("ix_orders_status", "orders", ["status"])
    op.create_index("ix_orders_created_at", "orders", ["created_at"])

    op.create_table(
        "trades",
        sa.Column("trade_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("strategy_id", sa.String(128), nullable=True),
        sa.Column("symbol", sa.String(64), nullable=False),
        sa.Column("side", sa.String(16), nullable=False),
        sa.Column("quantity", NUMERIC, nullable=False),
        sa.Column("price", NUMERIC, nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("commission", NUMERIC, nullable=False),
        sa.CheckConstraint("quantity > 0", name="ck_trades_quantity_positive"),
        sa.CheckConstraint("price > 0", name="ck_trades_price_positive"),
        sa.CheckConstraint(
            "commission >= 0", name="ck_trades_commission_nonnegative"
        ),
        sa.ForeignKeyConstraint(
            ["order_id"], ["orders.order_id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("trade_id"),
    )
    op.create_index("ix_trades_order_id", "trades", ["order_id"])
    op.create_index("ix_trades_symbol", "trades", ["symbol"])
    op.create_index("ix_trades_timestamp", "trades", ["timestamp"])


def downgrade() -> None:
    """Drop only M0-08 tables in reverse dependency order."""
    op.drop_table("trades")
    op.drop_table("orders")
    op.drop_table("risk_decisions")
    op.drop_table("portfolio_snapshots")
    op.drop_table("positions")
    op.drop_table("order_intents")
    op.drop_table("signals")
    op.drop_table("instruments")
