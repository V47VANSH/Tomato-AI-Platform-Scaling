"""What happened: the Overview page, and single requests. For one team, and for all of them."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from control_plane.api.person_access import PersonAccess
from control_plane.api.team_access import TeamRules
from control_plane.domain.permissions import Permission
from control_plane.domain.problems import Invalid
from control_plane.domain.reports import Overview, Span, Window, choose_window
from control_plane.repositories.reports import read_names
from control_plane.repositories.traces import Only, Place, Search, Trace, TraceText
from control_plane.services import findings, reports
from control_plane.services.findings import Findings
from control_plane.services.reports import TracePage
from control_plane.services.visit import Visit

# Every letter but the one with the number 0, which Postgres refuses: "llama-3.3-70b" fits, and "a\0b" does not.
Word = Annotated[str | None, Query(max_length=200, pattern=r"^[^\x00]*$")]


def until_now(span: Span) -> Window:
    return choose_window(span, datetime.now(UTC))


def read_search(
    span: Span = "day",
    only: Only | None = None,
    model: Word = None,
    route: Word = None,
    application: Word = None,
    slower_than_ms: Annotated[int | None, Query(ge=0, le=10**7)] = None,
    conversation: Word = None,
    older_time: Annotated[datetime | None, Query(description="next.started_at of the page before")] = None,
    older_id: Annotated[UUID | None, Query(description="next.request_id of the page before")] = None,
) -> Search:
    """The filters of the list, from the address."""
    if (older_time is None) != (older_id is None):
        raise Invalid("older_time and older_id belong together.")
    return Search(
        begin=until_now(span).begin,
        older_than=Place(started_at=older_time, request_id=older_id) if older_time and older_id else None,
        only=only,
        model=model,
        route=route,
        application=application,
        slower_than_ms=slower_than_ms,
        conversation=conversation,
    )


Filters = Annotated[Search, Depends(read_search)]


def create_router(rules: TeamRules, access: PersonAccess) -> APIRouter:
    router = APIRouter(prefix="/api", tags=["reports"])
    may_see_usage_of_all = access.on_platform(Permission.PLATFORM_USAGE_READ)

    @router.get("/teams/{team_id}/overview")
    async def show_overview(visit: Annotated[Visit, rules.may_see_usage], span: Span = "day") -> Overview:
        return await reports.show_overview(visit, until_now(span))

    @router.get("/teams/{team_id}/requests")
    async def list_requests(visit: Annotated[Visit, rules.may_see_usage], search: Filters) -> TracePage:
        """The newest first."""
        return await reports.find_requests(visit, search)

    @router.get("/teams/{team_id}/requests/{request_id}")
    async def show_request(visit: Annotated[Visit, rules.may_see_usage], request_id: UUID) -> Trace:
        """One request with every provider that was tried."""
        return await reports.show_request(visit, request_id)

    @router.get("/teams/{team_id}/requests/{request_id}/text")
    async def read_text(visit: Annotated[Visit, rules.may(Permission.MESSAGES_READ)], request_id: UUID) -> TraceText:
        """Question and answer, without personal data. Who read them stands in the audit log."""
        return await reports.read_text(visit, request_id)

    @router.get("/platform/overview")
    async def show_overview_of_all(
        visit: Annotated[Visit, may_see_usage_of_all], span: Span = "day", are_test_teams: bool = False
    ) -> Overview:
        names = await read_names(visit.connection, are_test_teams=are_test_teams)
        return await reports.show_overview(visit, until_now(span), names)

    @router.get("/platform/requests")
    async def list_requests_of_all(
        visit: Annotated[Visit, may_see_usage_of_all], search: Filters, are_test_teams: bool = False
    ) -> TracePage:
        names = await read_names(visit.connection, are_test_teams=are_test_teams)
        return await reports.find_requests(visit, search, names)

    @router.get("/platform/guardrail-findings")
    async def show_findings_of_all(
        visit: Annotated[Visit, may_see_usage_of_all], span: Span = "week", are_test_teams: bool = False
    ) -> Findings:
        """For each team, so that somebody sees where a rule of the company is in the way."""
        names = await read_names(visit.connection, are_test_teams=are_test_teams)
        return await findings.show_findings(visit, span, names)

    return router
