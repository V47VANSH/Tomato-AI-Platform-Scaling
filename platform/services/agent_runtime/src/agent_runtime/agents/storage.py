"""What the agent runtime reads and writes about agents."""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

KEEP_DAYS = 90
MOST_OPEN_RUNS_OF_A_TEAM = 100
MOST_HELPERS_IN_A_ROW = 3
MOST_MEMORIES = 50  # about one person

Message = dict[str, Any]  # as in a request to a model


@dataclass(frozen=True)
class Run:
    """One question to an agent, with everything that is needed for the answer."""

    id: UUID
    session_id: UUID
    agent_id: UUID
    agent: str  # its name
    team_id: UUID  # whose agent it is. This team pays
    role_id: UUID
    person_id: UUID | None  # for whom it works
    customer_id: UUID | None  # or for this customer of Tomato
    asked_by_team: UUID
    is_new: bool  # False: it goes on after it has waited
    question: bytes
    messages: bytes | None
    waits_for_call: UUID | None
    waits_for_run: UUID | None
    steps: int
    tokens: int
    worked_ms: int
    instructions: str
    model: str
    things: list[UUID]
    remembers: bool
    serves_customers: bool
    most_steps: int
    most_seconds: int
    most_tokens: int


@dataclass(frozen=True)
class Thing:
    """Something that the agent may use now."""

    id: UUID
    kind: Literal["tool", "knowledge_base", "skill", "agent"]
    name: str
    description: str  # of a skill or an agent


@dataclass(frozen=True)
class Step:
    kind: Literal["model", "tool", "helper", "skill", "memory"]
    name: str
    took_ms: int
    arguments: str = ""  # without personal data, as the next one
    result: str = ""
    is_error: bool = False
    request_id: UUID | None = None


@dataclass(frozen=True)
class Progress:
    """How far a run is. It is saved after each step."""

    messages: bytes | None  # None: they stay as they are
    steps: int
    tokens: int
    worked_ms: int


@dataclass(frozen=True)
class HelperAnswer:
    session_id: UUID
    status: str
    answer: bytes | None
    problem: str


# A run that waits comes back when the person has decided, when it is too late for that, or when the helper is finished.
# No team gets all the workers. Nothing is remembered about customers: notes without a person are one list for all.
TAKE = """
WITH next AS (
  SELECT id, alive_at IS NULL AS is_new FROM agents.runs
  WHERE (
    status = 'queued'
    OR (status = 'waiting' AND EXISTS (
      SELECT FROM control.tool_calls AS calls
      WHERE calls.id = waits_for_call AND (calls.status <> 'waiting' OR calls.ends_at <= now())
    ))
    OR (status = 'waiting' AND EXISTS (
      SELECT FROM agents.runs AS helpers
      WHERE helpers.id = runs.waits_for_run AND helpers.status IN ('done', 'failed', 'stopped')
    ))
  ) AND (
    SELECT count(*) FROM agents.runs AS others WHERE others.team_id = runs.team_id AND others.status = 'running'
  ) < :most_of_a_team
  ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED
), taken AS (
  UPDATE agents.runs SET status = 'running', alive_at = now() FROM next WHERE runs.id = next.id
  RETURNING runs.*, next.is_new
)
SELECT taken.id, taken.session_id, taken.agent_id, agents.name AS agent, taken.team_id, agents.role_id,
  sessions.person_id, sessions.customer_id, sessions.asked_by_team, taken.is_new, taken.question, sessions.messages,
  taken.waits_for_call, taken.waits_for_run, taken.steps, taken.tokens, taken.worked_ms,
  versions.instructions, versions.model,
  versions.things, versions.remembers AND sessions.customer_id IS NULL AS remembers, versions.serves_customers,
  versions.most_steps, versions.most_seconds, versions.most_tokens
FROM taken
JOIN agents.sessions ON sessions.id = taken.session_id
JOIN control.agents ON agents.id = taken.agent_id
JOIN control.agent_versions AS versions ON versions.id = taken.version_id
"""
# Asked again for every part of a run, so what was taken away is gone at the next step after a wait.
LIST_THINGS = """
SELECT things.id, things.kind, things.name,
  coalesce(skills.description, agents.title, '') AS description
FROM control.usable_things(:team_id, :role_id, NULL, :agent_id) AS usable
JOIN control.things ON things.id = usable.thing_id
LEFT JOIN control.skills ON skills.id = things.id
LEFT JOIN control.agents ON agents.id = things.id
WHERE things.id = ANY (cast(:things AS uuid[])) AND things.kind IN ('tool', 'knowledge_base', 'skill', 'agent')
ORDER BY things.kind, things.name
"""
READ_SKILL = "SELECT content FROM control.skills WHERE id = :skill_id AND enabled"

