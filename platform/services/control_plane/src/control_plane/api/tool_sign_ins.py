"""Signing in at a tool server with one's own account there. Everybody does it for themselves."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from control_plane.api.service_access import ServiceAccess
from control_plane.api.team_access import TeamRules
from control_plane.domain.permissions import Permission
from control_plane.domain.tools import SignInStep
from control_plane.services.tool_sign_ins import ToolSignIns
from control_plane.services.visit import Visit


class WhereToSignIn(BaseModel):
    address: str  # the browser goes there now


class ComingBack(BaseModel):
    """What the other side has put into the address of our page."""

    state: Annotated[str, Field(min_length=1, max_length=200)]
    code: Annotated[str, Field(min_length=1, max_length=5000)]
    issuer: Annotated[str, Field(max_length=2000)] = ""


class SignedInAt(BaseModel):
    server_id: UUID


def create_router(rules: TeamRules, service: ToolSignIns) -> APIRouter:
    router = APIRouter(prefix="/api/teams/{team_id}", tags=["tool servers"])
    may_use = rules.may(Permission.TOOLS_USE)

    @router.post("/tool-servers/{server_id}/sign-in")
    async def begin_tool_sign_in(visit: Annotated[Visit, may_use], server_id: UUID) -> WhereToSignIn:
        """Ten minutes are left to come back."""
        return WhereToSignIn(address=await service.begin(visit, server_id))

    @router.post("/tool-sign-ins")
    async def finish_tool_sign_in(visit: Annotated[Visit, may_use], form: ComingBack) -> SignedInAt:
        return SignedInAt(server_id=await service.finish(visit, form.state, form.code, form.issuer))

    @router.delete("/tool-servers/{server_id}/sign-in", status_code=204)
    async def sign_out_of_tool_server(visit: Annotated[Visit, may_use], server_id: UUID) -> None:
        """Only here. At the other side the permission stays, and can be taken back there."""
        await service.sign_out(visit, server_id)

    return router


class Whose(BaseModel):
    server_id: UUID
    person_id: UUID


def create_internal_router(service: ToolSignIns, access: ServiceAccess) -> APIRouter:
    router = APIRouter(dependencies=[Depends(access.only("gateway"))])

    @router.post("/internal/tool-sign-in")
    async def give_sign_in(whose: Whose) -> SignInStep:
        """When a person calls a tool. Without one, "sealed" is empty."""
        return await service.find_for_gateway(whose.server_id, whose.person_id)

    return router
