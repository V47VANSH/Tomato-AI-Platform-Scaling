"""Servers with tools, and the virtual ones that teams put together from them."""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.provider_accounts import DataLevel
from control_plane.domain.tools import (
    OUR_OWN_SERVER,
    Effect,
    FoundTool,
    Marks,
    NewServer,
    ServerKind,
    ServiceCall,
    SignInKind,
    Tool,
)
from control_plane.repositories.access import Viewer


class ToolInServer(BaseModel):
    id: UUID
    name: str  # what a model calls
    description: str  # in the words of the server. For a virtual one: what the model reads
    own_description: str | None  # ours, which the model reads instead
    input_schema: dict[str, Any] | None  # None: this team cannot see it
    call: ServiceCall | None  # None: its server speaks MCP
    says_effect: Effect | None  # what the server claims
    effect: Effect | None
    needs_approval: bool
    enabled: bool
    is_gone: bool  # the server does not have it any more
    is_approved: bool
    has_team: bool  # False: this team does not have it, or only some of its people
    is_mine: bool  # whoever is asking may use it now


class ToolServer(BaseModel):
    id: UUID
    team_id: UUID  # whose it is
    team: str
    is_ours: bool
    name: str  # part of its address at the gateway
    description: str
    kind: ServerKind
    url: str | None  # None: a virtual one, or that of another team
    data_level: DataLevel  # the most sensitive data that may be sent there
    result_level: DataLevel | None  # how sensitive its answers are. None: nobody has said it
    header_names: list[str]  # the values are never shown
    has_credential: bool
    sign_in: SignInKind
    has_client: bool  # somebody has registered us there and typed in who we are
    is_signed_in: bool  # whoever is asking
    enabled: bool
    is_approved: bool
    preparer: str | None
    waiting_request: UUID | None  # asks for the approval of whatever is not approved yet
    looked_at: datetime | None  # when we last asked it for its tools
    problem: str  # why that did not work. Empty: it did
    tools: list[ToolInServer]


@dataclass(frozen=True)
class State:
    """What decides whether a server can be changed."""

    name: str
    description: str
    kind: ServerKind
    url: str | None
    has_credential: bool
    header_names: list[str]
    data_level: DataLevel
    result_level: DataLevel | None
    sign_in: SignInKind
    has_client: bool
    enabled: bool
    is_approved: bool
    is_waiting: bool  # somebody has asked for its approval, and nobody has decided yet


@dataclass(frozen=True)
class SealedKeys:
    credential: str | None = None
    headers: str | None = None
    client: str | None = None


