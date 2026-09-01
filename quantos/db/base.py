"""Declarative SQLAlchemy base without business models."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Base class reserved for future, explicitly approved models."""
