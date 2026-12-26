"""Numbers by model, tool, application, agent and person, tables to download, and access that nobody uses."""

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Response

from control_plane.api.person_access import PersonAccess
from control_plane.api.reports import Filters, until_now
from control_plane.api.team_access import TeamRules
from control_plane.domain.numbers import By, NumbersPage
from control_plane.domain.permissions import Permission
from control_plane.domain.problems import Invalid
from control_plane.domain.reports import Span
from control_plane.repositories.reports import read_names
from control_plane.services import numbers
from control_plane.services.numbers import UnusedAccess
from control_plane.services.visit import Visit

A_TABLE: dict[int | str, dict[str, Any]] = {200: {"content": {"text/csv": {"schema": {"type": "string"}}}}}


def as_file(table: str, name: str) -> Response:
    day = datetime.now(UTC).date().isoformat()
    headers = {"Content-Disposition": f'attachment; filename="{name}-{day}.csv"'}
    return Response(table, media_type="text/csv; charset=utf-8", headers=headers)


def create_router(rules: TeamRules, access: PersonAccess) -> APIRouter:
    router = APIRouter(prefix="/api", tags=["reports"])
    may_see_usage_of_all = access.on_platform(Permission.PLATFORM_USAGE_READ)

    @router.get("/teams/{team_id}/numbers")
    async def show_numbers(visit: Annotated[Visit, rules.may_see_usage], by: By, span: Span = "month") -> NumbersPage:
        if by == "team":
            raise Invalid("The numbers of one team cannot be sorted by teams.")
        return await numbers.show_numbers(visit, by, until_now(span))

    @router.get("/teams/{team_id}/downloads/numbers", responses=A_TABLE, response_class=Response)
    async def download_numbers(visit: Annotated[Visit, rules.may_see_usage], by: By, span: Span = "month") -> Response:
        return as_file(await numbers.download_numbers(visit, by, until_now(span)), f"numbers-by-{by}")

    @router.get("/teams/{team_id}/downloads/requests", responses=A_TABLE, response_class=Response)
    async def download_requests(visit: Annotated[Visit, rules.may_see_usage], search: Filters) -> Response:
        """At most 10,000, the newest. Without any text."""
        return as_file(await numbers.download_requests(visit, search), "requests")

    @router.get("/teams/{team_id}/unused-access")
    async def list_unused_access(
        visit: Annotated[Visit, rules.may(Permission.ACCESS_MANAGE)],
    ) -> list[UnusedAccess]:
        return await numbers.list_unused(visit)

    @router.get("/platform/numbers")
    async def show_numbers_of_all(
        visit: Annotated[Visit, may_see_usage_of_all], by: By, span: Span = "month", are_test_teams: bool = False
    ) -> NumbersPage:
        names = await read_names(visit.connection, are_test_teams=are_test_teams)
        return await numbers.show_numbers(visit, by, until_now(span), names)

    @router.get("/platform/downloads/numbers", responses=A_TABLE, response_class=Response)
    async def download_numbers_of_all(
        visit: Annotated[Visit, may_see_usage_of_all], by: By, span: Span = "month"
    ) -> Response:
        names = await read_names(visit.connection, are_test_teams=False)
        return as_file(await numbers.download_numbers(visit, by, until_now(span), names), f"numbers-by-{by}")

    return router
