"""Requests that need a second person: a team asks for a bigger cap, or the Platform team for a custom model that all
teams can use, and somebody else of the Platform team decides. About access decides whoever manages the thing."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, StringConstraints

from control_plane.api.forms import Created, MicroRupees
from control_plane.api.person_access import PersonAccess
from control_plane.api.team_access import TeamRules
from control_plane.domain.budgets import Period
from control_plane.domain.permissions import Permission
from control_plane.repositories import change_requests as rows
from control_plane.repositories.change_requests import ChangeRequest
from control_plane.services import change_requests as requests
from control_plane.services import custom_models
from control_plane.services.visit import Visit

Words = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class CapWish(BaseModel):
    period: Period
    cap_micro_inr: MicroRupees
    note: Words


class EndpointWish(BaseModel):
    provider_id: UUID  # of a custom model
    note: Words


class Decision(BaseModel):
    is_approved: bool
    reason: Words | None = None


def create_router(rules: TeamRules, access: PersonAccess) -> APIRouter:
    router = APIRouter(prefix="/api", tags=["change requests"])
    may_prepare = access.on_platform(Permission.PLATFORM_MODELS_PREPARE)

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

    @router.get("/platform/change-requests")
    async def list_all_requests(
        visit: Annotated[Visit, access.on_platform(Permission.PLATFORM_SETTINGS_READ)],
    ) -> list[ChangeRequest]:
        """Everything that the Platform team decides, those that wait first."""
        return await rows.list_of_all_teams(visit.connection)

    @router.post("/platform/change-requests/endpoints", status_code=201)
    async def ask_for_endpoint(visit: Annotated[Visit, may_prepare], form: EndpointWish) -> Created:
        """That every team can use a custom model."""
        return Created(id=await custom_models.ask_for_approval(visit, form.provider_id, form.note))

    @router.delete("/platform/change-requests/{request_id}", status_code=204)
    async def withdraw_for_platform(visit: Annotated[Visit, may_prepare], request_id: UUID) -> None:
        """Only your own, and only about a custom model."""
        await requests.withdraw(visit, request_id)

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

    return router