# sees_all: the Platform team also sees where the servers of others are.
READ = """
WITH known (id) AS MATERIALIZED (SELECT control.known_things(:team_id)),
opened AS MATERIALIZED (SELECT thing_id FROM control.opened_things(:team_id)),
mine AS MATERIALIZED (SELECT thing_id FROM control.usable_things(:team_id, :role_id, :person_id)),
listed AS (
  SELECT server_id, id, name, description, own_description, input_schema, call, says_effect, effect, needs_approval,
    enabled, is_gone, is_approved, id IN (SELECT thing_id FROM opened) AS has_team,
    id IN (SELECT thing_id FROM mine) AS is_mine
  FROM control.tools
  WHERE :sees_all OR id IN (SELECT id FROM known)
  UNION ALL
  SELECT chosen.server_id, chosen.tool_id, chosen.name, coalesce(tools.own_description, tools.description, ''), NULL,
    tools.input_schema, tools.call, tools.says_effect, tools.effect, coalesce(tools.needs_approval, false),
    coalesce(tools.enabled, true), coalesce(tools.is_gone, false), coalesce(tools.is_approved, true),
    chosen.server_id IN (SELECT thing_id FROM opened)
      AND (servers.team_id <> :team_id OR chosen.tool_id IN (SELECT thing_id FROM opened)),
    chosen.server_id IN (SELECT thing_id FROM mine)
      AND (servers.team_id <> :team_id OR chosen.tool_id IN (SELECT thing_id FROM opened))
  FROM control.virtual_tools AS chosen
  JOIN control.tool_servers AS servers ON servers.id = chosen.server_id
  LEFT JOIN control.tools ON tools.id = chosen.tool_id
  WHERE :sees_all OR chosen.server_id IN (SELECT id FROM known)
)
SELECT servers.id, servers.team_id, control.name_of('team', servers.team_id) AS team,
  servers.team_id = :team_id AS is_ours,
  servers.name, servers.description, servers.kind, servers.data_level, servers.result_level,
  servers.has_credential, servers.enabled,
  servers.sign_in, servers.has_client,
  EXISTS (
    SELECT FROM control.tool_sign_ins WHERE server_id = servers.id AND person_id = :person_id
  ) AS is_signed_in,
  CASE WHEN servers.team_id = :team_id OR :sees_all THEN servers.url END AS url,
  CASE WHEN servers.team_id = :team_id OR :sees_all THEN servers.header_names ELSE '{}' END AS header_names,
  servers.is_approved, preparers.display_name AS preparer, requests.id AS waiting_request, servers.looked_at,
  servers.problem, coalesce((
    SELECT jsonb_agg(to_jsonb(listed) - 'server_id' ORDER BY listed.name) FROM listed WHERE server_id = servers.id
  ), '[]') AS tools
FROM control.tool_servers AS servers
LEFT JOIN control.users AS preparers ON preparers.id = servers.prepared_by
LEFT JOIN control.change_requests AS requests
  ON requests.kind = 'tool' AND requests.subject = servers.id::text AND requests.status = 'waiting'
"""
SORTED = "ORDER BY servers.team_id = :team_id DESC, team, servers.name"
# The server of a single tool that others have given to this team is in the list too, with this one tool.
IS_KNOWN = "servers.id IN (SELECT id FROM known) OR servers.id IN (SELECT server_id FROM listed)"
LIST_OF_TEAM = f"{READ} WHERE {IS_KNOWN} {SORTED}"
LIST_OF_ALL = f"{READ} WHERE servers.kind <> 'virtual' {SORTED}"

IS_NAME_TAKEN = "SELECT control.is_server_name_taken(:name)"

# FOR UPDATE: whoever changes it, asks for its approval or decides about it waits here for the others.
LOCK = """
SELECT name, description, kind, url, has_credential, header_names, data_level, result_level, sign_in, has_client,
  enabled, is_approved, EXISTS (
    SELECT FROM control.change_requests WHERE kind = 'tool' AND subject = servers.id::text AND status = 'waiting'
  ) AS is_waiting
FROM control.tool_servers AS servers WHERE id = :server_id AND team_id = :team_id FOR UPDATE
"""

ADD = """
INSERT INTO control.tool_servers (
  team_id, name, description, kind, url, credential_ciphertext, header_names, headers_ciphertext, data_level,
  sign_in, client_ciphertext, prepared_by
) VALUES (
  :team_id, :name, :description, :kind, :url, :credential, :header_names, :headers, :data_level,
  :sign_in, :client, :person_id
) RETURNING id
"""
CHANGE = """
UPDATE control.tool_servers SET url = :url, data_level = :data_level, sign_in = :sign_in, prepared_by = :person_id
WHERE id = :server_id
"""
SET_CREDENTIAL = "UPDATE control.tool_servers SET credential_ciphertext = :credential WHERE id = :server_id"
SET_CLIENT = "UPDATE control.tool_servers SET client_ciphertext = :client WHERE id = :server_id"
SET_HEADERS = """
UPDATE control.tool_servers SET header_names = :header_names, headers_ciphertext = :headers WHERE id = :server_id
"""
DESCRIBE = "UPDATE control.tool_servers SET description = :description WHERE id = :server_id"
SWITCH = "UPDATE control.tool_servers SET enabled = :enabled WHERE id = :server_id"
REMOVE = "DELETE FROM control.tool_servers WHERE id = :server_id"
SET_RESULT_LEVEL = "UPDATE control.tool_servers SET result_level = :result_level WHERE id = :server_id"
SET_DATA_LEVEL = "UPDATE control.tool_servers SET data_level = :data_level WHERE id = :server_id"

