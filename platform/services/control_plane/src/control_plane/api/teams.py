"""One team: what its pages show at the top, and what this person may do in it."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from control_plane.api.team_access import TeamRules
from control_plane.domain.permissions import Permission
from control_plane.repositories import teams as rows
from control_plane.services.visit import Visit


class Frame(BaseModel):
    team: rows.Team
    role: str | None  # None: they do not belong to the team, and only look
    permissions: list[Permission]
    admins_from_the_platform: list[rows.AdminFromThePlatform]


def create_router(rules: TeamRules) -> APIRouter:
    router = APIRouter(prefix="/api/teams/{team_id}", tags=["team"])

    @router.get("")
    async def show_team(visit: Annotated[Visit, rules.may_look], team_id: UUID) -> Frame:
        role = await rows.read_role_name(visit.connection, team_id, visit.person.id)
        # The platform can make anybody an admin of any team. That cannot be prevented, so the team's admins are told.
        is_told = visit.access.allows(Permission.MEMBERS_MANAGE)
        return Frame(
            team=await rows.read_team(visit.connection, team_id),
            role=role,
            permissions=sorted(Permission(name) for name in visit.access.permissions),
            admins_from_the_platform=await rows.list_admins_from_the_platform(visit.connection, team_id)
            if is_told
            else [],
        )

    return router
