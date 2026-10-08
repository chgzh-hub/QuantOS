"""M6-04 non-secret operational configuration and validation evidence."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from quantos.db.base import Base


class DualMarketOperationalConfigurationORM(Base):
    __tablename__ = "dual_market_operational_configurations"
    configuration_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    configuration_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    state: Mapped[str] = mapped_column(String(64), nullable=False)
    allowlist_hash: Mapped[str] = mapped_column(
        ForeignKey("paper_instrument_allowlists.allowlist_hash", ondelete="RESTRICT"),
        nullable=False,
    )
    payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    __table_args__ = (
        UniqueConstraint(
            "configuration_id", "version", name="uq_dual_market_configuration_version"
        ),
    )


class OperationalProviderValidationAuditORM(Base):
    __tablename__ = "operational_provider_validation_audits"
    audit_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    configuration_hash: Mapped[str] = mapped_column(
        ForeignKey(
            "dual_market_operational_configurations.configuration_hash",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    outcome: Mapped[str] = mapped_column(String(64), nullable=False)
    evidence_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