# What we found when we looked. A tool that is not what it was when somebody approved it needs a new approval.
NOTE_LOOK = "UPDATE control.tool_servers SET looked_at = now(), problem = :problem WHERE id = :server_id"
READ_KEYS = "SELECT control.read_server_keys(:server_id)"
SAVE_TOOLS = """
WITH found AS (
  SELECT * FROM jsonb_to_recordset(cast(:tools AS jsonb))
    AS tool (name text, description text, input_schema jsonb, effect text, call jsonb)
), old AS (
  SELECT name, approved_by, (description, input_schema, call) AS definition, is_gone FROM control.tools
  WHERE server_id = :server_id
), saved AS (
  INSERT INTO control.tools AS tools (
    server_id, name, description, input_schema, call, says_effect, effect, needs_approval, prepared_by
  )
  SELECT :server_id, name, description, input_schema, nullif(call, 'null'), effect, effect,
    effect IN ('destroy', 'unknown'), :person_id
  FROM found
  ON CONFLICT (server_id, name) DO UPDATE SET
    description = excluded.description, input_schema = excluded.input_schema, says_effect = excluded.says_effect,
    call = excluded.call, is_gone = false, approved_by = CASE
      WHEN (tools.description, tools.input_schema, tools.call)
        IS NOT DISTINCT FROM (excluded.description, excluded.input_schema, excluded.call)
      THEN tools.approved_by
    END
  RETURNING name, (description, input_schema, call) AS definition
), gone AS (
  UPDATE control.tools SET is_gone = true
  WHERE server_id = :server_id AND NOT is_gone AND name NOT IN (SELECT name FROM found)
  RETURNING name
)
SELECT
  ARRAY(SELECT name FROM saved WHERE name NOT IN (SELECT name FROM old) ORDER BY 1) AS new,
  ARRAY(
    SELECT name FROM saved JOIN old USING (name) WHERE saved.definition IS DISTINCT FROM old.definition ORDER BY 1
  ) AS changed,
  ARRAY(SELECT name FROM gone ORDER BY 1) AS gone
"""

LOCK_TOOL = """
SELECT name, enabled, effect, needs_approval, own_description, is_approved
FROM control.tools WHERE id = :tool_id AND server_id = :server_id FOR UPDATE
"""
MARK_TOOL = """
UPDATE control.tools SET enabled = :enabled, effect = :effect, needs_approval = :needs_approval,
  own_description = :own_description, prepared_by = CASE WHEN :ends_approval THEN :person_id ELSE prepared_by END,
  approved_by = CASE WHEN :ends_approval THEN NULL ELSE approved_by END
WHERE id = :tool_id
"""

READ_WAITING_TOOLS = """
SELECT id, name, coalesce(own_description, description) AS description, input_schema, says_effect, effect,
  needs_approval, call
FROM control.tools WHERE server_id = :server_id AND enabled AND NOT is_gone AND NOT is_approved ORDER BY name
"""
PREPARED_BY = """
SELECT EXISTS (
  SELECT FROM control.tool_servers WHERE id = :server_id AND NOT is_approved AND prepared_by = :person_id
) OR EXISTS (
  SELECT FROM control.tools WHERE id = ANY (:tools) AND prepared_by = :person_id
)
"""
APPROVE = "UPDATE control.tool_servers SET approved_by = :person_id WHERE id = :server_id AND NOT is_approved"
APPROVE_TOOLS = "UPDATE control.tools SET approved_by = :person_id WHERE id = ANY (:tools)"
REFUSE_TOOLS = "UPDATE control.tools SET enabled = false WHERE id = ANY (:tools)"
TAKE_BACK_APPROVAL = "UPDATE control.tool_servers SET approved_by = NULL WHERE id = :server_id"
TAKE_BACK_TOOLS = "UPDATE control.tools SET approved_by = NULL WHERE server_id = :server_id"

