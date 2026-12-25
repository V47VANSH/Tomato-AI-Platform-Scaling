"""The applications of a team. Each of their keys belongs to one."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter
from pydantic import AfterValidator, BaseModel, Field

from control_plane.api.forms import Created, Slug
from control_plane.api.team_access import TeamRules
from control_plane.domain.networks import read_network
from control_plane.domain.permissions import Permission
from control_plane.domain.provider_accounts import DataLevel
from control_plane.repositories import applications as rows
from control_plane.services import applications
from control_plane.services.visit import Visit

Description = Annotated[str, Field(max_length=500)]


class NewApplication(BaseModel):
    name: Slug
    description: Description = ""
    owner_id: UUID | None = None  # who answers for it


class ApplicationForm(BaseModel):
    description: Description
    owner_id: UUID | None
    is_disabled: bool
    is_limited: bool  # it gets only what the team has chosen for it by name
    data_level: DataLevel | None  # its requests are at least so sensitive. None: nobody has chosen


class NetworksForm(BaseModel):
    networks: Annotated[list[Annotated[str, AfterValidator(read_network)]], Field(max_length=20)]


def create_router(rules: TeamRules) -> APIRouter:
    router = APIRouter(prefix="/api/teams/{team_id}/applications", tags=["applications"])
    may_manage = rules.may(Permission.APPLICATION_KEYS_MANAGE)

    @router.get("")
    async def list_applications(visit: Annotated[Visit, rules.may_look]) -> list[rows.Application]:
        return await rows.list_applications(visit.connection, visit.team_id)

    @router.post("", status_code=201)
    async def create_application(visit: Annotated[Visit, may_manage], form: NewApplication) -> Created:
        made = await applications.create_application(visit, form.name, form.description, form.owner_id)
        return Created(id=made)

    @router.put("/{application_id}", status_code=204)
    async def change_application(
        visit: Annotated[Visit, may_manage], application_id: UUID, form: ApplicationForm
    ) -> None:
        """Switched off: none of its keys works, within a second. Switched on again: they work as before."""
        await applications.change_application(
            visit,
            application_id,
            form.description,
            form.owner_id,
            is_disabled=form.is_disabled,
            is_limited=form.is_limited,
            data_level=form.data_level,
        )

    @router.put("/{application_id}/networks", status_code=204)
    async def set_networks(visit: Annotated[Visit, may_manage], application_id: UUID, form: NetworksForm) -> None:
        """Its keys work only from there, within a second. An empty list: from everywhere."""
        await applications.set_networks(visit, application_id, form.networks)

    return router