SAVE_RUN = """
UPDATE agents.runs SET steps = :steps, tokens = :tokens, worked_ms = :worked_ms, alive_at = now(),
  status = :status, waits_for_call = :waits_for_call, waits_for_run = :waits_for_run, answer = :answer,
  answer_shown = :answer_shown, problem = :problem,
  finished_at = CASE WHEN :status IN ('done', 'failed') THEN now() END
WHERE id = :run_id AND status = 'running' RETURNING id
"""
SAVE_MESSAGES = "UPDATE agents.sessions SET messages = :messages, last_at = now() WHERE id = :session_id"
ADD_STEP = """
INSERT INTO agents.steps (run_id, team_id, kind, name, arguments, result, is_error, request_id, took_ms)
VALUES (:run_id, :team_id, :kind, :name, :arguments, :result, :is_error, :request_id, :took_ms)
"""
STAY_ALIVE = "UPDATE agents.runs SET alive_at = now() WHERE id = :run_id AND status = 'running' RETURNING id"
# Whatever it was doing, it is not done again: nobody knows whether the last tool did something.
FAIL_LOST = """
UPDATE agents.runs SET status = 'failed', finished_at = now(),
  problem = 'The program that worked on this has stopped. The last step may have happened or not.'
WHERE status = 'running' AND alive_at < now() - interval '2 minutes'
"""

ADD_SESSION = """
INSERT INTO agents.sessions (agent_id, team_id, asked_by_team, person_id, application, title, customer_id)
VALUES (:agent_id, :team_id, :asked_by_team, :person_id, :application, :title, :customer_id) RETURNING id
"""
ADD_RUN = """
INSERT INTO agents.runs (session_id, agent_id, team_id, version_id, began, parent_run_id, question, question_shown)
SELECT :session_id, id, team_id, live_version_id, :began, :parent_run_id, :question, :question_shown
FROM control.agents WHERE id = :agent_id AND live_version_id IS NOT NULL
ON CONFLICT (session_id) WHERE status IN ('queued', 'running', 'waiting') DO NOTHING
RETURNING id
"""
COUNT_HELPERS = """
WITH RECURSIVE parents AS (
  SELECT id, parent_run_id FROM agents.runs WHERE id = :run_id
  UNION ALL
  SELECT runs.id, runs.parent_run_id FROM agents.runs JOIN parents ON runs.id = parents.parent_run_id
)
SELECT count(*) - 1 FROM parents
"""
READ_TEAM = "SELECT team_id FROM control.agents WHERE id = :agent_id"
READ_HELPER = "SELECT session_id, status, answer, problem FROM agents.runs WHERE id = :run_id"
STOP_HELPERS = """
UPDATE agents.runs SET status = 'stopped', finished_at = now()
FROM agents.runs AS parents
WHERE runs.parent_run_id = parents.id AND parents.status IN ('stopped', 'failed')
  AND runs.status IN ('queued', 'running', 'waiting')
"""

LIST_MEMORIES = """
SELECT text FROM agents.memories
WHERE agent_id = :agent_id AND person_id IS NOT DISTINCT FROM cast(:person_id AS uuid) ORDER BY created_at
"""
ADD_MEMORY = "INSERT INTO agents.memories (agent_id, person_id, text) VALUES (:agent_id, :person_id, :text)"

