"""Questions to agents, and what they did for the answers. The agent runtime does the work (agent_runtime/agents)."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

Began = Literal["chat", "trial", "api", "timetable", "helper", "customer"]
RunStatus = Literal["queued", "running", "waiting", "done", "failed", "stopped"]


class AgentRun(BaseModel):
    """One line in the list of an agent."""

    id: UUID
    session_id: UUID
    began: Began  # how
    version: int
    status: RunStatus
    asked_by: str | None  # None: a program, or its timetable
    application: str
    question: str | None  # without personal data. None: you may not read what was said
    problem: str
    steps: int
    tokens: int
    worked_ms: int
    created_at: datetime


class AgentStep(BaseModel):
    kind: Literal["model", "tool", "helper", "skill", "memory"]
    name: str
    arguments: str | None  # None, as in the next one: you may not read what was said
    result: str | None
    is_error: bool
    request_id: UUID | None  # of its trace
    took_ms: int


class AgentSession(BaseModel):
    """One conversation in the list of a person."""

    id: UUID
    title: str
    last_at: datetime


class WaitsFor(BaseModel):
    """A call of a tool that a person must allow first."""

    id: UUID
    tool: str
    arguments: str
    is_mine: bool  # then somebody else decides


@dataclass(frozen=True)
class SealedRun:
    id: UUID
    status: RunStatus
    began: Began
    version: int
    question: bytes
    question_shown: str
    answer: bytes | None
    answer_shown: str
    problem: str
    waits_for_call: UUID | None
    created_at: datetime


@dataclass(frozen=True)
class SessionFacts:
    id: UUID
    person_id: UUID | None
    asked_by_team: UUID
    title: str


FIND_LIVE = """
SELECT agents.team_id, agents.live_version_id
FROM control.agents WHERE agents.id = :agent_id
"""
ADD_SESSION = """
INSERT INTO agents.sessions (agent_id, team_id, asked_by_team, person_id, application, title)
VALUES (:agent_id, :owner_id, :team_id, :person_id, 'console', :title) RETURNING id
"""
ADD_RUN = """
INSERT INTO agents.runs (session_id, agent_id, team_id, version_id, began, question, question_shown)
VALUES (:session_id, :agent_id, :owner_id, :version_id, :began, :question, :question_shown)
ON CONFLICT (session_id) WHERE status IN ('queued', 'running', 'waiting') DO NOTHING
RETURNING id
"""
TOUCH_SESSION = "UPDATE agents.sessions SET last_at = now() WHERE id = :session_id"
LAST_RUN = """
SELECT version_id, began FROM agents.runs WHERE session_id = :session_id ORDER BY created_at DESC LIMIT 1
"""

LIST_SESSIONS = """
SELECT id, title, last_at FROM agents.sessions
WHERE agent_id = :agent_id AND person_id = :person_id AND asked_by_team = :team_id AND application = 'console'
ORDER BY last_at DESC LIMIT 50
"""
FIND_SESSION = """
SELECT id, person_id, asked_by_team, title FROM agents.sessions WHERE id = :session_id AND agent_id = :agent_id
"""
# The number of a version is in a table that only the team of the agent can read. Others see 0.
LIST_RUNS_OF_SESSION = """
SELECT runs.id, runs.status, runs.began, coalesce(versions.number, 0) AS version, runs.question, runs.question_shown,
  runs.answer, runs.answer_shown, runs.problem, runs.waits_for_call, runs.created_at
FROM agents.runs LEFT JOIN control.agent_versions AS versions ON versions.id = runs.version_id
WHERE runs.session_id = :session_id ORDER BY runs.created_at
"""
LIST_STEPS = """
SELECT run_id, kind, name, arguments, result, is_error, request_id, took_ms FROM agents.steps
WHERE run_id IN (SELECT id FROM agents.runs WHERE session_id = :session_id) ORDER BY created_at, id
"""
FIND_WAITING = """
SELECT id, tool, arguments, person_id IS NOT DISTINCT FROM :person_id AS is_mine
FROM control.tool_calls WHERE id = :call_id
"""
LIST_RUNS = """
SELECT runs.id, runs.session_id, runs.began, versions.number AS version, runs.status,
  control.name_of('person', sessions.person_id) AS asked_by, sessions.application,
  CASE WHEN :may_read OR sessions.person_id = :person_id THEN runs.question_shown END AS question,
  runs.problem, runs.steps, runs.tokens, runs.worked_ms, runs.created_at
