"""Deterministic application-service registration and lifecycle management."""

from enum import StrEnum

import structlog

from quantos.services.base import ApplicationService
from quantos.services.exceptions import (
    ServiceError,
    ServiceShutdownError,
    ServiceStartupError,
)

logger = structlog.get_logger(__name__)


class ServiceManagerState(StrEnum):
    """Small observable state set without a business state machine."""

    CREATED = "created"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"
    FAILED = "failed"


def _service_name(service: ApplicationService) -> str:
    """Return a stable class name without inspecting service state."""
    return type(service).__qualname__


class ServiceManager:
    """Start registered services in order and stop them in reverse order."""

    def __init__(self) -> None:
        self._services: list[ApplicationService] = []
        self._started_services: list[ApplicationService] = []
        self._state = ServiceManagerState.CREATED

    @property
    def count(self) -> int:
        """Return the number of registered service instances."""
        return len(self._services)

    @property
    def state(self) -> ServiceManagerState:
        """Return the manager's current lifecycle state."""
        return self._state

    def register(self, service: ApplicationService) -> bool:
        """Register one service instance once."""
        if self._state in {
            ServiceManagerState.STARTING,
            ServiceManagerState.RUNNING,
            ServiceManagerState.STOPPING,
        }:
            raise ServiceError("Services cannot be registered while manager is active.")
        if any(existing is service for existing in self._services):
            return False
        self._services.append(service)
        return True

    async def start_all(self) -> None:
        """Start in registration order and roll back on the first failure."""
        if self._state is ServiceManagerState.RUNNING:
            return
        if self._state is ServiceManagerState.FAILED:
            raise ServiceError("A failed ServiceManager cannot be restarted.")

        self._state = ServiceManagerState.STARTING
        self._started_services.clear()
        for service in self._services:
            try:
                await service.start()
            except Exception as error:
                failed_name = _service_name(service)
                logger.error(
                    "service_start_failed",
                    service=failed_name,
                    error_type=type(error).__name__,
                )
                rollback_failures = await self._stop_started_services()
                self._state = ServiceManagerState.FAILED
                raise ServiceStartupError(
                    failed_name,
                    tuple(_service_name(item) for item in rollback_failures),
                ) from error
            self._started_services.append(service)
        self._state = ServiceManagerState.RUNNING

    async def stop_all(self) -> None:
        """Attempt every started service in reverse order, then report failures."""
        if not self._started_services:
            if self._state is not ServiceManagerState.FAILED:
                self._state = ServiceManagerState.STOPPED
            return

        self._state = ServiceManagerState.STOPPING
        failures = await self._stop_started_services()
        if failures:
            self._state = ServiceManagerState.FAILED
            raise ServiceShutdownError(
                tuple(_service_name(service) for service in failures)
            )
        self._state = ServiceManagerState.STOPPED

    async def _stop_started_services(self) -> list[ApplicationService]:
        """Stop all currently started services and retain only failures."""
        failures: list[ApplicationService] = []
        for service in reversed(self._started_services):
            try:
                await service.stop()
            except Exception as error:
                logger.error(
                    "service_stop_failed",
                    service=_service_name(service),
                    error_type=type(error).__name__,
                )
                failures.append(service)

        self._started_services = [
            service
            for service in self._started_services
            if any(service is failed for failed in failures)
        ]
        return failures
