"""M6-03 mapping and QMT gateway authority persistence; never credentials."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from quantos.db.base import Base


class ProviderInstrumentMappingORM(Base):
    __tablename__ = "provider_instrument_mappings"
    mapping_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    mapping_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    provider_symbol: Mapped[str] = mapped_column(String(128), nullable=False)
    instrument_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    status: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    __table_args__ = (
        UniqueConstraint("mapping_id", "version", name="uq_provider_mapping_version"),
        UniqueConstraint(
            "provider", "provider_symbol", "version", name="uq_provider_symbol_version"
        ),
        UniqueConstraint(
            "instrument_id",
            "provider",
            "version",
            name="uq_instrument_provider_version",
        ),
    )


class PaperGatewayIdentityORM(Base):
    __tablename__ = "paper_gateway_identities"
    gateway_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    gateway_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    boot_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    __table_args__ = (
        UniqueConstraint("gateway_id", "boot_id", name="uq_gateway_boot_identity"),
    )


class PaperGatewayAuditORM(Base):
    __tablename__ = "paper_gateway_audits"
    audit_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    gateway_hash: Mapped[str] = mapped_column(
        ForeignKey("paper_gateway_identities.gateway_hash", ondelete="RESTRICT"),
        nullable=False,
    )
    record_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
