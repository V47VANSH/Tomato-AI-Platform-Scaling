"""Requests that need a second person. A team asks for a bigger cap, its provider account or its tools, and somebody in
the Platform team decides. About access decides whoever manages the thing."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from control_plane.api.forms import Created, MicroRupees, Words
from control_plane.api.person_access import PersonAccess
from control_plane.api.team_access import TeamRules
from control_plane.domain.budgets import Period
from control_plane.domain.permissions import Permission
from control_plane.repositories import change_requests as rows
from control_plane.repositories.change_requests import ChangeRequest
from control_plane.services import change_requests as requests
from control_plane.services.visit import Visit


class CapWish(BaseModel):
    period: Period
    cap_micro_inr: MicroRupees
    note: Words


class Decision(BaseModel):
    is_approved: bool
    reason: Words | None = None


def create_router(rules: TeamRules, access: PersonAccess) -> APIRouter:
    router = APIRouter(prefix="/api", tags=["change requests"])

    @router.get("/teams/{team_id}/change-requests")
    async def list_requests(visit: Annotated[Visit, rules.may_look]) -> list[ChangeRequest]:
        return await rows.list_of_team(visit.connection, visit.team_id)

    @router.post("/teams/{team_id}/change-requests/bigger-caps", status_code=201)
    async def ask_for_bigger_cap(visit: Annotated[Visit, rules.may(Permission.BUDGETS_EDIT)], form: CapWish) -> Created:
        return Created(id=await requests.ask_for_bigger_cap(visit, form.period, form.cap_micro_inr, form.note))

    @router.delete("/teams/{team_id}/change-requests/{request_id}", status_code=204)
    async def withdraw(visit: Annotated[Visit, rules.may_belong], request_id: UUID) -> None:
        """Only your own."""
        await requests.withdraw(visit, request_id)

    @router.put("/teams/{team_id}/change-requests/access/{request_id}", status_code=204)
    async def decide_on_access(visit: Annotated[Visit, rules.may_belong], request_id: UUID, form: Decision) -> None:
        """For whoever may manage the thing in this team."""
        await requests.decide_on_access(visit, request_id, is_approved=form.is_approved, reason=form.reason)

    @router.put("/teams/{team_id}/change-requests/releases/{request_id}", status_code=204)
    async def decide_on_release(
        visit: Annotated[Visit, rules.may(Permission.RELEASES_APPROVE)], request_id: UUID, form: Decision
    ) -> None:
        """For somebody else than the one who wants to release it."""
        await requests.decide_on_release(visit, request_id, is_approved=form.is_approved, reason=form.reason)

    @router.get("/platform/change-requests")
    async def list_all_requests(
        visit: Annotated[Visit, access.on_platform(Permission.PLATFORM_SETTINGS_READ)],
    ) -> list[ChangeRequest]:
        """Everything that the Platform team decides, those that wait first."""
        return await rows.list_of_all_teams(visit.connection)

    # An address for each kind, because each needs another right.
    @router.put("/platform/change-requests/bigger-caps/{request_id}", status_code=204)
    async def decide_on_cap(
        visit: Annotated[Visit, access.on_platform(Permission.PLATFORM_BUDGET_CAPS_APPROVE)],
        request_id: UUID,
        form: Decision,
    ) -> None:
        await requests.decide_on_cap(visit, request_id, is_approved=form.is_approved, reason=form.reason)

    @router.put("/platform/change-requests/endpoints/{request_id}", status_code=204)
    async def decide_on_endpoint(
        visit: Annotated[Visit, access.on_platform(Permission.PLATFORM_ENDPOINTS_APPROVE)],
        request_id: UUID,
        form: Decision,
    ) -> None:
        await requests.decide_on_endpoint(visit, request_id, is_approved=form.is_approved, reason=form.reason)

    @router.put("/platform/change-requests/tools/{request_id}", status_code=204)
    async def decide_on_tools(
        visit: Annotated[Visit, access.on_platform(Permission.PLATFORM_TOOLS_APPROVE)],
        request_id: UUID,
        form: Decision,
    ) -> None:
        await requests.decide_on_tools(visit, request_id, is_approved=form.is_approved, reason=form.reason)

    return router
