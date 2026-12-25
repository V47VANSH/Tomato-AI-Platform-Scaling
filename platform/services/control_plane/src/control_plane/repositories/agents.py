"""Agents and their versions, timetables and notes (docs/decisions/0059-agents-are-applications-v1.md)."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, time
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.things import Kind
from control_plane.repositories.access import Viewer


class AgentThing(BaseModel):
    """Something that an agent can use."""

    id: UUID
    kind: Kind
    name: str


class Agent(BaseModel):
    id: UUID  # also that of its application
    name: str
    title: str
    description: str
    team: str  # whose it is
    is_ours: bool
    runs_elsewhere: bool
    is_disabled: bool  # a person has switched it off
    is_live: bool  # one of its versions is for everybody who may use it
    is_mine: bool  # this person may use it now
    owner: str | None  # who answers for it
    runs: int  # in the last 30 days
    uses: list[AgentThing]  # by the version that is live. Of agents of other teams, one does not see it


class AgentVersion(BaseModel):
    id: UUID
    number: int
    instructions: str
    model: str
    things: list[UUID]
    remembers: bool
    serves_customers: bool
    most_steps: int
    most_seconds: int
    most_tokens: int
    note: str
    made_by: str | None
    created_at: datetime


class AgentSchedule(BaseModel):
    id: UUID
    name: str
    question: str
    days: list[int]  # 1 is Monday
    at_time: time  # in India
    enabled: bool
    next_at: datetime


class AgentMemory(BaseModel):
    id: UUID
    text: str
    created_at: datetime


@dataclass(frozen=True)
class NewAgentVersion:
    instructions: str
    model: str
    things: Sequence[UUID]
    remembers: bool
    serves_customers: bool
    most_steps: int
    most_seconds: int
    most_tokens: int
    note: str


@dataclass(frozen=True)
class ScheduleWish:
    name: str
    question: str
    days: Sequence[int]
    at_time: time
    enabled: bool = True


# Only the team of an agent can read its application. Others see what the agent itself says.
LIST_AGENTS = """
WITH mine AS (SELECT thing_id FROM control.usable_things(:team_id, :role_id, :person_id))
SELECT agents.id, agents.name, agents.title, coalesce(applications.description, '') AS description,
  control.name_of('team', agents.team_id) AS team, agents.team_id = :team_id AS is_ours, agents.runs_elsewhere,
  coalesce(applications.disabled_at IS NOT NULL, false) AS is_disabled, agents.live_version_id IS NOT NULL AS is_live,
  agents.id IN (SELECT thing_id FROM mine) AS is_mine,
  control.name_of('person', applications.owner_user_id) AS owner,
  (
    SELECT count(*) FROM agents.runs
    WHERE runs.agent_id = agents.id AND runs.team_id = :team_id AND runs.created_at > now() - interval '30 days'
  ) AS runs,
  (
    SELECT coalesce(
      json_agg(json_build_object('id', things.id, 'kind', things.kind, 'name', things.name) ORDER BY kind, name), '[]'
    )
    FROM control.agent_versions AS live JOIN control.things ON things.id = ANY (live.things)
    WHERE live.id = agents.live_version_id
  ) AS uses
FROM control.agents
LEFT JOIN control.applications ON applications.id = agents.id AND applications.team_id = :team_id
WHERE agents.team_id = :team_id OR agents.id IN (SELECT control.known_things(:team_id))
ORDER BY agents.team_id = :team_id DESC, agents.title
"""
IS_NAME_TAKEN = "SELECT EXISTS (SELECT FROM control.things WHERE kind = :kind AND name = :name)"
ADD_AGENT = """
INSERT INTO control.agents (id, team_id, name, title, runs_elsewhere, role_id)
VALUES (:id, :team_id, :name, :title, :runs_elsewhere, :role_id)
"""
CHANGE_AGENT = """
UPDATE control.agents SET title = :title, role_id = :role_id WHERE id = :agent_id AND team_id = :team_id
"""
READ_ROLE = "SELECT role_id, live_version_id FROM control.agents WHERE id = :agent_id AND team_id = :team_id"
MAKE_LIVE = "UPDATE control.agents SET live_version_id = :version_id WHERE id = :agent_id AND team_id = :team_id"

LIST_VERSIONS = """
SELECT id, number, instructions, model, things, remembers, serves_customers, most_steps, most_seconds,
  most_tokens, note, control.name_of('person', created_by) AS made_by, created_at
FROM control.agent_versions WHERE agent_id = :agent_id AND team_id = :team_id
ORDER BY number DESC
"""
ADD_VERSION = """
INSERT INTO control.agent_versions (
  agent_id, team_id, number, instructions, model, things, remembers, serves_customers, most_steps, most_seconds,
  most_tokens, note, created_by
)
SELECT :agent_id, :team_id, coalesce(max(number), 0) + 1, :instructions, :model, cast(:things AS uuid[]), :remembers,
  :serves_customers, :most_steps, :most_seconds, :most_tokens, :note, :person_id
FROM control.agent_versions WHERE agent_id = :agent_id
RETURNING id, number
"""

# What this agent could use at this moment. What its team keeps for some of its people is missing, until somebody gives
# it to the agent too. Tools are listed one by one, so nobody gives an agent more than they have looked at.
LIST_THINGS = """
SELECT things.id, things.kind, things.name
FROM control.usable_things(:team_id, :role_id, NULL, :agent_id) AS usable
JOIN control.things ON things.id = usable.thing_id
WHERE things.kind IN ('tool', 'knowledge_base', 'skill', 'agent') AND things.id <> :agent_id
ORDER BY things.kind, things.name
"""

LIST_SCHEDULES = """
SELECT id, name, question, days, at_time, enabled, next_at FROM control.agent_schedules
WHERE agent_id = :agent_id AND team_id = :team_id ORDER BY name
"""
ADD_SCHEDULE = """
INSERT INTO control.agent_schedules (agent_id, team_id, name, question, days, at_time, next_at, created_by)
VALUES (
  :agent_id, :team_id, :name, :question, cast(:days AS integer[]), :at_time,
  control.next_time(cast(:days AS integer[]), :at_time, now()), :person_id
) RETURNING id
"""
CHANGE_SCHEDULE = """
UPDATE control.agent_schedules
SET name = :name, question = :question, days = cast(:days AS integer[]), at_time = :at_time, enabled = :enabled,
  next_at = control.next_time(cast(:days AS integer[]), :at_time, now())