FIND_USABLE = "SELECT thing_id FROM control.opened_things(:team_id) WHERE thing_id = ANY (:tools)"
CLEAR_CHOICE = "DELETE FROM control.virtual_tools WHERE server_id = :server_id"
CHOOSE = """
INSERT INTO control.virtual_tools (server_id, tool_id, name)
SELECT :server_id, * FROM unnest(cast(:tools AS uuid[]), cast(:names AS text[]))
"""


class Found(BaseModel):
    """What was different when we looked again: names of tools."""

    new: list[str]
    changed: list[str]
    gone: list[str]


@dataclass(frozen=True)
class ToolState:
    name: str
    marks: Marks
    is_approved: bool


async def list_of_team(connection: AsyncConnection, viewer: Viewer) -> list[ToolServer]:
    """Its own, and those of which it has at least one tool or knows that it can ask."""
    rows = await connection.execute(text(LIST_OF_TEAM), {**vars(viewer), "sees_all": False})
    return [ToolServer(**row) for row in rows.mappings()]


async def list_of_all_teams(connection: AsyncConnection, viewer: Viewer) -> list[ToolServer]:
    rows = await connection.execute(text(LIST_OF_ALL), {**vars(viewer), "sees_all": True})
    return [ToolServer(**row) for row in rows.mappings()]


async def is_name_taken(connection: AsyncConnection, name: str) -> bool:
    if name == OUR_OWN_SERVER:
        return True
    return bool((await connection.execute(text(IS_NAME_TAKEN), {"name": name})).scalar_one())


async def lock(connection: AsyncConnection, server_id: UUID, team_id: UUID) -> State | None:
    """Read it, and keep everybody else from changing it until we are done. None: this team has no such server."""
    values = {"server_id": server_id, "team_id": team_id}
    row = (await connection.execute(text(LOCK), values)).mappings().one_or_none()
    return None if row is None else State(**row)


async def add(
    connection: AsyncConnection,
    team_id: UUID,
    person_id: UUID,
    name: str,
    description: str,
    wish: NewServer | None,
    keys: SealedKeys,
    kind: ServerKind,
) -> UUID:
    """wish: None for a virtual server."""
    values = {
        "team_id": team_id,
        "person_id": person_id,
        "name": name,
        "description": description,
        "kind": kind,
        "url": None if wish is None else wish.url,
        "data_level": "restricted" if wish is None else wish.data_level,  # its tools have a level of their own
        "header_names": [] if wish is None else wish.header_names,
        "credential": keys.credential,
        "headers": keys.headers,
        "sign_in": "key" if wish is None else wish.sign_in,
        "client": keys.client,
    }
    server_id: UUID = (await connection.execute(text(ADD), values)).scalar_one()
    return server_id


async def change(connection: AsyncConnection, server_id: UUID, wish: NewServer, person_id: UUID) -> None:
    values = {"server_id": server_id, "url": wish.url, "data_level": wish.data_level, "sign_in": wish.sign_in}
    await connection.execute(text(CHANGE), values | {"person_id": person_id})


async def set_credential(connection: AsyncConnection, server_id: UUID, credential: str | None) -> None:
    await connection.execute(text(SET_CREDENTIAL), {"server_id": server_id, "credential": credential})


async def set_client(connection: AsyncConnection, server_id: UUID, client: str | None) -> None:
    await connection.execute(text(SET_CLIENT), {"server_id": server_id, "client": client})


async def set_headers(connection: AsyncConnection, server_id: UUID, names: Sequence[str], headers: str | None) -> None:
    values = {"server_id": server_id, "header_names": list(names), "headers": headers}
    await connection.execute(text(SET_HEADERS), values)


async def describe(connection: AsyncConnection, server_id: UUID, description: str) -> None:
    await connection.execute(text(DESCRIBE), {"server_id": server_id, "description": description})


async def switch(connection: AsyncConnection, server_id: UUID, *, enabled: bool) -> None:
    await connection.execute(text(SWITCH), {"server_id": server_id, "enabled": enabled})


async def remove(connection: AsyncConnection, server_id: UUID) -> None:
    await connection.execute(text(REMOVE), {"server_id": server_id})


async def set_data_level(connection: AsyncConnection, server_id: UUID, data_level: DataLevel) -> None:
    await connection.execute(text(SET_DATA_LEVEL), {"server_id": server_id, "data_level": data_level})


