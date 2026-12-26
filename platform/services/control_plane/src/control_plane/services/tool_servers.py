"""Tool servers of a team: add one, look what it can do, choose tools, and ask a second person to approve them.

What is approved stays as it was. When a server changes a tool, or somebody here makes it looser, that tool waits for a
decision again, and until then nobody can use it.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from control_plane.domain.change_requests import NewTools
from control_plane.domain.openapi import read_service
from control_plane.domain.problems import Conflict, Invalid, NeedsSecondPerson, NotFound
from control_plane.domain.provider_accounts import DataLevel, name_in_company
from control_plane.domain.tools import FoundTool, Look, Marks, NewServer, ServerKind, Tool, is_looser, sort_out
from control_plane.repositories import change_requests as requests
from control_plane.repositories import teams, tool_sign_ins
from control_plane.repositories import tool_servers as rows
from control_plane.repositories.tool_servers import SealedKeys, State
from control_plane.services.outside import OurClient, Outside, Secrets
from control_plane.services.visit import Visit


class ToolGateway(Protocol):
    """It alone opens keys and connects to tool servers. See clients/tool_gateway.py."""

    async def look(self, url: str, keys: SealedKeys, sign_in: str | None = None) -> Look: ...


@dataclass(frozen=True)
class ToolSecrets(Secrets):
    client: OurClient | None = None  # for signing in there. None: as before

    def describe(self) -> dict[str, object]:
        about_client = {} if self.client is None else {"has_client": self.client.id != ""}
        return super().describe() | about_client


class ToolServers:
    def __init__(self, outside: Outside, gateway: ToolGateway) -> None:
        self._outside = outside
        self._gateway = gateway

    async def add(
        self, visit: Visit, name: str, description: str, wish: NewServer, secrets: ToolSecrets, document: str | None
    ) -> UUID:
        """document: OpenAPI, for an ordinary web service. Without it, the next step is to look what it can do."""
        service = read_service(document) if document else None
        if service and wish.sign_in == "person":
            raise Invalid("People can only sign in themselves at a server that speaks MCP.")
        if service and not wish.url:
            wish = wish.model_copy(update={"url": service.address})
        name = await choose_name(visit, name)
        wish = wish.model_copy(
            update={"url": await self._outside.check_address(wish.url), "header_names": sorted(secrets.headers or {})}
        )
        keys = SealedKeys(
            self._outside.seal(secrets.credential, wish.url),
            self._outside.seal_headers(secrets.headers, wish.url),
            self._outside.seal_client(secrets.client, wish.url),
        )
        kind: ServerKind = "openapi" if service else "remote"
        server_id = await rows.add(
            visit.connection, visit.team_id, visit.person.id, name, description, wish, keys, kind
        )
        after = {"name": name, "description": description, **wish.model_dump(), **secrets.describe()}
        await visit.record("tool.server_added", "tool_servers", server_id, after=after)
        if service:
            await note_tools(visit, server_id, name, service.tools, service.left_out)
        return server_id

    async def change(self, visit: Visit, server_id: UUID, wish: NewServer, secrets: ToolSecrets) -> None:
        """Until it is approved."""
        old = await find_remote(visit, server_id)
        if old.is_approved:
            raise Conflict("It is approved as it is, so it cannot become something else. Please add a new one.")
        check_nobody_decides(old)
        wish = wish.model_copy(update={"url": await self._outside.check_address(wish.url)})
        keeps_key = secrets.credential is None and old.has_credential
        keeps_headers = secrets.headers is None and bool(old.header_names)
        keeps_client = secrets.client is None and old.has_client
        if wish.url != old.url and (keeps_key or keeps_headers or keeps_client):
            raise Invalid("The address is another one now. Please enter its keys and headers again.")
        if old.kind == "openapi" and wish.sign_in == "person":
            raise Invalid("People can only sign in themselves at a server that speaks MCP.")
        await rows.change(visit.connection, server_id, wish, visit.person.id)
        await self._store(visit, server_id, secrets, wish.url)
        before = {"name": old.name, "url": old.url, "data_level": old.data_level}
        after = {"name": old.name, **wish.model_dump(exclude={"header_names"}), **secrets.describe()}
        await visit.record("tool.server_changed", "tool_servers", server_id, before=before, after=after)

    async def replace_secrets(self, visit: Visit, server_id: UUID, secrets: ToolSecrets) -> None:
        """Also after the approval, because keys run out. The address stays the same."""
        old = await find_remote(visit, server_id)
        await self._store(visit, server_id, secrets, old.url or "")
        after = {"name": old.name, **secrets.describe()}
        await visit.record("tool.credential_replaced", "tool_servers", server_id, after=after)

    async def look(self, visit: Visit, server_id: UUID) -> rows.Found:
        """Ask the server for its tools. New ones are off, and changed ones have to be approved again."""
        server = await find_remote(visit, server_id)
        check_nobody_decides(server)
        if server.kind == "openapi":
            raise Conflict("It cannot tell us what it can do. Please give us its new OpenAPI document.")
        sign_in = None
        if server.sign_in == "person":
            sign_in = await tool_sign_ins.read(visit.connection, server_id, visit.person.id)
            if sign_in is None:
                raise Conflict(
                    "Everybody signs in there themselves. Please sign in first, so that we can look for you."
                )
        keys = await rows.read_keys(visit.connection, server_id)
        look = await self._gateway.look(server.url or "", keys, sign_in)
        if look.problem:
            await rows.note_problem(visit.connection, server_id, look.problem)
            return rows.Found(new=[], changed=[], gone=[])
        tools, left_out = sort_out(look.tools)
        return await note_tools(visit, server_id, server.name, tools, left_out)

    async def _store(self, visit: Visit, server_id: UUID, secrets: ToolSecrets, address: str) -> None:
        if secrets.credential is not None:
            sealed = self._outside.seal(secrets.credential, address)
            await rows.set_credential(visit.connection, server_id, sealed)
        if secrets.headers is not None:
            sealed = self._outside.seal_headers(secrets.headers, address)
            await rows.set_headers(visit.connection, server_id, sorted(secrets.headers), sealed)
        if secrets.client is not None:
            await rows.set_client(visit.connection, server_id, self._outside.seal_client(secrets.client, address))


async def replace_document(visit: Visit, server_id: UUID, document: str) -> rows.Found:
    """The same as looking again, for an ordinary web service."""
    server = await find_remote(visit, server_id)
    check_nobody_decides(server)
    if server.kind != "openapi":
        raise Conflict("This server tells us itself what it can do. Look again instead.")
    service = read_service(document)
    return await note_tools(visit, server_id, server.name, service.tools, service.left_out)


async def note_tools(
    visit: Visit, server_id: UUID, name: str, tools: list[FoundTool], left_out: list[str]
) -> rows.Found:
    """New ones are off, and changed ones have to be approved again."""
    more = f" and {len(left_out) - 10} more" if len(left_out) > 10 else ""
    problem = f"We cannot take these: {', '.join(left_out[:10])}{more}." if left_out else ""
    await rows.note_problem(visit.connection, server_id, problem)
    found = await rows.save_tools(visit.connection, server_id, tools, visit.person.id)
    if found.new or found.changed or found.gone:
        after = {"name": name, **found.model_dump()}
        await visit.record("tool.server_looked_at", "tool_servers", server_id, after=after)
    return found


async def mark_tool(visit: Visit, server_id: UUID, tool_id: UUID, marks: Marks) -> None:
    """Stricter counts at once. Looser, or other words for the model, needs a second person again."""
    server = await find_remote(visit, server_id)
    check_nobody_decides(server)
    old = await rows.lock_tool(visit.connection, server_id, tool_id)
    if old is None:
        raise NotFound("There is no such tool.")
    ends_approval = is_looser(marks, old.marks)
    await rows.mark_tool(visit.connection, tool_id, marks, visit.person.id, ends_approval=ends_approval)
    name = f"{server.name}/{old.name}"
    before = {"name": name, **old.marks.model_dump(), "is_approved": old.is_approved}
    after = {"name": name, **marks.model_dump(), "is_approved": old.is_approved and not ends_approval}
    await visit.record("tool.changed", "tools", tool_id, before=before, after=after)


async def switch(visit: Visit, server_id: UUID, *, enabled: bool) -> None:
    """With a server, all its tools are on or off. Gateways know it within a second."""
    old = await find(visit, server_id)
    await rows.switch(visit.connection, server_id, enabled=enabled)
    before, after = ({"name": old.name, "enabled": value} for value in (old.enabled, enabled))
    await visit.record("tool.server_changed", "tool_servers", server_id, before=before, after=after)


async def remove(visit: Visit, server_id: UUID) -> None:
    """With its tools, and with everybody's access to them."""
    old = await find(visit, server_id)
    check_nobody_decides(old)
    await rows.remove(visit.connection, server_id)
    before = {"name": old.name, "kind": old.kind, "url": old.url}
    await visit.record("tool.server_removed", "tool_servers", server_id, before=before)


