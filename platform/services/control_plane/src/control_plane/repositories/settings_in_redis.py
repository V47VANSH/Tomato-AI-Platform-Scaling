"""The copy of the settings in Redis, and the message that there are new ones. The gateway reads both."""

from redis.asyncio import Redis

from control_plane.domain.sealing import seal
from control_plane.services.gateway_settings import Snapshot

COPY = "tomato:settings"
CHANGED = "tomato:settings:changed"


def connect_redis(address: str) -> Redis:
    # Redis is near and quick. If it does not answer within two seconds, it will not.
    return Redis.from_url(address, socket_timeout=2, socket_connect_timeout=2)


class SettingsInRedis:
    def __init__(self, redis: Redis, encryption_key: bytes) -> None:
        self._redis = redis
        self._key = encryption_key

    async def publish(self, snapshot: Snapshot) -> None:
        """Store the copy first and then tell the gateways, both or neither."""
        async with self._redis.pipeline(transaction=True) as steps:
            steps.set(COPY, seal(self._key, snapshot.document))
            steps.publish(CHANGED, str(snapshot.version))
            await steps.execute()
