"""Who used what, from the summary by hour (telemetry/sql_0006)."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.numbers import By, NumberLine
from control_plane.domain.reports import Window

# What a line is about, and which rows count for it.
WAYS: Mapping[By, tuple[str, str]] = {
    "model": ("thing", "NOT is_tool"),
    "route": ("route", "NOT is_tool"),
    "tool": ("thing", "is_tool"),
    "application": ("application", "true"),
    "agent": ("application", "agent_id IS NOT NULL"),  # an agent is an application with the same name
    "person": ("person_id::text", "person_id IS NOT NULL"),
    "team": ("team_id::text", "true"),
}
ARE_IDS: frozenset[By] = frozenset({"person", "team"})
MOST_LINES = 500

NUMBERS = """
SELECT {name} AS name, sum(requests) FILTER (WHERE {is_question})::bigint AS requests,
  sum(requests) FILTER (WHERE is_tool)::bigint AS tool_calls, sum(refused)::bigint AS refused,
  sum(failed)::bigint AS failed, sum(input_tokens)::bigint AS input_tokens, sum(output_tokens)::bigint AS output_tokens,
  sum(cost_micro_inr)::bigint AS cost_micro_inr, sum(together_ms) / sum(requests) AS average_ms, max(last_at) AS last_at
FROM telemetry.use_hour
WHERE hour >= :begin AND hour < :end AND team_id = ANY(:teams) AND {counts}
GROUP BY 1 ORDER BY cost_micro_inr DESC, sum(requests) DESC, name LIMIT {most}
"""

LAST_USE = """
SELECT is_tool, route, thing, application, person_id, agent_id IS NOT NULL AS is_agent, max(last_at) AS last_at
FROM telemetry.use_hour WHERE team_id = :team_id AND hour >= :begin
GROUP BY 1, 2, 3, 4, 5, 6
"""

GIVEN = """
SELECT grants.id AS grant_id, things.id AS thing_id, things.kind, things.name, things.name_for_others, grants.to_kind,
  grants.to_id, control.name_of(grants.to_kind, grants.to_id) AS to_name, grants.created_at AS given_at
FROM control.grants JOIN control.things ON things.id = grants.thing_id
WHERE grants.given_in_team_id = :team_id AND grants.may = 'use' AND grants.to_team_id = :team_id
  AND grants.to_kind IN ('person', 'application') AND grants.created_at < :given_before
  AND (grants.ends_at IS NULL OR grants.ends_at > now())
  AND things.kind IN ('model', 'route', 'tool', 'tool_server', 'knowledge_base')
ORDER BY grants.created_at
"""


@dataclass(frozen=True)
class Use:
    """The last time that somebody used something."""

    is_tool: bool
    route: str  # of a tool: its server
    thing: str
    application: str
    person_id: UUID | None
    is_agent: bool
    last_at: datetime


@dataclass(frozen=True)
class Given:
    grant_id: UUID
    thing_id: UUID
    kind: str
    name: str
    name_for_others: str
    to_kind: str
    to_id: UUID
    to_name: str | None
    given_at: datetime


async def read_numbers(traces: AsyncConnection, by: By, window: Window, teams: Iterable[UUID]) -> list[NumberLine]:
    """Of persons and teams, the name is still their id."""
    name, counts = WAYS[by]
    query = NUMBERS.format(
        name=name, counts=counts, is_question="true" if by == "tool" else "NOT is_tool", most=MOST_LINES
    )
    rows = await traces.execute(text(query), {"begin": window.begin, "end": window.end, "teams": list(teams)})
    return [
        NumberLine(
            **{
                **row,
                "name": row["name"] or None,
                "requests": row["requests"] or 0,
                "tool_calls": row["tool_calls"] or 0,
            }
        )
        for row in rows.mappings()
    ]


async def read_last_use(traces: AsyncConnection, team_id: UUID, begin: datetime) -> list[Use]:
    rows = await traces.execute(text(LAST_USE), {"team_id": team_id, "begin": begin})
    return [Use(**row) for row in rows.mappings()]


async def list_given(connection: AsyncConnection, team_id: UUID, given_before: datetime) -> list[Given]:
    """What this team has given to single people and applications of its own, long enough ago to judge."""
    rows = await connection.execute(text(GIVEN), {"team_id": team_id, "given_before": given_before})
    return [Given(**row) for row in rows.mappings()]
