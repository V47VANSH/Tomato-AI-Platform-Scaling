"""The settings of a team's cache, how many answers are in it, and how often it had one."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

READ_POLICY = """
SELECT enabled, similarity_threshold::float AS similarity_threshold, ttl_seconds
FROM control.cache_policies WHERE team_id = :team_id
"""

SAVE_POLICY = """
INSERT INTO control.cache_policies (team_id, enabled, similarity_threshold, ttl_seconds)
VALUES (:team_id, :enabled, :similarity_threshold, :ttl_seconds)
ON CONFLICT (team_id) DO UPDATE SET enabled = excluded.enabled,
  similarity_threshold = excluded.similarity_threshold, ttl_seconds = excluded.ttl_seconds
"""

COUNT_ENTRIES = "SELECT count(*) FROM cache.entries WHERE team_id = :team_id"
FORGET_ENTRIES = "DELETE FROM cache.entries WHERE team_id = :team_id"

COUNT_RESULTS = """
SELECT count(*) FILTER (WHERE cache_result = 'exact_hit') AS same_words,
  count(*) FILTER (WHERE cache_result = 'semantic_hit') AS other_words,
  count(*) FILTER (WHERE cache_result = 'miss') AS misses,
  count(*) FILTER (WHERE cache_result = 'bypass') AS not_asked
FROM telemetry.traces WHERE team_id = :team_id AND started_at >= :begin AND kind = 'live'
"""


@dataclass(frozen=True)
class CachePolicy:
    """As it is for a team that has never changed anything."""

    enabled: bool = False
    similarity_threshold: float = 0.90  # how alike two questions must be before anything else is looked at
    ttl_seconds: int = 3600


@dataclass(frozen=True)
class CacheResults:
    """Of the requests of some time."""

    same_words: int  # the answer was there, and the question had the same words, or only polite ones besides
    other_words: int  # it was there, and our small model said that both questions ask the same
    misses: int
    not_asked: int  # requests that must not get such an answer, or whose caller wanted none


async def read_policy(connection: AsyncConnection, team_id: UUID) -> CachePolicy:
    row = (await connection.execute(text(READ_POLICY), {"team_id": team_id})).mappings().one_or_none()
    return CachePolicy() if row is None else CachePolicy(**row)


async def save_policy(connection: AsyncConnection, team_id: UUID, policy: CachePolicy) -> None:
    values = {
        "team_id": team_id,
        "enabled": policy.enabled,
        "similarity_threshold": policy.similarity_threshold,
        "ttl_seconds": policy.ttl_seconds,
    }
    await connection.execute(text(SAVE_POLICY), values)


async def count_entries(connection: AsyncConnection, team_id: UUID) -> int:
    count: int = (await connection.execute(text(COUNT_ENTRIES), {"team_id": team_id})).scalar_one()
    return count


async def forget_entries(connection: AsyncConnection, team_id: UUID) -> int:
    """How many there were."""
    return (await connection.execute(text(FORGET_ENTRIES), {"team_id": team_id})).rowcount


async def count_results(traces: AsyncConnection, team_id: UUID, begin: datetime) -> CacheResults:
    row = (await traces.execute(text(COUNT_RESULTS), {"team_id": team_id, "begin": begin})).mappings().one()
    return CacheResults(**row)
