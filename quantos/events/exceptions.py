"""Exceptions raised by the in-process event infrastructure."""

from quantos.core.enums import EventType
from quantos.core.exceptions import QuantOSError


class EventBusError(QuantOSError):
    """Base exception for EventBus failures."""


class EventHandlerError(EventBusError):
    """Report a failed handler without exposing its Event payload."""

    def __init__(self, event_type: EventType, handler_name: str) -> None:
        self.event_type = event_type
        self.handler_name = handler_name
        super().__init__(
            f"Handler {handler_name!r} failed for event type {event_type.value!r}."
        )