FROM agents.runs
JOIN agents.sessions ON sessions.id = runs.session_id
JOIN control.agent_versions AS versions ON versions.id = runs.version_id
WHERE runs.agent_id = :agent_id AND runs.team_id = :team_id
ORDER BY runs.created_at DESC LIMIT 100
"""
STOP = """
UPDATE agents.runs SET status = 'stopped', finished_at = now()
WHERE id = :run_id AND agent_id = :agent_id AND status IN ('queued', 'running', 'waiting') RETURNING id
"""


async def find_live(connection: AsyncConnection, agent_id: UUID) -> tuple[UUID, UUID | None]:
    """The team of the agent, and the version that is live."""
    row = (await connection.execute(text(FIND_LIVE), {"agent_id": agent_id})).one()
    return row.team_id, row.live_version_id


async def add_session(connection: AsyncConnection, **values: object) -> UUID:
    session_id: UUID = (await connection.execute(text(ADD_SESSION), values)).scalar_one()
    return session_id


async def add_run(connection: AsyncConnection, **values: object) -> UUID | None:
    """None: the agent is still busy with the question before."""
    run_id: UUID | None = (await connection.execute(text(ADD_RUN), values)).scalar_one_or_none()
    await connection.execute(text(TOUCH_SESSION), {"session_id": values["session_id"]})
    return run_id


async def read_last_run(connection: AsyncConnection, session_id: UUID) -> tuple[UUID, Began]:
    """The version that answered last, and how that began."""
    row = (await connection.execute(text(LAST_RUN), {"session_id": session_id})).one()
    return row.version_id, row.began


async def list_sessions(
    connection: AsyncConnection, team_id: UUID, agent_id: UUID, person_id: UUID
) -> list[AgentSession]:
    values = {"team_id": team_id, "agent_id": agent_id, "person_id": person_id}
    rows = await connection.execute(text(LIST_SESSIONS), values)
    return [AgentSession(**row) for row in rows.mappings()]


async def find_session(connection: AsyncConnection, agent_id: UUID, session_id: UUID) -> SessionFacts | None:
    rows = await connection.execute(text(FIND_SESSION), {"agent_id": agent_id, "session_id": session_id})
    row = rows.mappings().one_or_none()
    return None if row is None else SessionFacts(**row)


async def list_runs_of_session(connection: AsyncConnection, session_id: UUID) -> list[SealedRun]:
    rows = await connection.execute(text(LIST_RUNS_OF_SESSION), {"session_id": session_id})
    return [SealedRun(**row) for row in rows.mappings()]


async def list_steps(connection: AsyncConnection, session_id: UUID) -> dict[UUID, list[AgentStep]]:
    """Of each run."""
    steps: dict[UUID, list[AgentStep]] = {}
    for row in (await connection.execute(text(LIST_STEPS), {"session_id": session_id})).mappings():
        steps.setdefault(row["run_id"], []).append(AgentStep(**row))
    return steps


async def find_waiting(connection: AsyncConnection, call_id: UUID, person_id: UUID) -> WaitsFor | None:
    """None: it belongs to another team."""
    rows = await connection.execute(text(FIND_WAITING), {"call_id": call_id, "person_id": person_id})
    row = rows.mappings().one_or_none()
    return None if row is None else WaitsFor(**row)


async def list_runs(
    connection: AsyncConnection, team_id: UUID, agent_id: UUID, person_id: UUID, *, may_read: bool
) -> list[AgentRun]:
    values = {"team_id": team_id, "agent_id": agent_id, "person_id": person_id, "may_read": may_read}
    rows = await connection.execute(text(LIST_RUNS), values)
    return [AgentRun(**row) for row in rows.mappings()]


async def stop(connection: AsyncConnection, agent_id: UUID, run_id: UUID) -> bool:
    values = {"agent_id": agent_id, "run_id": run_id}
    return (await connection.execute(text(STOP), values)).scalar_one_or_none() is not None