async def ask_for_approval(visit: Visit, server_id: UUID, note: str) -> UUID:
    """For the tools that are switched on. Nobody can change them while somebody decides."""
    server = await find_remote(visit, server_id)
    tools = await rows.read_waiting_tools(visit.connection, server_id)
    if not tools:
        raise Conflict("Please switch on the tools that you need first. Those that are on are approved already.")
    proposal = describe_for_approval(server_id, server, tools)
    request_id = await requests.add_request(visit.connection, visit.team_id, visit.person.id, proposal, note)
    if request_id is None:
        raise Conflict("Somebody asked for this already, and nobody has decided yet.")
    after = {**proposal.model_dump(mode="json"), "note": note}
    await visit.record("request.created", "change_requests", request_id, after=after)
    return request_id


def describe_for_approval(server_id: UUID, server: State, tools: Mapping[UUID, Tool]) -> NewTools:
    return NewTools(
        server_id=server_id,
        name=server.name,
        is_new=not server.is_approved,
        url=server.url or "",
        data_level=server.data_level,
        header_names=server.header_names,
        sign_in=server.sign_in,
        tools=list(tools.values()),
    )


async def set_result_level(visit: Visit, server_id: UUID, result_level: DataLevel | None) -> None:
    """At any time: whose server it is knows best what is behind it."""
    old = await find_remote(visit, server_id)
    await rows.set_result_level(visit.connection, server_id, result_level)
    before, after = ({"name": old.name, "result_level": level} for level in (old.result_level, result_level))
    await visit.record("tool.server_changed", "tool_servers", server_id, before=before, after=after)