async def set_result_level(connection: AsyncConnection, server_id: UUID, result_level: DataLevel | None) -> None:
    await connection.execute(text(SET_RESULT_LEVEL), {"server_id": server_id, "result_level": result_level})


async def read_keys(connection: AsyncConnection, server_id: UUID) -> SealedKeys:
    """Of a server of this team, still sealed."""
    keys: Mapping[str, str | None] = (await connection.execute(text(READ_KEYS), {"server_id": server_id})).scalar_one()
    return SealedKeys(keys["credential"], keys["headers"])


async def note_problem(connection: AsyncConnection, server_id: UUID, problem: str) -> None:
    """problem: why we could not look, or empty."""
    await connection.execute(text(NOTE_LOOK), {"server_id": server_id, "problem": problem})


async def save_tools(connection: AsyncConnection, server_id: UUID, tools: list[FoundTool], person_id: UUID) -> Found:
    found = json.dumps([tool.model_dump() for tool in tools])
    values = {"server_id": server_id, "tools": found, "person_id": person_id}
    return Found(**(await connection.execute(text(SAVE_TOOLS), values)).mappings().one())


async def lock_tool(connection: AsyncConnection, server_id: UUID, tool_id: UUID) -> ToolState | None:
    values = {"server_id": server_id, "tool_id": tool_id}
    row = (await connection.execute(text(LOCK_TOOL), values)).mappings().one_or_none()
    return None if row is None else ToolState(row["name"], Marks.model_validate(dict(row)), row["is_approved"])


async def mark_tool(
    connection: AsyncConnection, tool_id: UUID, marks: Marks, person_id: UUID, *, ends_approval: bool
) -> None:
    values = {**marks.model_dump(), "tool_id": tool_id, "person_id": person_id, "ends_approval": ends_approval}
    await connection.execute(text(MARK_TOOL), values)


async def read_waiting_tools(connection: AsyncConnection, server_id: UUID) -> dict[UUID, Tool]:
    """What somebody has switched on, and nobody has approved yet."""
    rows = (await connection.execute(text(READ_WAITING_TOOLS), {"server_id": server_id})).mappings()
    return {row["id"]: Tool.model_validate(dict(row)) for row in rows}


async def has_prepared(connection: AsyncConnection, server_id: UUID, tools: Sequence[UUID], person_id: UUID) -> bool:
    values = {"server_id": server_id, "tools": list(tools), "person_id": person_id}
    return bool((await connection.execute(text(PREPARED_BY), values)).scalar_one())


async def approve(connection: AsyncConnection, server_id: UUID, tools: Sequence[UUID], person_id: UUID) -> None:
    values = {"server_id": server_id, "tools": list(tools), "person_id": person_id}
    await connection.execute(text(APPROVE), values)
    await connection.execute(text(APPROVE_TOOLS), values)


async def refuse(connection: AsyncConnection, tools: Sequence[UUID]) -> None:
    await connection.execute(text(REFUSE_TOOLS), {"tools": list(tools)})


async def take_back_approval(connection: AsyncConnection, server_id: UUID) -> None:
    """Also of its tools, so that whoever approves it again looks at all of them."""
    await connection.execute(text(TAKE_BACK_APPROVAL), {"server_id": server_id})
    await connection.execute(text(TAKE_BACK_TOOLS), {"server_id": server_id})


async def find_usable(connection: AsyncConnection, team_id: UUID, tools: Sequence[UUID]) -> set[UUID]:
    """Those of them that this team as a whole has got."""
    rows = await connection.execute(text(FIND_USABLE), {"team_id": team_id, "tools": list(tools)})
    return set(rows.scalars())


async def choose_tools(connection: AsyncConnection, server_id: UUID, tools: Mapping[UUID, str]) -> None:
    """The tools of a virtual server, each with the name that it has there."""
    await connection.execute(text(CLEAR_CHOICE), {"server_id": server_id})
    values = {"server_id": server_id, "tools": list(tools), "names": list(tools.values())}
    await connection.execute(text(CHOOSE), values)