# An agent that is switched off, or without a live version, misses its time and does not catch up.
TAKE_DUE = """
WITH due AS (
  SELECT id FROM control.agent_schedules WHERE enabled AND next_at <= now()
  ORDER BY next_at LIMIT 1 FOR UPDATE SKIP LOCKED
)
UPDATE control.agent_schedules AS schedules SET next_at = control.next_time(days, at_time, now())
FROM due, control.things
WHERE schedules.id = due.id AND things.id = schedules.agent_id
RETURNING schedules.agent_id, schedules.team_id, schedules.name, schedules.question, things.is_on
"""
FORGET_OLD = f"DELETE FROM agents.sessions WHERE last_at < now() - interval '{KEEP_DAYS} days'"  # noqa: S608

FIND_CALLER = "SELECT * FROM control.find_caller(:key_hash, :use)"
FIND_AGENT = """
SELECT agents.id, agents.team_id FROM control.agents
JOIN control.usable_things(:team_id, :role_id, :person_id, :application_id) AS usable ON usable.thing_id = agents.id
WHERE agents.name = :name
"""
COUNT_OPEN = """
SELECT count(*) FROM agents.runs JOIN agents.sessions ON sessions.id = runs.session_id
WHERE sessions.asked_by_team = :team_id AND runs.status IN ('queued', 'running', 'waiting')
"""
# A program finds only what it has asked itself, and a person with a key of their own only that.
WAS_ASKED_BY = """
sessions.asked_by_team = :team_id AND sessions.application = :application
  AND sessions.person_id IS NOT DISTINCT FROM cast(:person_id AS uuid)
"""
FIND_SESSION = f"""
SELECT id FROM agents.sessions WHERE id = :session_id AND agent_id = :agent_id AND {WAS_ASKED_BY}
"""  # noqa: S608  both parts are written in this file
READ_RUN = f"""
SELECT runs.id, runs.session_id, runs.status, runs.answer, runs.problem, runs.waits_for_call
FROM agents.runs JOIN agents.sessions ON sessions.id = runs.session_id
WHERE runs.id = :run_id AND {WAS_ASKED_BY}
"""  # noqa: S608


@dataclass(frozen=True)
class Caller:
    """A program, or a person with a key of their own."""

    team_id: UUID
    role_id: UUID
    person_id: UUID | None
    application_id: UUID | None
    application: str
    networks: list[str]  # the key works only from there. Empty: from everywhere


@dataclass(frozen=True)
class DueTask:
    agent_id: UUID
    team_id: UUID
    name: str
    question: str
    is_on: bool


@dataclass(frozen=True)
class RunFacts:
    id: UUID
    session_id: UUID
    status: Literal["queued", "running", "waiting", "done", "failed", "stopped"]
    answer: bytes | None
    problem: str
    waits_for_call: UUID | None


async def take_run(connection: AsyncConnection, most_of_a_team: int) -> Run | None:
    row = (await connection.execute(text(TAKE), {"most_of_a_team": most_of_a_team})).mappings().one_or_none()
    return None if row is None else Run(**row)


async def list_things(connection: AsyncConnection, run: Run) -> list[Thing]:
    values = {"team_id": run.team_id, "role_id": run.role_id, "agent_id": run.agent_id, "things": run.things}
    return [Thing(**row) for row in (await connection.execute(text(LIST_THINGS), values)).mappings()]


async def read_skill(connection: AsyncConnection, skill_id: UUID) -> str | None:
    content: str | None = (await connection.execute(text(READ_SKILL), {"skill_id": skill_id})).scalar_one_or_none()
    return content


