"""The command that prepares the support chat, and the chat afterwards."""

import asyncio
import secrets
import uuid

import pytest
from agent_runtime.agents.api import Proof
from agent_runtime.customers.api import CustomerAddresses, CustomerQuestion, PassWish, Visit
from control_plane.database.connection import connect
from control_plane.settings import Settings
from control_plane.support_chat.prepare import NOT_READ_YET, Demo, prepare
from sqlalchemy.ext.asyncio import AsyncEngine
from tomato_common.conversations import Conversations

from .console import AGENT_RUNTIME_TOKEN, ConsoleForTests
from .teams import Team
from .test_agents import Runtime, say
from .test_knowledge import Runtime as Reader
from .throwaway_server import Database, describe_environment


@pytest.fixture(autouse=True)
def use_database(database: Database, monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in describe_environment(database).items():
        monkeypatch.setenv(name, value)


def run(demo: Demo) -> str:
    async def begin() -> str:
        database = connect(Settings())
        try:
            return await prepare(database, demo)
        finally:
            await database.close()

    return asyncio.run(begin())


def count_changes(database: Database) -> int:
    with database.transaction("control_platform") as platform:
        row = platform.execute("SELECT count(*) FROM audit.audit_log").fetchone()
    assert row is not None
    return int(row[0])


def test_one_command_opens_the_chat(database: Database, console: ConsoleForTests, team_a: Team) -> None:
    admin = console.add_person("vera", team_a.id, "Viewer")
    slug, key = f"support-{uuid.uuid4().hex[:8]}", f"tmt_{secrets.token_urlsafe(32)}"
    demo = Demo(slug, "auto", key, admin.email, patience=0)
    with pytest.raises(LookupError, match="run this command again"):
        run(demo)  # nobody has read the document
    assert NOT_READ_YET
    Reader(database).read_documents()
    assert f"{slug}-refund-helper" in run(demo)
    before = count_changes(database)
    run(demo)  # and once more changes nothing
    assert count_changes(database) == before

    runtime = Runtime(database)

    async def talk(engine: AsyncEngine) -> None:
        chat = CustomerAddresses(engine, Conversations(AGENT_RUNTIME_TOKEN))
        proof = Proof(f"Bearer {key}", "1.2.3.4")
        asha = await chat.add_visitor(proof, Visit(who="asha", address="1.1.1.1"))
        given = await chat.give_pass(proof, PassWish(agent=f"{slug}-refund-helper", customer_id=asha.customer_id))
        await chat.ask(Proof(f"Bearer {given.secret}", ""), CustomerQuestion(message="How long does it take?"))

    runtime.use(talk)
    runtime.model = [say("Three to five days.")]
    runtime.work()
    names = {one["function"]["name"] for one in runtime.questions[0]["tools"]}
    assert names == {"read_orders", "refund", f"{slug}-refund-policy__search"}

    [team] = [one for one in console.ask(admin, "GET", "/api/me")[1]["teams"] if one["slug"] == slug]
    refunds = console.ask(admin, "GET", f"/api/teams/{team['id']}/refunds")
    assert refunds[0] == 200 and refunds[1]["rules"]["ceiling_micro_inr"] == 5_000_000_000

    # Another model is a new version, and the key stays.
    run(Demo(slug, "small", key, admin.email, patience=0))
    with pytest.raises(LookupError, match="another team"):
        run(Demo(f"{slug}-2", "auto", key, "", patience=0))


@pytest.mark.parametrize("key", ["", "tmt_short", "x" * 47])
def test_a_key_that_somebody_could_guess_is_not_taken(key: str) -> None:
    with pytest.raises(LookupError, match="TOMATO_SUPPORT_KEY"):
        run(Demo("support-x", "auto", key, "", patience=0))
