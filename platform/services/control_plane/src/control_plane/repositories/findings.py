"""What the guardrails found, how often that was wrong, and past texts to try new checks on."""

from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

MOST_TEXTS = 500  # requests to try checks on

FOUND = """
SELECT team_id, policy_id, kind, place, action, sum(requests)::bigint AS requests
FROM telemetry.findings_hour WHERE hour >= :begin AND team_id = ANY(:teams)
GROUP BY team_id, policy_id, kind, place, action
ORDER BY requests DESC, kind, place, action
"""

FALSE_ALARMS = """
SELECT team_id, policy_id, count(*) AS marked FROM control.false_alarms
WHERE created_at >= :begin AND team_id = ANY(:teams) GROUP BY team_id, policy_id
"""

OF_ONE_REQUEST = "SELECT policy_id FROM control.false_alarms WHERE team_id = :team_id AND request_id = :request_id"

MARK = """
INSERT INTO control.false_alarms (team_id, request_id, policy_id, marked_by)
VALUES (:team_id, :request_id, :policy_id, :person_id) ON CONFLICT DO NOTHING
"""
UNMARK = """
DELETE FROM control.false_alarms WHERE team_id = :team_id AND request_id = :request_id AND policy_id = :policy_id
"""

HAS_FINDING = """
SELECT request_id FROM telemetry.traces WHERE request_id = :request_id AND team_id = :team_id
  AND guardrail_actions @> jsonb_build_array(jsonb_build_object('policy_id', cast(:policy_id AS text)))
"""

RECENT_TEXTS = """
SELECT request_id, request_redacted AS request, response_redacted AS response
FROM telemetry.trace_bodies AS bodies JOIN telemetry.traces USING (request_id, started_at)
WHERE bodies.team_id = :team_id AND traces.team_id = :team_id AND started_at >= :oldest
  AND request_redacted <> '{}' AND NOT traces.application = ANY(:closed)
ORDER BY started_at DESC LIMIT :limit
"""


class Finding(BaseModel):
    """In how many requests one policy found one kind of thing at one place."""

    team_id: UUID
    team: str | None  # only on a page about several
    policy_id: UUID | None  # None: what always runs, such as hiding phone numbers in questions
    kind: str
    place: str  # "" without a policy, and the next one too
    action: str
    requests: int


class FalseAlarms(BaseModel):
    team_id: UUID
    policy_id: UUID
    marked: int


async def read_findings(
    traces: AsyncConnection, begin: datetime, teams: Iterable[UUID], names: Mapping[UUID, str]
) -> list[Finding]:
    rows = await traces.execute(text(FOUND), {"begin": begin, "teams": list(teams)})
    return [Finding(**row, team=names.get(row["team_id"])) for row in rows.mappings()]


async def read_false_alarms(connection: AsyncConnection, begin: datetime, teams: Iterable[UUID]) -> list[FalseAlarms]:
    rows = await connection.execute(text(FALSE_ALARMS), {"begin": begin, "teams": list(teams)})
    return [FalseAlarms(**row) for row in rows.mappings()]


async def read_marks(connection: AsyncConnection, team_id: UUID, request_id: UUID) -> list[UUID]:
    """The policies that were wrong about this request."""
    rows = await connection.execute(text(OF_ONE_REQUEST), {"team_id": team_id, "request_id": request_id})
    return list(rows.scalars())


async def mark(connection: AsyncConnection, team_id: UUID, request_id: UUID, policy_id: UUID, person_id: UUID) -> bool:
    """False: it was marked already."""
    values = {"team_id": team_id, "request_id": request_id, "policy_id": policy_id, "person_id": person_id}
    return (await connection.execute(text(MARK), values)).rowcount > 0


async def unmark(connection: AsyncConnection, team_id: UUID, request_id: UUID, policy_id: UUID) -> bool:
    values = {"team_id": team_id, "request_id": request_id, "policy_id": policy_id}
    return (await connection.execute(text(UNMARK), values)).rowcount > 0


async def has_finding(traces: AsyncConnection, team_id: UUID, request_id: UUID, policy_id: UUID) -> bool:
    values = {"team_id": team_id, "request_id": request_id, "policy_id": str(policy_id)}
    return (await traces.execute(text(HAS_FINDING), values)).first() is not None


async def read_recent_texts(
    traces: AsyncConnection, team_id: UUID, oldest: datetime, closed: list[str]
) -> list[tuple[UUID, Any, Any]]:
    """Of the newest requests: the id, the question and the answer, as the gateway kept them. closed: the applications
    whose texts this reader may not see."""
    values = {"team_id": team_id, "limit": MOST_TEXTS, "oldest": oldest, "closed": closed}
    rows = await traces.execute(text(RECENT_TEXTS), values)
    return [(row.request_id, row.request, row.response) for row in rows]
