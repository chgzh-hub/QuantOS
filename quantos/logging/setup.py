"""Central structlog configuration for QuantOS applications."""

import logging
import sys

import structlog
from structlog.typing import EventDict, Processor, WrappedLogger

from quantos.core.exceptions import ConfigurationError

_SENSITIVE_KEY_PARTS = ("password", "token", "secret", "api_key", "private_key")


def _redact_sensitive_fields(
    _logger: WrappedLogger, _method_name: str, event_dict: EventDict
) -> EventDict:
    """Redact common sensitive fields before rendering a log event."""
    for key in tuple(event_dict):
        normalized_key = str(key).lower()
        if any(part in normalized_key for part in _SENSITIVE_KEY_PARTS):
            event_dict[key] = "[REDACTED]"
    return event_dict


def configure_logging(log_level: str, *, json_output: bool = False) -> None:
    """Configure readable development logs or JSON production logs."""
    normalized_level = log_level.upper()
    level = getattr(logging, normalized_level, None)
    if not isinstance(level, int):
        raise ConfigurationError("Invalid logging level.")

    renderer: Processor
    if json_output:
        renderer = structlog.processors.JSONRenderer()
    else:
        renderer = structlog.dev.ConsoleRenderer(colors=False)

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            _redact_sensitive_fields,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stderr),
        cache_logger_on_first_use=True,
    )
