"""Numbers by model, tool, application, agent, person and team; tables to download; and access that nobody uses."""

from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from uuid import UUID

from pydantic import BaseModel

from control_plane.domain.numbers import By, NumberLine, NumbersPage, write_csv
from control_plane.domain.reports import Span, choose_window
from control_plane.domain.things import Kind, Receiver
from control_plane.repositories import audit_log, traces
from control_plane.repositories import numbers as rows
from control_plane.repositories.audit_log import Entry
from control_plane.repositories.numbers import ARE_IDS, Given, Use
from control_plane.repositories.reports import read_callers
from control_plane.repositories.traces import Search, TraceLine
from control_plane.services.reports import add_names, open_traces
from control_plane.services.visit import Visit

MOST_LINES_OF_A_FILE = 10_000
LONG_ENOUGH = timedelta(days=30)  # before that, nobody can say that something is not needed
LOOK_BACK = timedelta(days=90)

COLUMNS_OF_REQUESTS = [
    name for name in TraceLine.model_fields if name not in ("team_id", "team", "api_key_id", "actor_id")
]
COLUMNS_OF_ENTRIES = [
    "id", "at", "actor_kind", "actor", "on_behalf_of", "action", "entity", "entity_id", "person", "before", "after",
    "outcome", "request_id",
]  # fmt: skip


class UnusedAccess(BaseModel):
    grant_id: UUID
    thing_id: UUID
    kind: Kind
    thing: str
    to_kind: Receiver
    to_name: str | None
    given_at: datetime
    last_used_at: datetime | None  # None: never, as far back as we look


async def show_numbers(visit: Visit, by: By, span: Span, teams: dict[UUID, str] | None = None) -> NumbersPage:
    """teams: on a page about several. Without it, only the team of this visit."""
    begin = choose_window(span, datetime.now(UTC)).begin
    async with open_traces(visit) as connection:
        lines = await rows.read_numbers(connection, by, begin, [visit.team_id] if teams is None else teams)
    if by in ARE_IDS:
        ids = [UUID(line.name) for line in lines if line.name]
        names = (teams or {}) if by == "team" else await read_callers(visit.connection, ids)
        for line in lines:
            line.name = names.get(UUID(line.name)) if line.name else None
    return NumbersPage(begin=begin, lines=lines)


async def download_numbers(visit: Visit, by: By, span: Span, teams: dict[UUID, str] | None = None) -> str:
    page = await show_numbers(visit, by, span, teams)
    columns = list(NumberLine.model_fields)
    return write_csv(columns, ([getattr(line, name) for name in columns] for line in page.lines))


async def download_requests(visit: Visit, search: Search) -> str:
    """Without any text. Who took them away stands in the audit log."""
    async with open_traces(visit) as connection:
        lines, _ = await traces.find_traces(connection, [visit.team_id], search, limit=MOST_LINES_OF_A_FILE)
    await add_names(visit, lines, {})
    await visit.record("team.requests_downloaded", "teams", visit.team_id, after={"lines": len(lines)})
    return write_csv(COLUMNS_OF_REQUESTS, ([getattr(line, name) for name in COLUMNS_OF_REQUESTS] for line in lines))


async def download_audit_log(visit: Visit) -> str:
    """The newest entries. They are read in pages, because one page is what the index is made for."""
    entries: list[Entry] = []
    older_than = None
    while len(entries) < MOST_LINES_OF_A_FILE:
        page = await audit_log.read_page(visit.connection, visit.team_id, older_than=older_than, limit=1000)
        entries += page.entries
        if not page.has_more:
            break
        older_than = entries[-1].id
    await visit.record("team.audit_log_downloaded", "teams", visit.team_id, after={"lines": len(entries)})
    return write_csv(COLUMNS_OF_ENTRIES, ([getattr(entry, name) for name in COLUMNS_OF_ENTRIES] for entry in entries))


async def list_unused(visit: Visit) -> list[UnusedAccess]:
    """What this team gave to somebody by name, a month ago or longer, and that they have not used for a month."""
    now = datetime.now(UTC)
    given = await rows.list_given(visit.connection, visit.team_id, now - LONG_ENOUGH)
    async with open_traces(visit) as connection:
        use = await rows.read_last_use(connection, visit.team_id, now - LOOK_BACK)
    unused = []
    for one in given:
        last = last_use_of(one, use)
        if last is None or last < now - LONG_ENOUGH:
            unused.append(
                UnusedAccess(
                    grant_id=one.grant_id,
                    thing_id=one.thing_id,
                    kind=one.kind,
                    thing=one.name,
                    to_kind=one.to_kind,
                    to_name=one.to_name,
                    given_at=one.given_at,
                    last_used_at=last,
                )
            )
    return unused


def last_use_of(given: Given, use: Iterable[Use]) -> datetime | None:
    names = {given.name, given.name_for_others}
    return max(
        (
            one.last_at
            for one in use
            if is_about(given.kind, names, one)
            and (one.person_id == given.to_id if given.to_kind == "person" else one.application == given.to_name)
        ),
        default=None,
    )


def is_about(kind: str, names: set[str], use: Use) -> bool:
    match kind:
        case "model":
            return not use.is_tool and use.thing in names
        case "route":
            return not use.is_tool and use.route in names
        case "tool":
            return use.is_tool and use.thing in names
        case _:  # a server with tools, also a knowledge base
            return use.is_tool and use.route in names
