"""The cache of a team: answers that are kept for the next one who asks the same (docs/decisions/0009 and 0064)."""

from dataclasses import asdict
from datetime import UTC, datetime, timedelta

from pydantic import BaseModel

from control_plane.repositories import cache as rows
from control_plane.repositories.cache import CachePolicy, CacheResults
from control_plane.repositories.kept import read_days
from control_plane.services.reports import open_traces
from control_plane.services.visit import Visit

COUNTED_DAYS = 7


class Cache(BaseModel):
    policy: CachePolicy
    text_days: int  # answers are never kept longer than texts. 0: this team keeps no texts, and so has no cache
    entries: int
    last_days: CacheResults


async def show(visit: Visit) -> Cache:
    async with open_traces(visit) as traces:
        begin = datetime.now(UTC) - timedelta(days=COUNTED_DAYS)
        results = await rows.count_results(traces, visit.team_id, begin)
    return Cache(
        policy=await rows.read_policy(visit.connection, visit.team_id),
        text_days=await read_days(visit.connection, visit.team_id),
        entries=await rows.count_entries(visit.connection, visit.team_id),
        last_days=results,
    )


async def change(visit: Visit, policy: CachePolicy) -> None:
    before = await rows.read_policy(visit.connection, visit.team_id)
    if policy == before:
        return
    await rows.save_policy(visit.connection, visit.team_id, policy)
    await visit.record("team.cache_changed", "teams", visit.team_id, before=asdict(before), after=asdict(policy))


async def empty(visit: Visit) -> None:
    """For the moment when answers have become wrong, such as after a new price list."""
    gone = await rows.forget_entries(visit.connection, visit.team_id)
    await visit.record("team.cache_emptied", "teams", visit.team_id, before={"entries": gone})
