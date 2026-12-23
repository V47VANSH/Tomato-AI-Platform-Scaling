"""From a change in the database to the message that gateways hear, with a real Postgres and a real Redis."""

import asyncio
import base64
import json
from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from control_plane.database.connection import connect
from control_plane.domain.sealing import FORMAT, NONCE_BYTES
from control_plane.repositories.settings_in_redis import CHANGED, COPY, SettingsInRedis, connect_redis
from control_plane.services.announcer import Announcer
from control_plane.services.gateway_settings import GatewaySettings
from control_plane.settings import Settings
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from redis.asyncio import Redis

from .teams import Team
from .throwaway_server import ENCRYPTION_KEY, Database, describe_environment

KEY = base64.b64decode(ENCRYPTION_KEY)


def open_copy(sealed: bytes) -> dict[str, Any]:
    begin = len(FORMAT) + NONCE_BYTES
    document: dict[str, Any] = json.loads(AESGCM(KEY).decrypt(sealed[len(FORMAT) : begin], sealed[begin:], FORMAT))
    return document


@pytest.fixture
def run(
    database: Database, redis_port: int, monkeypatch: pytest.MonkeyPatch
) -> Callable[[Callable[[Announcer, Redis], Awaitable[None]]], None]:
    """Run one test with an announcer and a connection to its Redis."""
    for name, value in describe_environment(database).items():
        monkeypatch.setenv(name, value)

    async def run_with_connections(test: Callable[[Announcer, Redis], Awaitable[None]]) -> None:
        connections, redis = connect(Settings()), connect_redis(f"redis://127.0.0.1:{redis_port}/0")
        try:
            await redis.flushdb()
            await test(Announcer(GatewaySettings(connections.snapshot), SettingsInRedis(redis, KEY)), redis)
        finally:
            await redis.aclose()
            await connections.close()

    return lambda test: asyncio.run(run_with_connections(test))


def test_a_revoked_key_is_announced_and_missing_in_the_copy(
    run: Callable[[Callable[[Announcer, Redis], Awaitable[None]]], None], database: Database, team_a: Team
) -> None:
    with database.transaction("control_platform") as platform:  # a team without a route is left out
        platform.execute("UPDATE control.teams SET default_route_id = %s WHERE id = %s", [team_a.route, team_a.id])

    async def test(announcer: Announcer, redis: Redis) -> None:
        async def read_copy() -> dict[str, Any]:
            sealed = await redis.get(COPY)
            assert isinstance(sealed, bytes)
            return open_copy(sealed)

        async with redis.pubsub(ignore_subscribe_messages=True) as listener:
            await listener.subscribe(CHANGED)
            await listener.get_message(timeout=1)  # the confirmation
            await announcer.look()
            before = await read_copy()
            first = await listener.get_message(timeout=5)

            with database.transaction("control_app", team_a.id) as app:
                app.execute("UPDATE control.api_keys SET revoked_at = now() WHERE id = %s", [team_a.key])
            await announcer.look()
            await announcer.look()  # nothing is new, so nothing is said
            after = await read_copy()
            second = await listener.get_message(timeout=5)
            third = await listener.get_message(timeout=0.2)

        assert first is not None
        assert second is not None
        assert third is None
        assert [first["data"].decode(), second["data"].decode()] == [before["version"], after["version"]]
        assert str(team_a.key) in {key["id"] for key in before["keys"]}
        assert str(team_a.key) not in {key["id"] for key in after["keys"]}

    run(test)


def test_a_redis_that_is_gone_does_not_stop_it(database: Database, monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in describe_environment(database).items():
        monkeypatch.setenv(name, value)

    async def test() -> None:
        connections, redis = connect(Settings()), connect_redis("redis://127.0.0.1:1/0")
        announcer = Announcer(GatewaySettings(connections.snapshot), SettingsInRedis(redis, KEY))
        await announcer.look()
        await announcer.look()
        await redis.aclose()
        await connections.close()

    asyncio.run(test())
