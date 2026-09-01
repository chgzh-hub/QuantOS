"""Deterministic single-process asynchronous EventBus."""

import structlog

from quantos.core.enums import EventType
from quantos.core.events import Event
from quantos.events.exceptions import EventHandlerError
from quantos.events.handlers import EventHandler

logger = structlog.get_logger(__name__)


def _handler_name(handler: EventHandler) -> str:
    """Return a useful callable name without inspecting handler state."""
    qualified_name = getattr(handler, "__qualname__", None)
    if isinstance(qualified_name, str):
        return qualified_name
    return type(handler).__qualname__


class EventBus:
    """Dispatch immutable Events to handlers in subscription order."""

    def __init__(self) -> None:
        self._subscribers: dict[EventType, list[EventHandler]] = {}

    def subscribe(self, event_type: EventType, handler: EventHandler) -> bool:
        """Subscribe once, returning whether the handler was newly added."""
        handlers = self._subscribers.setdefault(event_type, [])
        if handler in handlers:
            return False
        handlers.append(handler)
        return True

    def unsubscribe(self, event_type: EventType, handler: EventHandler) -> bool:
        """Remove one handler, returning False when it was not subscribed."""
        handlers = self._subscribers.get(event_type)
        if handlers is None:
            return False
        for index, existing in enumerate(handlers):
            if existing == handler:
                del handlers[index]
                if not handlers:
                    del self._subscribers[event_type]
                return True
        return False

    async def publish(self, event: Event) -> None:
        """Await matching handlers sequentially and fail on the first error."""
        handlers = tuple(self._subscribers.get(event.event_type, ()))
        for handler in handlers:
            try:
                await handler(event)
            except Exception as error:
                handler_name = _handler_name(handler)
                logger.error(
                    "event_handler_failed",
                    event_type=event.event_type.value,
                    handler=handler_name,
                    error_type=type(error).__name__,
                )
                raise EventHandlerError(event.event_type, handler_name) from error

    def clear(self) -> None:
        """Remove every subscription from this EventBus instance."""
        self._subscribers.clear()

    def subscriber_count(self, event_type: EventType) -> int:
        """Return the number of handlers for one event type."""
        return len(self._subscribers.get(event_type, ()))
