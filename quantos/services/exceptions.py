"""Exceptions raised by application-service lifecycle management."""

from quantos.core.exceptions import QuantOSError


class ServiceError(QuantOSError):
    """Base exception for application-service lifecycle failures."""


class ServiceStartupError(ServiceError):
    """Report startup failure and any rollback failures without error details."""

    def __init__(
        self,
        service_name: str,
        rollback_failed_services: tuple[str, ...] = (),
    ) -> None:
        self.service_name = service_name
        self.rollback_failed_services = rollback_failed_services
        message = f"Service {service_name!r} failed to start."
        if rollback_failed_services:
            failure_count = len(rollback_failed_services)
            message += f" {failure_count} rollback stop operation(s) failed."
        super().__init__(message)


class ServiceShutdownError(ServiceError):
    """Aggregate failed stop operations after every service was attempted."""

    def __init__(self, failed_services: tuple[str, ...]) -> None:
        self.failed_services = failed_services
        super().__init__(
            f"{len(failed_services)} service stop operation(s) failed."
        )
