"""All teams, for the Platform team."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from control_plane.api.forms import Created, MicroRupees, Name, Slug
from control_plane.api.person_access import PersonAccess
from control_plane.domain.permissions import Permission
from control_plane.repositories import teams as rows
from control_plane.repositories.policies import Period
from control_plane.services import platform_teams as teams
from control_plane.services.visit import Visit


class NewTeam(BaseModel):
    slug: Slug
    name: Name


class TeamForm(BaseModel):
    name: Name
    is_disabled: bool


class Cap(BaseModel):
    cap_micro_inr: MicroRupees


def create_router(access: PersonAccess) -> APIRouter:
    router = APIRouter(prefix="/api/platform/teams", tags=["all teams"])
    may_manage = access.on_platform(Permission.PLATFORM_TEAMS_MANAGE)

    @router.get("")
    async def list_teams(
        visit: Annotated[Visit, access.on_platform(Permission.PLATFORM_SETTINGS_READ)], are_test_teams: bool = False
    ) -> list[rows.TeamLine]:
        return await rows.list_teams(visit.connection, are_test_teams=are_test_teams)

    @router.post("", status_code=201)
    async def create_team(visit: Annotated[Visit, may_manage], form: NewTeam) -> Created:
        return Created(id=await teams.add_team(visit, form.slug, form.name))

    @router.put("/{team_id}", status_code=204)
    async def change_team(visit: Annotated[Visit, may_manage], team_id: UUID, form: TeamForm) -> None:
        await teams.change_team(visit, team_id, form.name, is_disabled=form.is_disabled)

    @router.put("/{team_id}/admins/{person_id}", status_code=204)
    async def assign_admin(
        visit: Annotated[Visit, access.on_platform(Permission.PLATFORM_TEAM_ADMINS_ASSIGN)],
        team_id: UUID,
        person_id: UUID,
    ) -> None:
        await teams.assign_admin(visit, team_id, person_id)

    @router.put("/{team_id}/caps/{period}", status_code=204)
    async def set_cap(
        visit: Annotated[Visit, access.on_platform(Permission.PLATFORM_BUDGET_CAPS_MANAGE)],
        team_id: UUID,
        period: Period,
        form: Cap,
    ) -> None:
        await teams.set_cap(visit, team_id, period, form.cap_micro_inr)

    return router