WHERE id = :schedule_id AND agent_id = :agent_id AND team_id = :team_id RETURNING id
"""
REMOVE_SCHEDULE = """
DELETE FROM control.agent_schedules WHERE id = :schedule_id AND agent_id = :agent_id AND team_id = :team_id
RETURNING name
"""

LIST_MEMORIES = """
SELECT id, text, created_at FROM agents.memories
WHERE agent_id = :agent_id AND person_id = :person_id ORDER BY created_at
"""
FORGET = (
    "DELETE FROM agents.memories WHERE id = :memory_id AND agent_id = :agent_id AND person_id = :person_id RETURNING id"
)


async def list_agents(connection: AsyncConnection, viewer: Viewer) -> list[Agent]:
    rows = await connection.execute(text(LIST_AGENTS), vars(viewer))
    return [Agent(**row) for row in rows.mappings()]


async def is_name_taken(connection: AsyncConnection, kind: Kind, name: str) -> bool:
    is_taken: bool = (await connection.execute(text(IS_NAME_TAKEN), {"kind": kind, "name": name})).scalar_one()
    return is_taken


async def add_agent(connection: AsyncConnection, **values: object) -> None:
    await connection.execute(text(ADD_AGENT), values)


async def change_agent(connection: AsyncConnection, **values: object) -> None:
    await connection.execute(text(CHANGE_AGENT), values)


async def read_role(connection: AsyncConnection, team_id: UUID, agent_id: UUID) -> tuple[UUID, UUID | None]:
    """Its role, and the version that is live."""
    row = (await connection.execute(text(READ_ROLE), {"team_id": team_id, "agent_id": agent_id})).one()
    return row.role_id, row.live_version_id


async def make_live(connection: AsyncConnection, team_id: UUID, agent_id: UUID, version_id: UUID) -> None:
    await connection.execute(text(MAKE_LIVE), {"team_id": team_id, "agent_id": agent_id, "version_id": version_id})


async def list_versions(connection: AsyncConnection, team_id: UUID, agent_id: UUID) -> list[AgentVersion]:
    rows = await connection.execute(text(LIST_VERSIONS), {"team_id": team_id, "agent_id": agent_id})
    return [AgentVersion(**row) for row in rows.mappings()]


async def add_version(
    connection: AsyncConnection, team_id: UUID, agent_id: UUID, person_id: UUID, version: NewAgentVersion
) -> tuple[UUID, int]:
    """Its id and its number."""
    values = {"team_id": team_id, "agent_id": agent_id, "person_id": person_id, **vars(version)}
    row = (await connection.execute(text(ADD_VERSION), values)).one()
    return row.id, row.number


async def list_things(connection: AsyncConnection, team_id: UUID, agent_id: UUID, role_id: UUID) -> list[AgentThing]:
    values = {"team_id": team_id, "agent_id": agent_id, "role_id": role_id}
    rows = await connection.execute(text(LIST_THINGS), values)
    return [AgentThing(**row) for row in rows.mappings()]


async def list_schedules(connection: AsyncConnection, team_id: UUID, agent_id: UUID) -> list[AgentSchedule]:
    rows = await connection.execute(text(LIST_SCHEDULES), {"team_id": team_id, "agent_id": agent_id})
    return [AgentSchedule(**row) for row in rows.mappings()]


async def add_schedule(
    connection: AsyncConnection, team_id: UUID, agent_id: UUID, person_id: UUID, wish: ScheduleWish
) -> UUID:
    values = {"team_id": team_id, "agent_id": agent_id, "person_id": person_id, **vars(wish)}
    schedule_id: UUID = (await connection.execute(text(ADD_SCHEDULE), values)).scalar_one()
    return schedule_id


async def change_schedule(
    connection: AsyncConnection, team_id: UUID, agent_id: UUID, schedule_id: UUID, wish: ScheduleWish
) -> bool:
    values = {"team_id": team_id, "agent_id": agent_id, "schedule_id": schedule_id, **vars(wish)}
    return (await connection.execute(text(CHANGE_SCHEDULE), values)).scalar_one_or_none() is not None


async def remove_schedule(connection: AsyncConnection, team_id: UUID, agent_id: UUID, schedule_id: UUID) -> str | None:
    """Its name. None: there was none."""
    values = {"team_id": team_id, "agent_id": agent_id, "schedule_id": schedule_id}
    name: str | None = (await connection.execute(text(REMOVE_SCHEDULE), values)).scalar_one_or_none()
    return name


async def list_memories(connection: AsyncConnection, agent_id: UUID, person_id: UUID) -> list[AgentMemory]:
    rows = await connection.execute(text(LIST_MEMORIES), {"agent_id": agent_id, "person_id": person_id})
    return [AgentMemory(**row) for row in rows.mappings()]


async def forget(connection: AsyncConnection, agent_id: UUID, person_id: UUID, memory_id: UUID) -> bool:
    values = {"agent_id": agent_id, "person_id": person_id, "memory_id": memory_id}
    return (await connection.execute(text(FORGET), values)).scalar_one_or_none() is not None
