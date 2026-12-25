"""Servers with tools for models. Any team can add one, and a second person of the Platform team approves its tools."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field, SecretStr, StringConstraints

from control_plane.api.forms import Created, Slug
from control_plane.api.person_access import PersonAccess
from control_plane.api.provider_accounts import NewDataLevel, Note, SecretsForm, Switch, Text
from control_plane.api.team_access import TeamRules
from control_plane.domain.known_tool_servers import KnownServer
from control_plane.domain.openapi import LONGEST_DOCUMENT
from control_plane.domain.permissions import Permission
from control_plane.domain.provider_accounts import DataLevel
from control_plane.domain.tools import MOST_TOOLS, Marks, NewServer, SignInKind, ToolName
from control_plane.repositories import tool_servers as rows
from control_plane.repositories.tool_servers import Found, ToolServer
from control_plane.services import tool_servers as servers
from control_plane.services.access import look_as
from control_plane.services.outside import OurClient
from control_plane.services.tool_servers import ToolSecrets, ToolServers
from control_plane.services.visit import Visit

Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]


class ToolSecretsForm(SecretsForm):
    """client: who we are where people sign in, if somebody had to register us there. An empty id removes it."""

    client_id: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None
    client_secret: Annotated[SecretStr, Field(max_length=2000)] | None = None

    def read_all(self) -> ToolSecrets:
        secret = "" if self.client_secret is None else self.client_secret.get_secret_value()
        client = None if self.client_id is None else OurClient(self.client_id, secret)
        return ToolSecrets(**vars(self.read_secrets()), client=client)


class ToolServerForm(ToolSecretsForm):
    url: Text
    data_level: DataLevel = "internal"
    sign_in: SignInKind = "key"

    def read(self) -> NewServer:
        return NewServer(url=self.url, data_level=self.data_level, header_names=[], sign_in=self.sign_in)


class ResultLevel(BaseModel):
    result_level: DataLevel | None  # null: nobody has said it


Document = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=LONGEST_DOCUMENT)]


class NewToolServerForm(ToolServerForm):
    name: Slug  # for a team, its own name is put in front
    url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] = ""  # empty: what the document says
    description: Description = ""
    document: Document | None = None  # OpenAPI, in JSON or YAML, for an ordinary web service


class NewDocument(BaseModel):
    document: Document


class ChosenTool(BaseModel):
    tool_id: UUID
    name: Annotated[ToolName, Field(max_length=64)]  # that it has in this virtual server


class VirtualServerForm(BaseModel):
    description: Description = ""
    tools: Annotated[list[ChosenTool], Field(min_length=1, max_length=MOST_TOOLS)]

    def read_tools(self) -> dict[UUID, str]:
        return {tool.tool_id: tool.name for tool in self.tools}


class NewVirtualServerForm(VirtualServerForm):
    name: Slug


def create_router(rules: TeamRules, access: PersonAccess, service: ToolServers, known: list[KnownServer]) -> APIRouter:
    router = APIRouter(prefix="/api", tags=["tool servers"])
    may_prepare = rules.may(Permission.TOOLS_PREPARE)
    may_manage = rules.may(Permission.TOOLS_MANAGE)
    one = "/teams/{team_id}/tool-servers/{server_id}"

    @router.get("/teams/{team_id}/tool-servers")
    async def list_tool_servers(visit: Annotated[Visit, rules.may_look]) -> list[ToolServer]:
        """Those of this team, and those of others of which it knows at least one tool."""
        return await rows.list_of_team(visit.connection, look_as(visit))

    @router.post("/teams/{team_id}/tool-servers", status_code=201)
    async def add_tool_server(visit: Annotated[Visit, may_prepare], form: NewToolServerForm) -> Created:
        """Then look what it can do, choose tools, and ask for their approval."""
        server_id = await service.add(visit, form.name, form.description, form.read(), form.read_all(), form.document)
        return Created(id=server_id)

    @router.put(one, status_code=204)
    async def change_tool_server(visit: Annotated[Visit, may_prepare], server_id: UUID, form: ToolServerForm) -> None:
        """Until it is approved."""
        await service.change(visit, server_id, form.read(), form.read_all())

    @router.post(f"{one}/look")
    async def look_at_tool_server(visit: Annotated[Visit, may_prepare], server_id: UUID) -> Found:
        """Ask it for its tools. Whether that worked is in the server itself, in the field "problem"."""
        return await service.look(visit, server_id)

    @router.put(f"{one}/document")
    async def replace_openapi_document(
        visit: Annotated[Visit, may_prepare], server_id: UUID, form: NewDocument
    ) -> Found:
        """For an ordinary web service, which cannot be asked for its tools."""
        return await servers.replace_document(visit, server_id, form.document)

    @router.get("/teams/{team_id}/known-tool-servers")
    async def list_known_tool_servers(_: Annotated[Visit, rules.may_look]) -> list[KnownServer]:
        """Well known ones, so that nobody has to look up an address."""
        return known

    @router.put(f"{one}/tools/{{tool_id}}", status_code=204)
    async def mark_tool(visit: Annotated[Visit, may_prepare], server_id: UUID, tool_id: UUID, form: Marks) -> None:
        """Stricter counts at once. Looser, or other words for the model, needs a second person again."""
        await servers.mark_tool(visit, server_id, tool_id, form)

    @router.post(f"{one}/approval", status_code=201)
    async def ask_for_tools(visit: Annotated[Visit, may_prepare], server_id: UUID, form: Note) -> Created:
        """For the server and all its tools that are on and not approved yet."""
        return Created(id=await servers.ask_for_approval(visit, server_id, form.note))

    @router.put(f"{one}/secrets", status_code=204)
    async def replace_tool_server_secrets(
        visit: Annotated[Visit, may_manage], server_id: UUID, form: ToolSecretsForm
    ) -> None:
        """Its key and its headers, also after the approval."""
        await service.replace_secrets(visit, server_id, form.read_all())

    @router.put(f"{one}/switch", status_code=204)
    async def switch_tool_server(visit: Annotated[Visit, may_manage], server_id: UUID, form: Switch) -> None:
        """With all its tools."""
        await servers.switch(visit, server_id, enabled=form.enabled)

    @router.put(f"{one}/result-level", status_code=204)
    async def set_tool_result_level(visit: Annotated[Visit, may_manage], server_id: UUID, form: ResultLevel) -> None:
        """How sensitive its answers are. From then on, only models that may read them get them."""
        await servers.set_result_level(visit, server_id, form.result_level)

    @router.delete(one, status_code=204)
    async def remove_tool_server(visit: Annotated[Visit, may_manage], server_id: UUID) -> None:
        """With its tools, and with everybody's access to them."""
        await servers.remove(visit, server_id)

    @router.post("/teams/{team_id}/virtual-servers", status_code=201)
    async def add_virtual_server(visit: Annotated[Visit, may_prepare], form: NewVirtualServerForm) -> Created:
        """A choice of tools that this team has got, under one address. It needs no approval of its own."""
        return Created(id=await servers.add_virtual(visit, form.name, form.description, form.read_tools()))

    @router.put("/teams/{team_id}/virtual-servers/{server_id}", status_code=204)
    async def change_virtual_server(
        visit: Annotated[Visit, may_prepare], server_id: UUID, form: VirtualServerForm
    ) -> None:
        await servers.change_virtual(visit, server_id, form.description, form.read_tools())

    # The Platform team, for the servers of all teams.

    may_approve = access.on_platform(Permission.PLATFORM_TOOLS_APPROVE)
    of_team = "/platform/teams/{team_id}/tool-servers/{server_id}"

    @router.get("/platform/tool-servers")
    async def list_all_tool_servers(
        visit: Annotated[Visit, access.on_platform(Permission.PLATFORM_SETTINGS_READ)],
    ) -> list[ToolServer]:
        return await rows.list_of_all_teams(visit.connection, look_as(visit))

    @router.put(f"{of_team}/data-level", status_code=204)
    async def set_tool_server_data_level(
        visit: Annotated[Visit, may_approve], team_id: UUID, server_id: UUID, form: NewDataLevel
    ) -> None:
        """The most sensitive data that may be sent there. After the approval no team can raise it itself."""
        await servers.set_data_level(visit, server_id, team_id, form.data_level)

    @router.delete(f"{of_team}/approval", status_code=204)
    async def take_back_tool_approval(visit: Annotated[Visit, may_approve], team_id: UUID, server_id: UUID) -> None:
        """From now on nobody can use its tools, until a second person has approved them again."""
        await servers.take_back_approval(visit, server_id, team_id)

    return router
