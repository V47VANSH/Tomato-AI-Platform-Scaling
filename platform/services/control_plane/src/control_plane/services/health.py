"""Is every part of the platform there, and how full is it? For the Platform team.

Whoever is away is an answer here and not an error. So each question has its own short time and its own "no".
"""

import asyncio
import time
from collections.abc import Mapping
from datetime import datetime
from typing import Any

import httpx2
from pydantic import BaseModel
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

LONGEST_WAIT_SECONDS = 3

# The lines of gateway/internal/records/streams.go and gateway/internal/ingester/mover.go.
USAGE_LINE, REFUSED_LINE = "tomato:stream:usage", "tomato:stream:refused"


class PartHealth(BaseModel):
    name: str  # as in the settings: "gateway-1"
    is_well: bool
    answered_ms: int | None  # None: it did not answer


class DatabaseHealth(BaseModel):
    is_well: bool
    size_bytes: int | None = None


class RedisHealth(BaseModel):
    is_well: bool
    used_bytes: int | None = None
    most_bytes: int | None = None  # None: as much as there is
    usage_waiting: int | None = None  # records that are not in the ledger yet
    records_refused: int | None = None  # put aside, because the database will never accept them


class Health(BaseModel):
    parts: list[PartHealth]
    settings_database: DatabaseHealth
    traces_database: DatabaseHealth
    redis: RedisHealth
    newest_trace_at: datetime | None


class HealthCheck:
    def __init__(
        self,
        http: httpx2.AsyncClient,
        redis: Redis,
        settings: AsyncEngine,
        traces: AsyncEngine,
        parts: Mapping[str, str],
    ) -> None:
        """parts: the name of each program, and the address where it says that it is ready."""
        self._http = http
        self._redis = redis
        self._settings = settings
        self._traces = traces
        self._parts = parts

    async def look(self) -> Health:
        parts, settings, traces, redis, newest = await asyncio.gather(
            asyncio.gather(*(self._ask(name, address) for name, address in self._parts.items())),
            measure(self._settings),
            measure(self._traces),
            self._ask_redis(),
            self._find_newest_trace(),
        )
        return Health(
            parts=parts, settings_database=settings, traces_database=traces, redis=redis, newest_trace_at=newest
        )

    async def _ask(self, name: str, address: str) -> PartHealth:
        begun = time.monotonic()
        try:
            answer = await self._http.get(address, timeout=LONGEST_WAIT_SECONDS)
        except httpx2.HTTPError:
            return PartHealth(name=name, is_well=False, answered_ms=None)
        return PartHealth(
            name=name, is_well=answer.status_code == 200, answered_ms=round((time.monotonic() - begun) * 1000)
        )

    async def _ask_redis(self) -> RedisHealth:
        try:
            memory: Any = await self._redis.info("memory")
            return RedisHealth(
                is_well=True,
                used_bytes=memory["used_memory"],
                most_bytes=memory["maxmemory"] or None,
                usage_waiting=await self._redis.xlen(USAGE_LINE),
                records_refused=await self._redis.xlen(REFUSED_LINE),
            )
        except (RedisError, OSError):
            return RedisHealth(is_well=False)

    async def _find_newest_trace(self) -> datetime | None:
        newest = await ask_database(self._traces, "SELECT max(started_at) FROM telemetry.traces")
        return newest if isinstance(newest, datetime) else None


async def measure(database: AsyncEngine) -> DatabaseHealth:
    size = await ask_database(database, "SELECT pg_database_size(current_database())")
    return DatabaseHealth(is_well=isinstance(size, int), size_bytes=size if isinstance(size, int) else None)


async def ask_database(database: AsyncEngine, question: str) -> object:
    try:
        async with asyncio.timeout(LONGEST_WAIT_SECONDS), database.connect() as connection:
            found: object = (await connection.execute(text(question))).scalar_one()
            return found
    except (SQLAlchemyError, OSError, TimeoutError):
        return None
