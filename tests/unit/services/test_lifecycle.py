"""Tests for deterministic ServiceManager lifecycle behavior."""

import asyncio

import pytest

from quantos.services import (
    ApplicationService,
    ServiceManager,
    ServiceManagerState,
    ServiceShutdownError,
    ServiceStartupError,
)


class FakeService(ApplicationService):
    """Small controllable service used only by lifecycle tests."""

    def __init__(
        self,
        name: str,
        events: list[str],
        *,
        fail_start: bool = False,
        fail_stop: bool = False,
    ) -> None:
        self.name = name
        self.events = events
        self.fail_start = fail_start
        self.fail_stop = fail_stop

    async def start(self) -> None:
        self.events.append(f"start:{self.name}")
        if self.fail_start:
            raise RuntimeError("start failure")

    async def stop(self) -> None:
        self.events.append(f"stop:{self.name}")
        if self.fail_stop:
            raise RuntimeError("stop failure")


def test_register_counts_each_service_instance_once() -> None:
    manager = ServiceManager()
    service = FakeService("one", [])

    assert manager.register(service)
    assert not manager.register(service)
    assert manager.count == 1


def test_start_and_stop_use_forward_then_reverse_order() -> None:
    async def scenario() -> None:
        events: list[str] = []
        manager = ServiceManager()
        manager.register(FakeService("one", events))
        manager.register(FakeService("two", events))
        manager.register(FakeService("three", events))

        await manager.start_all()
        await manager.stop_all()

        assert events == [
            "start:one",
            "start:two",
            "start:three",
            "stop:three",
            "stop:two",
            "stop:one",
        ]
        assert str(manager.state) == ServiceManagerState.STOPPED.value

    asyncio.run(scenario())


def test_empty_manager_start_and_repeated_stop_are_stable() -> None:
    async def scenario() -> None:
        manager = ServiceManager()

        await manager.start_all()
        await manager.start_all()
        assert manager.state is ServiceManagerState.RUNNING
        await manager.stop_all()
        await manager.stop_all()

        assert str(manager.state) == ServiceManagerState.STOPPED.value

    asyncio.run(scenario())


def test_started_manager_does_not_start_services_twice() -> None:
    async def scenario() -> None:
        events: list[str] = []
        manager = ServiceManager()
        manager.register(FakeService("one", events))

        await manager.start_all()
        await manager.start_all()

        assert events == ["start:one"]
        await manager.stop_all()

    asyncio.run(scenario())


def test_start_failure_stops_prior_services_and_skips_later_services() -> None:
    async def scenario() -> None:
        events: list[str] = []
        manager = ServiceManager()
        manager.register(FakeService("one", events))
        manager.register(FakeService("two", events, fail_start=True))
        manager.register(FakeService("three", events))

        with pytest.raises(ServiceStartupError) as captured:
            await manager.start_all()

        assert isinstance(captured.value.__cause__, RuntimeError)
        assert events == ["start:one", "start:two", "stop:one"]
        assert manager.state is ServiceManagerState.FAILED

    asyncio.run(scenario())


def test_stop_failure_still_attempts_every_started_service() -> None:
    async def scenario() -> None:
        events: list[str] = []
        manager = ServiceManager()
        manager.register(FakeService("one", events))
        manager.register(FakeService("two", events, fail_stop=True))
        manager.register(FakeService("three", events))
        await manager.start_all()

        with pytest.raises(ServiceShutdownError) as captured:
            await manager.stop_all()

        assert captured.value.failed_services == ("FakeService",)
        assert events[-3:] == ["stop:three", "stop:two", "stop:one"]
        assert manager.state is ServiceManagerState.FAILED

    asyncio.run(scenario())


def test_two_managers_do_not_share_registration_or_state() -> None:
    first = ServiceManager()
    second = ServiceManager()
    first.register(FakeService("one", []))

    assert first.count == 1
    assert second.count == 0
    assert first.state is ServiceManagerState.CREATED
    assert second.state is ServiceManagerState.CREATED
