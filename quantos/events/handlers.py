"""Static types for asynchronous Event handlers."""

from collections.abc import Awaitable, Callable
from typing import TypeAlias

from quantos.core.events import Event

EventHandler: TypeAlias = Callable[[Event], Awaitable[None]]
