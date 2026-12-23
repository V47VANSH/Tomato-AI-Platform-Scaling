import asyncio
import logging
import uuid
from collections.abc import Coroutine
from typing import cast

import pytest
from control_plane.services.announcer import Announcer
from control_plane.services.gateway_settings import GatewaySettings, Snapshot


def run(work: Coroutine[None, None, None]) -> None:
    """Run it without asyncio's loop, which opens a connection to itself. Nothing here really waits."""
    with pytest.raises(StopIteration):
        work.send(None)


class World:
    """The settings, Redis and the clock, all pretended."""

    def __init__(self) -> None:
        self.version = uuid.uuid4()
        self.published: list[uuid.UUID] = []
        self.database_error: Exception | None = None
        self.redis_error: Exception | None = None
        self.now = 1000.0
        self.announcer = Announcer(cast(GatewaySettings, self), self, lambda: self.now)

    async def read_version(self) -> uuid.UUID:
        if self.database_error:
            raise self.database_error
        return uuid.UUID(str(self.version))  # equal, but never the same object, as from a real database

    async def get_newest(self) -> Snapshot:
        return Snapshot(self.version, b"{}")

    async def publish(self, snapshot: Snapshot) -> None:
        if self.redis_error:
            raise self.redis_error
        self.published.append(snapshot.version)

    def look(self, times: int = 1) -> None:
        for _ in range(times):
            run(self.announcer.look())


@pytest.fixture
def world() -> World:
    return World()


def test_each_version_is_announced_once(world: World, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    first = world.version
    world.look(times=3)
    world.version = uuid.uuid4()
    world.look(times=3)

    assert world.published == [first, world.version]
    assert caplog.records == []  # nothing was wrong, so nothing is said


def test_after_a_minute_the_copy_is_put_there_again(world: World) -> None:
    """Redis may have lost it. Nobody would notice before the day it is needed."""
    world.look()
    world.now += 59.9
    world.look()
    assert len(world.published) == 1

    world.now += 0.1
    world.look(times=2)
    assert len(world.published) == 2

    world.now += 59.9
    world.look()
    assert len(world.published) == 2

    world.now += 300  # the computer slept, or Redis was away
    world.look()
    assert len(world.published) == 3


@pytest.mark.parametrize("broken", ["database_error", "redis_error"])
def test_a_failure_is_logged_once_and_made_up_for(world: World, broken: str, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    setattr(world, broken, ConnectionError("no connection"))
    world.look(times=3)
    assert world.published == []
    assert [record.levelname for record in caplog.records] == ["WARNING"]
    assert "no connection" in caplog.records[0].__dict__["reason"]

    setattr(world, broken, None)
    world.look(times=2)
    assert world.published == [world.version]
    assert [record.levelname for record in caplog.records] == ["WARNING", "INFO"]

    setattr(world, broken, ConnectionError("no connection"))
    world.now += 60
    world.look()
    assert [record.levelname for record in caplog.records] == ["WARNING", "INFO", "WARNING"]


def test_it_looks_until_it_is_stopped(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    pauses: list[float] = []

    async def pretend_sleep(seconds: float) -> None:
        pauses.append(seconds)
        world.version = uuid.uuid4()
        if len(pauses) == 3:
            raise asyncio.CancelledError  # what a task gets when somebody stops it

    monkeypatch.setattr(asyncio, "sleep", pretend_sleep)

    with pytest.raises(asyncio.CancelledError):
        run(world.announcer.run())

    assert len(world.published) == 3
    assert 0 < min(pauses) <= max(pauses) <= 1  # so a revoked key stops working soon