# Virtual servers


async def add_virtual(visit: Visit, name: str, description: str, tools: Mapping[UUID, str]) -> UUID:
    """tools: each with the name that it has there."""
    name = await choose_name(visit, name)
    await check_choice(visit, tools)
    server_id = await rows.add(
        visit.connection, visit.team_id, visit.person.id, name, description, None, SealedKeys(), "virtual"
    )
    await rows.choose_tools(visit.connection, server_id, tools)
    after = {"name": name, "description": description, "tools": sorted(tools.values())}
    await visit.record("tool.server_added", "tool_servers", server_id, after=after)
    return server_id


async def change_virtual(visit: Visit, server_id: UUID, description: str, tools: Mapping[UUID, str]) -> None:
    old = await find(visit, server_id)
    if old.kind != "virtual":
        raise NotFound("There is no such virtual MCP server.")
    await check_choice(visit, tools)
    await rows.describe(visit.connection, server_id, description)
    await rows.choose_tools(visit.connection, server_id, tools)
    before = {"name": old.name, "description": old.description}
    after = {"name": old.name, "description": description, "tools": sorted(tools.values())}
    await visit.record("tool.server_changed", "tool_servers", server_id, before=before, after=after)


async def check_choice(visit: Visit, tools: Mapping[UUID, str]) -> None:
    """Whoever may use the virtual server gets these tools, so the team itself must have them."""
    if len(set(tools.values())) != len(tools):
        raise Invalid("Two of these tools have the same name. Please give one of them another name.")
    if len(await rows.find_usable(visit.connection, visit.team_id, list(tools))) != len(tools):
        raise NotFound("Your team as a whole does not have all of these tools.")


# What only the Platform team does, for the servers of all teams.


async def approve_or_refuse(visit: Visit, wish: NewTools, team_id: UUID, *, is_approved: bool) -> None:
    """What a decision does. team_id: who asked."""
    server = await find(visit, wish.server_id, team_id)
    tools = await rows.read_waiting_tools(visit.connection, wish.server_id)
    if not is_approved:
        await rows.refuse(visit.connection, list(tools))
        return
    if await rows.has_prepared(visit.connection, wish.server_id, list(tools), visit.person.id):
        raise NeedsSecondPerson("You prepared this yourself, so somebody else has to decide.")
    if describe_for_approval(wish.server_id, server, tools) != wish:
        raise Conflict("Something changed after they asked, so this is not what you see. Refuse it instead.")
    await rows.approve(visit.connection, wish.server_id, list(tools), visit.person.id)


async def take_back_approval(visit: Visit, server_id: UUID, team_id: UUID) -> None:
    """From now on nobody can use it, until a second person has approved it again."""
    old = await find(visit, server_id, team_id)
    if old.kind == "virtual" or not old.is_approved:
        raise Conflict("It is not approved.")
    await rows.take_back_approval(visit.connection, server_id)
    before, after = ({"name": old.name, "is_approved": value} for value in (True, False))
    action = "tool.approval_taken_back"
    await visit.record(action, "tool_servers", server_id, before=before, after=after, team=team_id)


async def set_data_level(visit: Visit, server_id: UUID, team_id: UUID, data_level: DataLevel) -> None:
    old = await find(visit, server_id, team_id)
    await rows.set_data_level(visit.connection, server_id, data_level)
    before, after = ({"name": old.name, "data_level": level} for level in (old.data_level, data_level))
    await visit.record("tool.server_changed", "tool_servers", server_id, before=before, after=after, team=team_id)


async def choose_name(visit: Visit, name: str) -> str:
    """It is part of an address for the whole company, so the name of the team comes first."""
    team = await teams.read_team(visit.connection, visit.team_id)
    name = name_in_company(team.slug, name, is_platform=team.is_platform)
    if await rows.is_name_taken(visit.connection, name):
        raise Conflict(f'"{name}" is the name of another MCP server or of a team already.')
    return name


async def find(visit: Visit, server_id: UUID, team_id: UUID | None = None) -> State:
    """Nobody else can change it until this visit is over. team_id: whose server. None: that of the visited team."""
    server = await rows.lock(visit.connection, server_id, team_id or visit.team_id)
    if server is None:
        raise NotFound("There is no such MCP server.")
    return server


async def find_remote(visit: Visit, server_id: UUID) -> State:
    server = await find(visit, server_id)
    if server.kind == "virtual":
        raise NotFound("A virtual MCP server has no tools of its own.")
    return server


def check_nobody_decides(server: State) -> None:
    if server.is_waiting:
        raise Conflict("Somebody is asked to approve it as it is. Withdraw that request first.")
