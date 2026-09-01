"""Base lifecycle interface for future application services."""

from abc import ABC, abstractmethod


class ApplicationService(ABC):
    """A replaceable service with an explicit asynchronous lifecycle."""

    @abstractmethod
    async def start(self) -> None:
        """Acquire resources and become ready."""

    @abstractmethod
    async def stop(self) -> None:
        """Release resources and stop safely."""
