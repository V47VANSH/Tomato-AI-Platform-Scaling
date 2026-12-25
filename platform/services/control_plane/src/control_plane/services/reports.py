"""The Overview page, and the list of requests. Money comes from the ledger, everything else from the traces."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.problems import NotAllowed, NotFound, Unavailable
from control_plane.domain.reports import Overview, Span, choose_window, put_together
from control_plane.repositories import reports, traces
from control_plane.repositories.findings import read_marks
from control_plane.repositories.people import set_identity
from control_plane.repositories.traces import Place, Search, Trace, TraceLine, TraceText
from control_plane.services.kept import find_closed_applications, find_oldest_text
from control_plane.services.visit import Visit

logger = logging.getLogger(__name__)

# A question that takes longer is stopped. Otherwise a few people with wide searches could keep that database busy, and
# new traces would wait.
PATIENCE_SECONDS = 5


class TracePage(BaseModel):
    lines: list[TraceLine]
    next: Place | None  # where the next page begins. None: this is the last one


async def show_overview(visit: Visit, span: Span, names: dict[UUID, str] | None = None) -> Overview:
    """names: the teams to add up, on a page about several. Without it, only the team of this visit."""
    window = choose_window(span, datetime.now(UTC))
    teams = [visit.team_id] if names is None else list(names)
    use = await reports.read_use(visit.connection, window, teams)
    try:
        async with open_traces(visit) as connection:
            traffic = await reports.read_traffic(connection, window, teams)
    except Unavailable:
        traffic = None  # what was spent is still worth showing
    return put_together(window, traffic, use, names or {})


async def find_requests(visit: Visit, search: Search, names: dict[UUID, str] | None = None) -> TracePage:
    async with open_traces(visit) as connection:
        lines, has_more = await traces.find_traces(
            connection, [visit.team_id] if names is None else list(names), search
        )
    await add_names(visit, lines, names or {})
    last = Place(started_at=lines[-1].started_at, request_id=lines[-1].request_id) if has_more else None
    return TracePage(lines=lines, next=last)


async def show_request(visit: Visit, request_id: UUID) -> Trace:
    async with open_traces(visit) as connection:
        trace = await traces.read_trace(connection, visit.team_id, request_id)
    if trace is None:
        raise NotFound("There is no such request. They are kept for 90 days.")
    await add_names(visit, [trace], {})
    trace.false_alarms = await read_marks(visit.connection, visit.team_id, request_id)
    return trace


async def read_text(visit: Visit, request_id: UUID) -> TraceText:
    """That somebody read it stands in the team's audit log, saved before they get to see it."""
    oldest, closed = await find_oldest_text(visit), await find_closed_applications(visit)
    async with open_traces(visit) as connection:
        found = await traces.read_text(connection, visit.team_id, request_id, oldest)
    if found is None:
        raise NotFound("There is no text for this request. It is kept for 7 days, or as long as the team has chosen.")
    if found.application in closed:
        raise NotAllowed(f"Who may read the texts of {found.application} is decided on the page “What is kept”.")
    if not found.text.request:
        raise NotFound("The text of this request was not kept. The team or the application has chosen that.")
    await visit.record("message.read", "traces", request_id)
    return found.text


async def add_names(visit: Visit, lines: list[TraceLine] | list[Trace], teams: dict[UUID, str]) -> None:
    ids = {line.api_key_id or line.actor_id for line in lines}
    callers = await reports.read_callers(visit.connection, ids)
    for line in lines:
        line.caller = callers.get(line.api_key_id or line.actor_id)
        line.team = teams.get(line.team_id)


@asynccontextmanager
async def open_traces(visit: Visit) -> AsyncIterator[AsyncConnection]:
    """The other database, as the same person and with the same rights. It can be away while everything else works."""
    try:
        async with asyncio.timeout(PATIENCE_SECONDS + 1), visit.traces.begin() as connection:
            await set_identity(connection, visit.team_id, visit.person.id)
            await connection.execute(text(f"SET LOCAL statement_timeout = '{PATIENCE_SECONDS}s'"))
            yield connection
    except (OSError, DBAPIError) as error:  # a TimeoutError is an OSError
        logger.warning("the traces could not be read", extra={"reason": repr(error)})
        raise Unavailable(
            "The requests cannot be shown right now. If you chose a long time, try a shorter one."
        ) from error