async def save(
    connection: AsyncConnection,
    run: Run,
    progress: Progress,
    steps: Sequence[Step] = (),
    *,
    status: Literal["queued", "running", "waiting", "done", "failed"] = "running",
    waits_for_call: UUID | None = None,
    waits_for_run: UUID | None = None,
    answer: bytes | None = None,
    answer_shown: str = "",
    problem: str = "",
) -> bool:
    """False: somebody has stopped it. What was done is kept all the same."""
    values = {
        "run_id": run.id,
        "steps": progress.steps,
        "tokens": progress.tokens,
        "worked_ms": progress.worked_ms,
        "status": status,
        "waits_for_call": waits_for_call,
        "waits_for_run": waits_for_run,
        "answer": answer,
        "answer_shown": answer_shown,
        "problem": problem,
    }
    goes_on = (await connection.execute(text(SAVE_RUN), values)).scalar_one_or_none() is not None
    if progress.messages is not None:
        await connection.execute(text(SAVE_MESSAGES), {"session_id": run.session_id, "messages": progress.messages})
    for step in steps:
        await connection.execute(text(ADD_STEP), {"run_id": run.id, "team_id": run.team_id, **vars(step)})
    return goes_on


async def stay_alive(connection: AsyncConnection, run_id: UUID) -> bool:
    """False: somebody has stopped it."""
    return (await connection.execute(text(STAY_ALIVE), {"run_id": run_id})).scalar_one_or_none() is not None


async def tidy_up(connection: AsyncConnection) -> None:
    await connection.execute(text(FAIL_LOST))
    await connection.execute(text(STOP_HELPERS))


async def forget_old(connection: AsyncConnection) -> None:
    await connection.execute(text(FORGET_OLD))


async def add_session(
    connection: AsyncConnection,
    agent_id: UUID,
    team_id: UUID,
    asked_by_team: UUID,
    person_id: UUID | None,
    application: str,
    title: str,
    customer_id: UUID | None = None,
) -> UUID:
    values = {
        "agent_id": agent_id,
        "team_id": team_id,
        "asked_by_team": asked_by_team,
        "person_id": person_id,
        "application": application,
        "title": title,
        "customer_id": customer_id,
    }
    session_id: UUID = (await connection.execute(text(ADD_SESSION), values)).scalar_one()
    return session_id


async def add_run(
    connection: AsyncConnection,
    session_id: UUID,
    agent_id: UUID,
    began: Literal["api", "timetable", "helper", "customer"],
    question: bytes,
    question_shown: str,
    parent_run_id: UUID | None = None,
) -> UUID | None:
    """None: no version of the agent is live, or it still works on the question before."""
    values = {
        "session_id": session_id,
        "agent_id": agent_id,
        "began": began,
        "question": question,
        "question_shown": question_shown,
        "parent_run_id": parent_run_id,
    }
    run_id: UUID | None = (await connection.execute(text(ADD_RUN), values)).scalar_one_or_none()
    return run_id


async def count_agents_above(connection: AsyncConnection, run_id: UUID) -> int:
    """How many agents ask each other for help already."""
    count: int = (await connection.execute(text(COUNT_HELPERS), {"run_id": run_id})).scalar_one()
    return count


async def read_team_of(connection: AsyncConnection, agent_id: UUID) -> UUID:
    team_id: UUID = (await connection.execute(text(READ_TEAM), {"agent_id": agent_id})).scalar_one()
    return team_id


async def read_helper(connection: AsyncConnection, run_id: UUID) -> HelperAnswer:
    return HelperAnswer(**(await connection.execute(text(READ_HELPER), {"run_id": run_id})).mappings().one())


async def list_memories(connection: AsyncConnection, run: Run) -> list[str]:
    values = {"agent_id": run.agent_id, "person_id": run.person_id}
    return list((await connection.execute(text(LIST_MEMORIES), values)).scalars())


async def add_memory(connection: AsyncConnection, run: Run, note: str) -> None:
    values = {"agent_id": run.agent_id, "person_id": run.person_id, "text": note}
    await connection.execute(text(ADD_MEMORY), values)


async def take_due(connection: AsyncConnection) -> DueTask | None:
    """Its next time is set at once, so nobody starts it twice."""
    row = (await connection.execute(text(TAKE_DUE))).mappings().one_or_none()
    return None if row is None else DueTask(**row)


async def find_caller(
    connection: AsyncConnection, key_hash: str, use: Literal["agents", "customer_passes"]
) -> Caller | None:
    values = {"key_hash": key_hash, "use": use}
    row = (await connection.execute(text(FIND_CALLER), values)).mappings().one_or_none()
    return None if row is None else Caller(**row)


