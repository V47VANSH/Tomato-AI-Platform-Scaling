"""What is deleted when its time is over, and what happens to the work of a program that has crashed.

Each service does it with its own database user, in a loop beside its work. An error there is only a line in a log, so
without these tests nobody would notice that personal data stays for ever.
"""

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from contextlib import suppress
from typing import Any

from agent_runtime.agents.worker import Timetable
from agent_runtime.knowledge.housekeeping import forget_old_searches
from eval_runner.gateway import Gateway
from eval_runner.runner import Runner
from sqlalchemy import URL
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from tomato_common.conversations import Conversations

from .console import AGENT_RUNTIME_TOKEN, ConsoleForTests
from .teams import Team
from .test_agents import Runtime, Workshop, say
from .test_evaluations import YES, Laboratory, answer
from .test_refunds import SupportChat, refund
from .throwaway_server import PASSWORD, Database

SECOND = 1  # is enough for one round. All of them rest for longer after it


def run_for_a_moment(database: Database, user: str, work: Callable[[AsyncEngine], Awaitable[Any]]) -> None:
    async def begin() -> None:
        engine = create_async_engine(
            URL.create("postgresql+asyncpg", user, PASSWORD, "127.0.0.1", database.port, database.name)
        )
        with suppress(TimeoutError):
            await asyncio.wait_for(work(engine), SECOND)
        await engine.dispose()

    asyncio.run(begin())


def tidy_up(database: Database) -> None:
    run_for_a_moment(
        database, "agent_runtime", lambda engine: Timetable(engine, Conversations(AGENT_RUNTIME_TOKEN)).run()
    )


def count(database: Database, table: str, column: str, value: object) -> int:
    with database.transaction("postgres") as owner:
        row = owner.execute(f"SELECT count(*) FROM {table} WHERE {column} = %s", [value]).fetchone()  # noqa: S608
        assert row is not None
        return int(row[0])


def change(database: Database, statement: str, *values: object) -> None:
    with database.transaction("postgres") as owner:
        assert owner.execute(statement, list(values)).rowcount > 0


def test_conversations_are_deleted_after_ninety_days(
    console: ConsoleForTests, database: Database, team_a: Team
) -> None:
    workshop = Workshop(console, Runtime(database), team_a)
    agent = workshop.add_live()
    workshop.runtime.model = [say("Hello"), say("Hello")]
    old, young = (workshop.ask(workshop.asha, agent, "Hello") for _ in range(2))
    workshop.runtime.work()
    for session, days in ((old, 91), (young, 89)):
        change(
            database,
            "UPDATE agents.sessions SET last_at = now() - make_interval(days => %s) WHERE id = %s",
            days,
            session,
        )
    tidy_up(database)
    assert [count(database, "agents.sessions", "id", session) for session in (old, young)] == [0, 1]
    assert [count(database, "agents.runs", "session_id", session) for session in (old, young)] == [0, 1]


def test_customers_are_deleted_with_all_that_is_theirs(
    console: ConsoleForTests, database: Database, team_a: Team
) -> None:
    chat = SupportChat(console, team_a, database)
    old, young = chat.enter(), chat.enter()
    for customer in (old, young):
        order = chat.order_of(customer, "Biryani House")
        chat.write(customer, "It was not there", refund(order, "Raita"), say("Done"))
    change(database, "UPDATE demo.customers SET created_at = now() - interval '91 days' WHERE id = %s", old)
    change(database, "UPDATE demo.customers SET created_at = now() - interval '89 days' WHERE id = %s", young)
    tidy_up(database)
    assert [count(database, "demo.customers", "id", one) for one in (old, young)] == [0, 1]
    for table in ("demo.orders", "demo.refunds"):  # a conversation has ninety days of its own, from its last message
        assert [count(database, table, "customer_id", one) > 0 for one in (old, young)] == [False, True], table


def test_searches_and_comparisons_are_deleted_after_ninety_days(
    console: ConsoleForTests, database: Database, team_a: Team
) -> None:
    workshop = Workshop(console, Runtime(database), team_a)
    base, _ = workshop.add_knowledge()
    add = """INSERT INTO knowledge.searches (base_id, asked_by_team, application, question, found, took_ms, searched_at)
             VALUES (%s, %s, 'chat', 'how much', '{}', 1, now() - make_interval(days => %s))"""
    for days in (91, 89):
        change(database, add, base, team_a.id, days)
    run_for_a_moment(database, "agent_runtime", forget_old_searches)
    assert count(database, "knowledge.searches", "base_id", base) == 1

    laboratory = Laboratory(console, team_a, database)
    runs = [laboratory.start(laboratory.add_dataset(YES), version_ids=laboratory.versions[:1])["id"] for _ in range(2)]
    laboratory.run(lambda _: answer("Yes"))
    for run, days in zip(runs, (91, 89), strict=True):
        change(
            database,
            "UPDATE control.eval_runs SET created_at = now() - make_interval(days => %s) WHERE id = %s",
            days,
            run,
        )

    async def clean(engine: AsyncEngine) -> None:
        nobody: Gateway = None  # type: ignore[assignment]  # it asks no model
        await Runner(engine, nobody).tidy_up()

    run_for_a_moment(database, "eval_runner", clean)
    assert [count(database, "control.eval_runs", "id", run) for run in runs] == [0, 1]


def test_the_work_of_a_program_that_crashed_is_not_done_twice(
    console: ConsoleForTests, database: Database, team_a: Team
) -> None:
    """Nobody knows whether its last tool did something. And whoever worked for it can stop."""
    workshop = Workshop(console, Runtime(database), team_a)
    helper = workshop.add_live()
    agent = workshop.add_live(helper)
    session = workshop.ask(workshop.asha, agent, "Hello")
    other = workshop.ask(workshop.asha, agent, "Hello")
    crashed, alive = (workshop.read(workshop.asha, agent, one)["id"] for one in (session, other))
    beat = "UPDATE agents.runs SET status = 'running', alive_at = now() - make_interval(secs => %s) WHERE id = %s"
    change(database, beat, 121, crashed)
    change(database, beat, 100, alive)
    add = """INSERT INTO agents.runs
             (session_id, agent_id, team_id, version_id, began, parent_run_id, question, question_shown)
             SELECT %s, id, team_id, live_version_id, 'helper', %s, 'x', 'x' FROM control.agents WHERE id = %s"""
    helping = str(uuid.uuid4())
    change(
        database,
        """INSERT INTO agents.sessions (id, agent_id, team_id, asked_by_team, application, title)
           VALUES (%s, %s, %s, %s, 'agent', 'Help')""",
        helping,
        helper,
        team_a.id,
        team_a.id,
    )
    change(database, add, helping, crashed, helper)

    tidy_up(database)
    turn = workshop.read(workshop.asha, agent, session)
    assert (turn["status"], "has stopped" in turn["problem"]) == ("failed", True)
    assert workshop.read(workshop.asha, agent, other)["status"] == "running"
    with database.transaction("postgres") as owner:
        assert owner.execute("SELECT status FROM agents.runs WHERE session_id = %s", [helping]).fetchone() == (
            "stopped",
        )
    workshop.runtime.work()  # the model would have nothing to say
    change(database, "DELETE FROM agents.runs WHERE id = %s", alive)
