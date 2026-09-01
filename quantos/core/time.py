"""Timezone helpers shared by QuantOS domain models."""

from datetime import datetime, timezone


def utc_now() -> datetime:
    """Return the current time as a timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def is_timezone_aware(value: datetime) -> bool:
    """Return whether a datetime has a usable UTC offset."""
    return value.tzinfo is not None and value.utcoffset() is not None


def require_timezone_aware(value: datetime) -> datetime:
    """Reject naive datetimes and normalize valid values to UTC."""
    if not is_timezone_aware(value):
        raise ValueError("datetime must include timezone information")
    return value.astimezone(timezone.utc)
