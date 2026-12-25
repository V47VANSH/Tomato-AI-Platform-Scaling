"""Read the audit log, and check that nobody changed it. Writing to it is in audit.py."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

ENTRIES_ON_A_PAGE = 50


class Entry(BaseModel):
    """Who did what, and what it was before."""

    id: int
    at: datetime
    actor_kind: str  # person, application, agent or service
    actor_id: str
    actor: str | None  # their name. None: not a person, or one whom this team cannot see
    on_behalf_of: str | None
    action: str
    entity: str
    entity_id: str
    person: str | None  # the name, if this was done to a person
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    outcome: str
    request_id: UUID | None


class Page(BaseModel):
    entries: list[Entry]  # the newest first
    has_more: bool


class Check(BaseModel):
    entries: int
    first_broken: int | None  # the first entry that was changed, or whose predecessor is gone. None: all is whole


class Newest(BaseModel):
    """The end of one chain."""

    team_id: UUID | None  # None: the chain of the platform itself
    id: int
    row_hash: str


# One of the two takes the place of {OF}. "IS NOT DISTINCT FROM" would cover both, but cannot use the index.
OF_TEAM = "log.team_id = :team_id"
OF_PLATFORM = "log.team_id IS NULL"

READ_PAGE = """
SELECT log.id, log.created_at AS at, log.actor_kind, log.actor_id, actors.display_name AS actor, log.on_behalf_of,
  log.action, log.entity, log.entity_id, people.display_name AS person, log.before, log.after, log.outcome,
  log.request_id
FROM audit.audit_log AS log
LEFT JOIN control.users AS actors ON log.actor_kind = 'person' AND actors.id::text = log.actor_id
LEFT JOIN control.users AS people ON log.entity IN ('users', 'team_members') AND people.id::text = log.entity_id
WHERE {OF}
  AND (cast(:older_than AS bigint) IS NULL OR log.id < cast(:older_than AS bigint))
  AND (cast(:kind AS text) IS NULL OR split_part(log.action, '.', 1) = cast(:kind AS text))
  AND (cast(:actor_id AS text) IS NULL OR log.actor_id = cast(:actor_id AS text))
ORDER BY log.id DESC
LIMIT :limit
"""

COUNT = "SELECT count(*) FROM audit.audit_log AS log WHERE {OF}"
FIND_BROKEN = "SELECT audit.first_broken_entry(cast(:team_id AS uuid))"

# Without the teams of the test hook: there can be thousands of them.
READ_NEWEST = """
SELECT DISTINCT ON (log.team_id) log.team_id, log.id, log.row_hash
FROM audit.audit_log AS log LEFT JOIN control.teams ON teams.id = log.team_id
WHERE NOT coalesce(teams.is_eval, false)
ORDER BY log.team_id, log.id DESC
"""

FIND_LOST = """
SELECT known.id
FROM unnest(cast(:ids AS bigint[]), cast(:hashes AS text[])) AS known (id, row_hash)
LEFT JOIN audit.audit_log AS log ON log.id = known.id AND log.row_hash = known.row_hash
WHERE log.id IS NULL
"""


async def read_page(
    connection: AsyncConnection,
    team_id: UUID | None,
    *,
    older_than: int | None,
    kind: str | None = None,
    actor_id: UUID | None = None,
    limit: int = ENTRIES_ON_A_PAGE,
) -> Page:
    """team_id: None for what concerns the whole platform. kind: the part of an action before its dot."""
    values = {
        "team_id": team_id,
        "older_than": older_than,
        "kind": kind,
        "actor_id": None if actor_id is None else str(actor_id),
        "limit": limit + 1,  # one more only tells whether there is a next page
    }
    found = [Entry(**row) for row in (await connection.execute(text(of(team_id, READ_PAGE)), values)).mappings()]
    return Page(entries=found[:limit], has_more=len(found) > limit)


async def check(connection: AsyncConnection, team_id: UUID | None) -> Check:
    """Works out every hash of the chain again. 300,000 entries take about three seconds."""
    values = {"team_id": team_id}
    entries = (await connection.execute(text(of(team_id, COUNT)), values)).scalar_one()
    first_broken = (await connection.execute(text(FIND_BROKEN), values)).scalar_one()
    return Check(entries=entries, first_broken=first_broken)


def of(team_id: UUID | None, query: str) -> str:
    return query.replace("{OF}", OF_PLATFORM if team_id is None else OF_TEAM)


async def read_newest(connection: AsyncConnection) -> list[Newest]:
    """The last entry of each chain."""
    return [Newest(**row) for row in (await connection.execute(text(READ_NEWEST))).mappings()]


async def find_lost(connection: AsyncConnection, known: list[Newest]) -> list[int]:
    """Which of these entries are not there any more as we knew them."""
    values = {"ids": [one.id for one in known], "hashes": [one.row_hash for one in known]}
    return list((await connection.execute(text(FIND_LOST), values)).scalars())
