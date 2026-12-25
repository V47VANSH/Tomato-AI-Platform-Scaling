"""The line in Redis in which the gateways put alerts (gateway/internal/records/alert.go)."""

from typing import Any

from redis.asyncio import Redis

LINE = "tomato:alerts"
AT_ONCE = 100


class AlertsInRedis:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def read(self) -> list[tuple[str, dict[str, str]]]:
        """The oldest ones, with their ids. They stay until somebody removes them."""
        entries: Any = await self._redis.xrange(LINE, count=AT_ONCE)
        return [(entry_id.decode(), read_words(fields)) for entry_id, fields in entries]

    async def remove(self, ids: list[str]) -> None:
        await self._redis.xdel(LINE, *ids)


def read_words(fields: dict[bytes, bytes]) -> dict[str, str]:
    return {name.decode(): value.decode() for name, value in fields.items()}