async def find_agent(connection: AsyncConnection, caller: Caller, name: str) -> tuple[UUID, UUID] | None:
    """The agent and its team. None: this caller may not use it, or there is none."""
    row = (await connection.execute(text(FIND_AGENT), {**vars(caller), "name": name})).one_or_none()
    return None if row is None else (row.id, row.team_id)


async def count_open(connection: AsyncConnection, team_id: UUID) -> int:
    count: int = (await connection.execute(text(COUNT_OPEN), {"team_id": team_id})).scalar_one()
    return count


async def is_session_of(connection: AsyncConnection, caller: Caller, agent_id: UUID, session_id: UUID) -> bool:
    values = {**vars(caller), "agent_id": agent_id, "session_id": session_id}
    return (await connection.execute(text(FIND_SESSION), values)).scalar_one_or_none() is not None


async def read_run(connection: AsyncConnection, caller: Caller, run_id: UUID) -> RunFacts | None:
    row = (await connection.execute(text(READ_RUN), {**vars(caller), "run_id": run_id})).mappings().one_or_none()
    return None if row is None else RunFacts(**row)


# The conversation of one customer with one agent. There is one for each, so an app needs to keep no id.
FIND_CHAT = """
SELECT id FROM agents.sessions
WHERE agent_id = :agent_id AND customer_id = :customer_id AND application = :application ORDER BY created_at DESC
LIMIT 1
"""
LIST_TURNS = """
SELECT id, question, answer, status, created_at, finished_at FROM agents.runs
WHERE session_id = :session_id ORDER BY created_at, id
"""
COUNT_QUESTIONS = """
SELECT count(*) FROM agents.runs JOIN agents.sessions ON sessions.id = runs.session_id
WHERE sessions.customer_id = :customer_id AND runs.began = 'customer' AND runs.created_at > now() - interval '1 hour'
"""
# The chat is closed if the agent is off, if its live version serves nobody, or if its team may not serve customers.
READ_AGENT_FOR_CUSTOMERS = """
SELECT agents.team_id FROM control.agents
JOIN control.things ON things.id = agents.id AND things.is_on
JOIN control.agent_versions AS versions ON versions.id = agents.live_version_id AND versions.serves_customers
JOIN control.refund_rules AS allowed ON allowed.team_id = agents.team_id
WHERE agents.id = :agent_id
"""


@dataclass(frozen=True)
class Turn:
    id: UUID
    question: bytes
    answer: bytes | None
    status: Literal["queued", "running", "waiting", "done", "failed", "stopped"]
    created_at: datetime
    finished_at: datetime | None


async def find_chat(connection: AsyncConnection, agent_id: UUID, customer_id: UUID, application: str) -> UUID | None:
    values = {"agent_id": agent_id, "customer_id": customer_id, "application": application}
    session_id: UUID | None = (await connection.execute(text(FIND_CHAT), values)).scalar_one_or_none()
    return session_id


async def list_turns(connection: AsyncConnection, session_id: UUID) -> list[Turn]:
    rows = await connection.execute(text(LIST_TURNS), {"session_id": session_id})
    return [Turn(**row) for row in rows.mappings()]


async def count_questions(connection: AsyncConnection, customer_id: UUID) -> int:
    """Of this customer, in the last hour."""
    count: int = (await connection.execute(text(COUNT_QUESTIONS), {"customer_id": customer_id})).scalar_one()
    return count


async def read_team_that_serves(connection: AsyncConnection, agent_id: UUID) -> UUID | None:
    """None: this agent does not talk to customers at the moment."""
    values = {"agent_id": agent_id}
    team_id: UUID | None = (await connection.execute(text(READ_AGENT_FOR_CUSTOMERS), values)).scalar_one_or_none()
    return team_id


def write_messages(messages: Sequence[Message]) -> str:
    return json.dumps(messages, ensure_ascii=False)


def read_messages(content: str) -> list[Message]:
    messages: list[Message] = json.loads(content)
    return messages
