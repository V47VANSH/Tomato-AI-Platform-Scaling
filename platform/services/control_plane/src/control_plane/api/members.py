"""The people of a team, and its roles."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from control_plane.api.forms import Created, Email, Name
from control_plane.api.person_access import PersonAccess
from control_plane.api.team_access import TeamRules
from control_plane.domain.people import SignedIn
from control_plane.domain.permissions import Permission
from control_plane.repositories import members as member_rows
from control_plane.repositories import roles as role_rows
from control_plane.services import members, roles
from control_plane.services.visit import Visit


class NewMember(BaseModel):
    email: Email
    role_id: UUID


class ChosenRole(BaseModel):
    role_id: UUID


class RoleForm(BaseModel):
    name: Name
    permissions: set[Permission]


class PermissionMeaning(BaseModel):
    name: Permission
    meaning: str
    is_platform: bool  # exists only in the Platform team


def create_router(rules: TeamRules, access: PersonAccess) -> APIRouter:
    router = APIRouter(prefix="/api", tags=["people and roles"])
    team = "/teams/{team_id}"
    may_manage_members = rules.may(Permission.MEMBERS_MANAGE)
    may_manage_roles = rules.may(Permission.ROLES_MANAGE)

    @router.get(f"{team}/members")
    async def list_members(visit: Annotated[Visit, rules.may_look]) -> list[member_rows.Member]:
        return await member_rows.list_members(visit.connection, visit.team_id)

    @router.post(f"{team}/members", status_code=201)
    async def add_member(visit: Annotated[Visit, may_manage_members], form: NewMember) -> Created:
        return Created(id=await members.add_member(visit, form.email, form.role_id))

    @router.put(f"{team}/members/{{person_id}}", status_code=204)
    async def change_role_of_member(
        visit: Annotated[Visit, may_manage_members], person_id: UUID, form: ChosenRole
    ) -> None:
        await members.change_role(visit, person_id, form.role_id)

    @router.delete(f"{team}/members/{{person_id}}", status_code=204)
    async def remove_member(visit: Annotated[Visit, may_manage_members], person_id: UUID) -> None:
        await members.remove_member(visit, person_id)

    @router.get("/permissions")
    async def list_permissions(_: Annotated[SignedIn, access.signed_in()]) -> list[PermissionMeaning]:
        """Every right there is, for the form that makes a role."""
        return [PermissionMeaning(name=one, meaning=one.meaning, is_platform=one.is_platform) for one in Permission]

    @router.get(f"{team}/roles")
    async def list_roles(visit: Annotated[Visit, rules.may_look]) -> list[role_rows.RoleInUse]:
        return await role_rows.list_roles(visit.connection, visit.team_id)

    @router.post(f"{team}/roles", status_code=201)
    async def create_role(visit: Annotated[Visit, may_manage_roles], form: RoleForm) -> Created:
        return Created(id=await roles.create_role(visit, visit.team_id, form.name, form.permissions))

    @router.put(f"{team}/roles/{{role_id}}", status_code=204)
    async def change_role(visit: Annotated[Visit, may_manage_roles], role_id: UUID, form: RoleForm) -> None:
        await roles.change_role(visit, visit.team_id, role_id, form.name, form.permissions)

    @router.delete(f"{team}/roles/{{role_id}}", status_code=204)
    async def remove_role(visit: Annotated[Visit, may_manage_roles], role_id: UUID) -> None:
        await roles.remove_role(visit, visit.team_id, role_id)

    return router
