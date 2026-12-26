"""Single requests: what happened to each of them. In the database with the traces."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.provider_accounts import DataLevel

LINES_ON_A_PAGE = 50

Only = Literal["errors", "refused", "fallbacks", "cache_hits"]


class TraceLine(BaseModel):
    """One line of the list."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)  # "no value" is written as null

    request_id: UUID
    started_at: datetime
    team_id: UUID
    team: str | None = None  # their names are in the other database
    caller: str | None = None  # the name of the key or person. None: not known any more, or not to this reader
    api_key_id: UUID | None
    actor_kind: str
    actor_id: UUID
    application: str
    environment: str
    route: str
    requested_model: str
    served_model: str | None  # None: nobody answered
    served_provider: str | None
    status_code: int
    error_code: str | None
    is_stream: bool
    cache_result: str
    fallback_count: int
    input_tokens: int
    output_tokens: int
    cost_micro_inr: int
    first_token_ms: float | None
    total_ms: float


class Attempt(BaseModel):
    """One provider that was tried."""

    attempt_no: int
    provider: str
    model: str
    outcome: str
    status_code: int | None
    breaker_state: str
    is_chaos: bool  # a failure that a test asked for
    latency_ms: int


class Trace(TraceLine):
    """Everything about one request, except its text."""

    parent_request_id: UUID | None
    session_id: str | None
    on_behalf_of: str | None
    kind: str
    strategy: str
    guardrail_actions: list[dict[str, Any]]
    data_level: DataLevel | None  # how sensitive the request was. None: older than this field
    labels: dict[str, str] | None  # what the caller said about it
    overhead_ms: float  # our own part of the time
    attempts: list[Attempt]
    false_alarms: list[UUID] = []  # the policies that were wrong here, as somebody has marked them


class TraceText(BaseModel):
    """Question and answer. Personal data was taken out before they were saved."""

    request: Any
    response: Any  # None: there was no answer


@dataclass(frozen=True)
class TextOfApplication:
    application: str
    text: TraceText  # with an empty question: it was not kept


class Place(BaseModel):
    """The end of the page before. Two requests can begin in the same moment, so the time alone is not enough."""

    started_at: datetime
    request_id: UUID


@dataclass(frozen=True)
class Search:
    begin: datetime
    older_than: Place | None = None
    only: Only | None = None
    model: str | None = None
    route: str | None = None
    application: str | None = None
    slower_than_ms: int | None = None
    conversation: str | None = None  # the name that the caller gave it


LINE = ", ".join(name for name in TraceLine.model_fields if name not in ("team", "caller"))

FILTERS: dict[Only, str] = {
    "errors": "error_code IS NOT NULL AND status_code NOT BETWEEN 400 AND 499",  # as the summaries count them
    "refused": "status_code BETWEEN 400 AND 499",
    "fallbacks": "fallback_count > 0",
    "cache_hits": "cache_result IN ('exact_hit', 'semantic_hit')",
}

# Copies for a shadow are requests of nobody. The report about their route leads to them.
# The newest of each team, and then the newest of these. The index knows the newest of a team, but not of all teams.
FIND = f"""
SELECT found.*
FROM unnest(cast(:teams AS uuid[])) AS chosen (team_id) CROSS JOIN LATERAL (
  SELECT {LINE} FROM telemetry.traces
  WHERE traces.team_id = chosen.team_id AND started_at >= :begin AND kind <> 'shadow' {{filters}}
  ORDER BY started_at DESC, request_id DESC LIMIT :limit
) AS found
ORDER BY started_at DESC, request_id DESC LIMIT :limit
"""  # noqa: S608

READ_ONE = f"""
SELECT {LINE}, parent_request_id, session_id, on_behalf_of, kind, strategy, guardrail_actions,
  data_level, labels, overhead_ms
FROM telemetry.traces WHERE request_id = :request_id AND team_id = :team_id
"""  # noqa: S608

READ_ATTEMPTS = """
SELECT attempt_no, provider, model, outcome, status_code, breaker_state, is_chaos, latency_ms
FROM telemetry.trace_attempts WHERE request_id = :request_id AND team_id = :team_id ORDER BY attempt_no
"""

READ_TEXT = """
SELECT traces.application, bodies.request_redacted AS request, bodies.response_redacted AS response
FROM telemetry.trace_bodies AS bodies JOIN telemetry.traces USING (request_id, started_at)
WHERE request_id = :request_id AND bodies.team_id = :team_id AND traces.team_id = :team_id AND started_at >= :oldest
"""


async def find_traces(
    traces: AsyncConnection, teams: Iterable[UUID], search: Search, limit: int = LINES_ON_A_PAGE
) -> tuple[list[TraceLine], bool]:
    """The newest first, and whether there are more."""
    filters, values = describe(search)
    values |= {"teams": list(teams), "begin": search.begin, "limit": limit + 1}
    rows = await traces.execute(text(FIND.format(filters=filters)), values)
    found = [TraceLine(**row) for row in rows.mappings()]
    return found[:limit], len(found) > limit


def describe(search: Search) -> tuple[str, dict[str, Any]]:
    """The filters as SQL. What somebody typed never becomes part of it, only its name does."""
    conditions = []
    values: dict[str, Any] = {}
    if search.older_than:
        conditions.append("(started_at, request_id) < (:older_time, :older_id)")
        values |= {"older_time": search.older_than.started_at, "older_id": search.older_than.request_id}
    if search.only:
        conditions.append(FILTERS[search.only])
    if search.slower_than_ms is not None:
        conditions.append("total_ms > :slower_than_ms")
        values["slower_than_ms"] = search.slower_than_ms
    for column, wanted in {
        "served_model": search.model,
        "route": search.route,
        "application": search.application,
        "session_id": search.conversation,
    }.items():
        if wanted is not None:
            conditions.append(f"{column} = :{column}")
            values[column] = wanted
    return "".join(f" AND {condition}" for condition in conditions), values


async def read_trace(traces: AsyncConnection, team_id: UUID, request_id: UUID) -> Trace | None:
    values = {"team_id": team_id, "request_id": request_id}
    row = (await traces.execute(text(READ_ONE), values)).mappings().one_or_none()
    if row is None:
        return None
    attempts = await traces.execute(text(READ_ATTEMPTS), values)
    return Trace(**row, attempts=[Attempt(**attempt) for attempt in attempts.mappings()])


async def read_text(
    traces: AsyncConnection, team_id: UUID, request_id: UUID, oldest: datetime
) -> TextOfApplication | None:
    """None: there is no such request, or its text was not kept that long."""
    values = {"team_id": team_id, "request_id": request_id, "oldest": oldest}
    found = (await traces.execute(text(READ_TEXT), values)).one_or_none()
    if found is None:
        return None
    return TextOfApplication(found.application, TraceText(request=found.request, response=found.response))
