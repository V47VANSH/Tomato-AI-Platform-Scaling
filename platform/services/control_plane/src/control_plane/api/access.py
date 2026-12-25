"""What a team can use, and who may use it."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter
from pydantic import AwareDatetime, BaseModel, Field, StringConstraints

from control_plane.api.forms import Created
from control_plane.api.team_access import TeamRules
from control_plane.domain.permissions import Permission
from control_plane.domain.things import May, Receiver
from control_plane.repositories import access as rows
from control_plane.repositories.access import Grant, OtherTeam, Thing
from control_plane.services import access
from control_plane.services.access import GrantWish
from control_plane.services.visit import Visit

Days = Annotated[int, Field(ge=1, le=366)]
Words = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class AccessList(BaseModel):
    thing: Thing
    is_kept_itself: bool  # False with "is_kept": its whole box is kept
    grants: list[Grant]


class NewGrant(BaseModel):
    may: May = "use"
    to_kind: Receiver
    to_team_id: UUID | None = None  # None: this team. Only the team that owns a thing can share it with others
    to_id: UUID | None = None  # of a role, person or application
    ends_at: AwareDatetime | None = None


class Switches(BaseModel):
    is_kept: bool  # in this team, only those have it whom somebody chooses
    is_listed: bool  # other teams may see that it exists, and ask for it


class AccessWish(BaseModel):
    thing_id: UUID
    application_id: UUID | None = None  # None: for whoever asks
    days: Days | None = None  # None: for good
    note: Words


def create_router(rules: TeamRules) -> APIRouter:
    router = APIRouter(prefix="/api/teams/{team_id}", tags=["access"])
    # Whoever may manage only this one thing has no right of their role for it, so the service decides.
    may_belong = rules.may_belong

    @router.get("/things")
    async def list_things(visit: Annotated[Visit, may_belong]) -> list[Thing]:
        """Everything that this team knows about: what I may use, why and until when, and what I can ask for."""
        return await rows.list_things(visit.connection, access.look_as(visit))

    @router.get("/things/{thing_id}/access")
    async def read_access_list(visit: Annotated[Visit, may_belong], thing_id: UUID) -> AccessList:
        thing = await access.find_thing(visit, thing_id)
        return AccessList(
            thing=thing,
            is_kept_itself=await rows.is_kept_itself(visit.connection, visit.team_id, thing_id),
            grants=await rows.list_grants(visit.connection, visit.team_id, thing_id),
        )

    @router.post("/things/{thing_id}/access", status_code=201)
    async def give_access(visit: Annotated[Visit, may_belong], thing_id: UUID, form: NewGrant) -> Created:
        wish = GrantWish(form.may, form.to_kind, form.to_team_id, form.to_id, form.ends_at)
        return Created(id=await access.give(visit, thing_id, wish))

    @router.put("/things/{thing_id}/access", status_code=204)
    async def switch_access(visit: Annotated[Visit, may_belong], thing_id: UUID, form: Switches) -> None:
        await access.switch(visit, thing_id, is_kept=form.is_kept, is_listed=form.is_listed)

    @router.delete("/things/{thing_id}/access/{grant_id}", status_code=204)
    async def take_access_back(visit: Annotated[Visit, may_belong], thing_id: UUID, grant_id: UUID) -> None:
        await access.take_back(visit, thing_id, grant_id)

    @router.get("/other-teams")
    async def list_other_teams(visit: Annotated[Visit, rules.may(Permission.ACCESS_MANAGE)]) -> list[OtherTeam]:
        """Their names, because one cannot share a thing with a team without naming it."""
        return [team for team in await rows.list_teams(visit.connection) if team.id != visit.team_id]

    @router.post("/change-requests/access", status_code=201)
    async def ask_for_access(visit: Annotated[Visit, may_belong], form: AccessWish) -> Created:
        return Created(id=await access.ask(visit, form.thing_id, form.application_id, form.days, form.note))

    return router
