"""Roles and routes that all teams share, for the Platform team."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter

from control_plane.api.forms import Created
from control_plane.api.members import RoleForm
from control_plane.api.person_access import PersonAccess
from control_plane.api.routes import RouteForm
from control_plane.domain.permissions import Permission
from control_plane.repositories import roles as role_rows
from control_plane.repositories import routes as route_rows
from control_plane.services import roles, routes
from control_plane.services.visit import Visit

ALL_TEAMS = None  # the owner of what they share


def create_router(access: PersonAccess) -> APIRouter:
    router = APIRouter(prefix="/api/platform", tags=["for all teams"])
    may_look = access.on_platform(Permission.PLATFORM_SETTINGS_READ)
    may_make_roles = access.on_platform(Permission.PLATFORM_TEAMS_MANAGE)
    may_edit_routes = access.on_platform(Permission.PLATFORM_ROUTES_PREPARE)

    @router.get("/roles")
    async def list_shared_roles(visit: Annotated[Visit, may_look]) -> list[role_rows.RoleInUse]:
        return await role_rows.list_shared_roles(visit.connection)

    @router.post("/roles", status_code=201)
    async def create_shared_role(visit: Annotated[Visit, may_make_roles], form: RoleForm) -> Created:
        return Created(id=await roles.create_role(visit, ALL_TEAMS, form.name, form.permissions))

    @router.put("/roles/{role_id}", status_code=204)
    async def change_shared_role(visit: Annotated[Visit, may_make_roles], role_id: UUID, form: RoleForm) -> None:
        await roles.change_role(visit, ALL_TEAMS, role_id, form.name, form.permissions)

    @router.delete("/roles/{role_id}", status_code=204)
    async def remove_shared_role(visit: Annotated[Visit, may_make_roles], role_id: UUID) -> None:
        await roles.remove_role(visit, ALL_TEAMS, role_id)

    @router.get("/routes")
    async def list_shared_routes(visit: Annotated[Visit, may_look]) -> list[route_rows.Route]:
        return await route_rows.list_shared_routes(visit.connection)

    @router.post("/routes", status_code=201)
    async def create_shared_route(visit: Annotated[Visit, may_edit_routes], form: RouteForm) -> Created:
        return Created(id=await routes.create_route(visit, ALL_TEAMS, form.as_wish()))

    @router.put("/routes/{route_id}", status_code=204)
    async def change_shared_route(visit: Annotated[Visit, may_edit_routes], route_id: UUID, form: RouteForm) -> None:
        await routes.change_route(visit, ALL_TEAMS, route_id, form.as_wish())

    @router.delete("/routes/{route_id}", status_code=204)
    async def remove_shared_route(visit: Annotated[Visit, may_edit_routes], route_id: UUID) -> None:
        await routes.remove_route(visit, ALL_TEAMS, route_id)

    return router
