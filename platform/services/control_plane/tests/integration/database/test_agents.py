"""Agents, from the console to the answer (docs/decisions/0059-agents-are-applications-v1.md).

As for documents, the console and the agent runtime work on the same database, each with its own user. The two gateways
are pretend ones here: the model says what a test has written down for it, and there is one tool.
"""

import asyncio
import json
import uuid
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from typing import Any

import httpx2
import pytest
from agent_runtime.agents import worker
from agent_runtime.agents.api import AgentAddresses, Proof, QuestionToAgent, RefusedCall
from agent_runtime.agents.engine import Engine
from agent_runtime.agents.gateway import Gateway, Passes
from agent_runtime.agents.worker import Timetable, Worker
from sqlalchemy import URL
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from tomato_common.conversations import Conversations

from .calls import ask_gateway
from .console import AGENT_RUNTIME_TOKEN, ConsoleForTests, Person
from .teams import Team
from .throwaway_server import PASSWORD, Database

PHONE = "98765 43210"


def say(text: str) -> dict[str, Any]:
    return {"content": text}


def call(name: str, /, **arguments: object) -> dict[str, Any]:
    function = {"name": name, "arguments": json.dumps(arguments)}
    return {"content": None, "tool_calls": [{"id": uuid.uuid4().hex, "type": "function", "function": function}]}


class Runtime:
    """The agent runtime, with its own database user."""

    def __init__(self, database: Database) -> None:
        self._database = database
        self.model: list[dict[str, Any]] = []  # what it says next
        self.questions: list[dict[str, Any]] = []  # what it was asked
        self.passes: list[dict[str, Any]] = []  # for whom
        self.tool: Callable[[dict[str, Any]], dict[str, Any]] = lambda _: {"content": [text("delivered")]}
        with database.transaction("postgres") as owner:  # what another test has asked, and nobody has answered
            owner.execute("DELETE FROM agents.runs WHERE status = 'queued'")

    async def _answer(self, request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.read())
        if request.url.path == "/internal/agent-passes":
            self.passes.append(body)
            return httpx2.Response(200, json={"secret": "a-pass", "ends_at": "2099-01-01T00:00:00Z"})
        assert request.headers["Authorization"] == "Bearer a-pass"
        if request.url.path == "/v1/chat/completions":
            self.questions.append(body)
            said = {"choices": [{"message": self.model.pop(0)}], "usage": {"total_tokens": 100}}
            return httpx2.Response(200, json=said, headers={"X-Tomato-Model": "small"})
        if body["method"] == "tools/list":
            tools = [{"name": "search", "description": "Search", "inputSchema": {"type": "object"}}]
            return httpx2.Response(200, json={"result": {"tools": [*tools, {"name": "other", "inputSchema": {}}]}})
        return httpx2.Response(200, json={"result": self.tool(body["params"])})

    def work(self) -> None:
        """Until nothing is left to do now."""

        async def begin(engine: AsyncEngine) -> None:
            http = httpx2.AsyncClient(transport=httpx2.MockTransport(self._answer), base_url="http://gateway")
            conversations = Conversations(AGENT_RUNTIME_TOKEN)
            timetable = Timetable(engine, conversations)
            worker = Worker(engine, Engine(engine, Gateway(http, http, Passes(http, "token")), conversations))
            while await timetable.start_one() or await worker.take_one():
                pass

        self.use(begin)

    def use[Answer](self, work: Callable[[AsyncEngine], Awaitable[Answer]]) -> Answer:
        async def begin() -> Answer:
            address = URL.create(
                "postgresql+asyncpg", "agent_runtime", PASSWORD, "127.0.0.1", self._database.port, self._database.name
            )
            engine = create_async_engine(address, hide_parameters=True)
            try:
                return await work(engine)
            finally:
                await engine.dispose()

        return asyncio.run(begin())


def text(words: str) -> dict[str, str]:
    return {"type": "text", "text": words}


class Workshop:
    """One team: dev builds agents, mina makes them live, and asha asks them."""

    def __init__(self, console: ConsoleForTests, runtime: Runtime, team: Team) -> None:
        self.console, self.runtime, self.team = console, runtime, team.id
        self.dev = console.add_person("dev", team.id, "Developer")
        self.mina = console.add_person("mina", team.id, "Manager")
        self.asha = console.add_person("asha", team.id, "Viewer")
        self.role = str(console.find_role(team.id, "Viewer"))

    def do(self, person: Person, method: str, path: str, body: object = None, expected: int = 200) -> Any:  # noqa: ANN401
        status, answer = self.console.ask(person, method, f"/api/teams/{self.team}{path}", body)
        assert status == expected, answer
        return answer

    def add_agent(self, **changes: object) -> str:
        wish = {"name": f"a-{uuid.uuid4().hex[:8]}", "title": "Helper", "role_id": self.role} | changes
        return str(self.do(self.dev, "POST", "/agents", wish, 201)["id"])

    def add_version(self, agent: str, *things: str, **changes: object) -> str:
        form = {"instructions": "Help people.", "model": "auto", "things": things} | changes
        return str(self.do(self.dev, "POST", f"/agents/{agent}/versions", form, 201)["id"])

    def release(self, agent: str, version: str, expected: int = 204) -> None:
        self.do(self.mina, "PUT", f"/agents/{agent}/live", {"version_id": version}, expected)

    def add_live(self, *things: str, **changes: object) -> str:
        agent = self.add_agent()
        self.release(agent, self.add_version(agent, *things, **changes))
        return agent

    def ask(self, person: Person, agent: str, question: str, **changes: object) -> str:
        form = {"question": question} | changes
        return str(self.do(person, "POST", f"/agents/{agent}/sessions", form, 201)["id"])

    def read(self, person: Person, agent: str, session: str) -> dict[str, Any]:
        """The last turn."""
        turn: dict[str, Any] = self.do(person, "GET", f"/agents/{agent}/sessions/{session}")["turns"][-1]
        return turn

    def add_knowledge(self) -> tuple[str, str]:
        """Its id, and the name of the function that searches in it."""
        name = f"kb-{uuid.uuid4().hex[:8]}"
        base = self.do(self.dev, "POST", "/knowledge", {"name": name, "description": "Orders"}, 201)["id"]
        [known] = [one for one in self.do(self.dev, "GET", "/knowledge") if one["id"] == base]
        return str(base), f"{known['name']}__search"


@pytest.fixture
def workshop(console: ConsoleForTests, database: Database, team_a: Team) -> Workshop:
    return Workshop(console, Runtime(database), team_a)


def test_an_agent_made_only_in_the_console_answers(workshop: Workshop) -> None:
    runtime = workshop.runtime
    base, search = workshop.add_knowledge()
    skill = workshop.do(
        workshop.dev, "POST", "/skills", {"name": "apology", "description": "How we say sorry", "content": "Once."}, 201
    )["id"]
    agent = workshop.add_agent()
    version = workshop.add_version(agent, base, skill)
    workshop.do(workshop.asha, "POST", f"/agents/{agent}/sessions", {"question": "Hello"}, 409)  # not live yet
    workshop.do(workshop.asha, "POST", f"/agents/{agent}/sessions", {"question": "Hello", "version_id": version}, 403)
    workshop.do(workshop.dev, "PUT", f"/agents/{agent}/live", {"version_id": version}, 403)
    workshop.release(agent, version)

    [name] = [one["name"] for one in workshop.do(workshop.dev, "GET", "/skills") if one["id"] == skill]
    runtime.model = [call(search, question="order 7"), call("read_skill", name=name), say(f"Sorry, {PHONE}")]
    session = workshop.ask(workshop.asha, agent, f"Where is my order? I am {PHONE}")
    assert workshop.read(workshop.asha, agent, session)["status"] == "queued"
    workshop.do(workshop.asha, "POST", f"/agents/{agent}/sessions/{session}/questions", {"question": "And?"}, 409)
    runtime.work()

    turn = workshop.read(workshop.asha, agent, session)
    assert (turn["status"], turn["answer"]) == ("done", f"Sorry, {PHONE}")
    assert [(step["kind"], step["result"]) for step in turn["steps"]] == [
        ("model", ""),
        ("tool", "delivered"),
        ("model", ""),
        ("skill", "Once."),
        ("model", "Sorry, [phone]"),
    ]
    first = runtime.questions[0]
    assert [tool["function"]["name"] for tool in first["tools"]] == [search, "read_skill"]  # not the other tool
    assert "How we say sorry" in first["messages"][0]["content"]
    assert runtime.passes[0] == {
        "agent_id": agent,
        "person_id": str(workshop.asha.id),
        "team_id": str(workshop.team),
    }

    # It knows what was said before.
    runtime.model = [say("Tomorrow")]
    workshop.do(workshop.asha, "POST", f"/agents/{agent}/sessions/{session}/questions", {"question": "And?"}, 204)
    runtime.work()
    assert workshop.read(workshop.asha, agent, session)["answer"] == "Tomorrow"
    assert PHONE in json.dumps(runtime.questions[-1]["messages"])


def test_who_reads_what_was_said(workshop: Workshop, team_b: Team) -> None:
    agent = workshop.add_live()
    workshop.runtime.model = [say(f"I have noted {PHONE}")]
    session = workshop.ask(workshop.asha, agent, f"Call {PHONE}")
    workshop.runtime.work()

    seen_by_dev = workshop.read(workshop.dev, agent, session)  # may read messages, without personal data
    assert (seen_by_dev["question"], seen_by_dev["answer"]) == ("Call [phone]", "I have noted [phone]")
    ravi = workshop.console.add_person("ravi", workshop.team, "Viewer")
    seen_by_ravi = workshop.read(ravi, agent, session)
    assert (seen_by_ravi["question"], seen_by_ravi["answer"], seen_by_ravi["steps"][0]["result"]) == ("", "", None)
    workshop.do(workshop.dev, "POST", f"/agents/{agent}/sessions/{session}/questions", {"question": "Me too"}, 403)

    stranger = workshop.console.add_person("stranger", team_b.id, "Admin")
    for team in (workshop.team, team_b.id):
        address = f"/api/teams/{team}/agents/{agent}"
        for path in ("", "/runs", f"/sessions/{session}"):
            assert workshop.console.ask(stranger, "GET", f"{address}{path}")[0] == 404
        assert workshop.console.ask(stranger, "POST", f"{address}/sessions", {"question": "Hello"})[0] == 404


def test_a_call_waits_for_a_person_and_then_goes_on(workshop: Workshop, database: Database) -> None:
    base, search = workshop.add_knowledge()
    agent = workshop.add_live(base)
    runtime = workshop.runtime

    def ask_first(_: dict[str, Any]) -> dict[str, Any]:
        found = ask_gateway(workshop.console, workshop.team, person=workshop.mina)
        if found["status"] == "approved":
            return {"content": [text("refunded")]}
        return {"isError": True, "content": [text("waits")], "_meta": {"tomato/waiting_call": found["id"]}}

    runtime.tool = ask_first
    runtime.model = [call(search, amount=900), say("It is refunded")]
    session = workshop.ask(workshop.mina, agent, "Refund order 7")
    runtime.work()
    turn = workshop.read(workshop.mina, agent, session)
    assert (turn["status"], turn["waits_for"]["is_mine"], len(turn["steps"])) == ("waiting", True, 1)
    runtime.work()  # nothing happens before somebody has decided

    boss = workshop.console.add_person("boss", workshop.team, "Manager")
    decision = f"/tool-calls/{turn['waits_for']['id']}"
    workshop.do(workshop.mina, "PUT", decision, {"is_approved": True}, 409)  # not for oneself, also not like this
    workshop.do(boss, "PUT", decision, {"is_approved": True}, 204)
    runtime.work()
    turn = workshop.read(workshop.mina, agent, session)
    assert (turn["status"], turn["answer"]) == ("done", "It is refunded")
    assert [step["result"] for step in turn["steps"]] == ["", "refunded", "It is refunded"]

    # Too late: it does not wait for ever.
    runtime.model = [call(search, amount=901)]
    session = workshop.ask(workshop.mina, agent, "Refund order 8")
    runtime.work()
    with database.transaction("postgres") as owner:
        owner.execute("UPDATE control.tool_calls SET ends_at = now() WHERE status = 'waiting'")
    runtime.work()
    assert "in time" in workshop.read(workshop.mina, agent, session)["problem"]


def test_what_is_switched_off_stops(workshop: Workshop) -> None:
    agent = workshop.add_live()
    session = workshop.ask(workshop.asha, agent, "Hello")
    run = workshop.read(workshop.asha, agent, session)["id"]
    stop = f"/agents/{agent}/sessions/{session}/runs/{run}/stop"
    ravi = workshop.console.add_person("ravi", workshop.team, "Viewer")
    workshop.do(ravi, "POST", stop, expected=403)
    workshop.do(workshop.asha, "POST", stop, expected=204)
    workshop.runtime.work()  # the model would have nothing to say
    assert workshop.read(workshop.asha, agent, session)["status"] == "stopped"

    form = {"title": "Helper", "role_id": workshop.role, "is_disabled": True}
    workshop.do(workshop.dev, "PUT", f"/agents/{agent}", form, 204)
    workshop.do(workshop.asha, "POST", f"/agents/{agent}/sessions", {"question": "Hello"}, 409)
    workshop.do(workshop.dev, "PUT", f"/agents/{agent}", form | {"is_disabled": False}, 204)
    workshop.runtime.model = [say("Here I am")]
    session = workshop.ask(workshop.asha, agent, "Hello")
    workshop.runtime.work()
    assert workshop.read(workshop.asha, agent, session)["answer"] == "Here I am"


def test_an_agent_gets_only_what_it_may_use(workshop: Workshop, team_b: Team) -> None:
    """Neither the knowledge of another team, nor a right that its maker does not have."""
    stranger = workshop.console.add_person("stranger", team_b.id, "Developer")
    wish = {"name": f"kb-{uuid.uuid4().hex[:8]}", "description": "Secret"}
    theirs = workshop.console.ask(stranger, "POST", f"/api/teams/{team_b.id}/knowledge", wish)[1]["id"]
    agent = workshop.add_agent()
    form = {"instructions": "Help.", "model": "auto", "things": [theirs]}
    workshop.do(workshop.dev, "POST", f"/agents/{agent}/versions", form, 422)
    wish = {"name": "boss", "title": "Boss", "role_id": str(workshop.console.find_role(workshop.team, "Admin"))}
    workshop.do(workshop.dev, "POST", "/agents", wish, 403)


def test_a_timetable_starts_an_agent_once(workshop: Workshop, database: Database) -> None:
    agent = workshop.add_live()
    form = {"name": "Morning", "question": "What is new?", "days": [1, 2, 3, 4, 5, 6, 7], "at_time": "08:00"}
    workshop.do(workshop.dev, "POST", f"/agents/{agent}/schedules", form, 201)
    with database.transaction("postgres") as owner:
        late = "UPDATE control.agent_schedules SET next_at = now() - interval '1 hour' WHERE agent_id = %s"
        owner.execute(late, [agent])
    workshop.runtime.model = [say("Nothing")]
    workshop.runtime.work()
    workshop.runtime.work()
    [run] = workshop.do(workshop.dev, "GET", f"/agents/{agent}/runs")
    assert (run["status"], run["began"], run["asked_by"], run["question"]) == (
        "done",
        "timetable",
        None,
        "What is new?",
    )
    assert workshop.runtime.passes[-1]["person_id"] is None
    [schedule] = workshop.do(workshop.dev, "GET", f"/agents/{agent}")["schedules"]
    assert schedule["next_at"][11:16] in ("02:30", "08:00")  # eight in the morning in India


def test_an_agent_asks_another_one(workshop: Workshop) -> None:
    helper = workshop.add_live()
    agent = workshop.add_live(helper)
    [name] = [one["name"] for one in workshop.do(workshop.dev, "GET", "/agents") if one["id"] == helper]
    workshop.runtime.model = [call(f"ask__{name}", question="How much is it?"), say("Seven rupees"), say("It is seven")]
    session = workshop.ask(workshop.asha, agent, "What does it cost?")
    workshop.runtime.work()
    turn = workshop.read(workshop.asha, agent, session)
    assert (turn["answer"], turn["steps"][1]["kind"], turn["steps"][1]["result"]) == (
        "It is seven",
        "helper",
        "Seven rupees",
    )
    assert workshop.do(workshop.asha, "GET", f"/agents/{helper}/sessions") == []  # that was not their conversation


def test_two_agents_that_ask_each_other_come_to_an_end(workshop: Workshop) -> None:
    first, second = workshop.add_live(), workshop.add_live()
    names = {one["id"]: one["name"] for one in workshop.do(workshop.dev, "GET", "/agents")}
    workshop.release(first, workshop.add_version(first, second))
    workshop.release(second, workshop.add_version(second, first))
    asking = [call(f"ask__{names[other]}", question="You?") for other in (second, first, second, first)]
    workshop.runtime.model = [*asking, say("c"), say("b"), say("a")]
    session = workshop.ask(workshop.asha, first, "Who does it?")
    workshop.runtime.work()
    assert workshop.read(workshop.asha, first, session)["status"] == "done"
    [last] = workshop.do(workshop.dev, "GET", f"/agents/{second}/runs")[:1]
    assert "Too many agents" in last["problem"]


def test_limits_of_a_run(workshop: Workshop) -> None:
    base, search = workshop.add_knowledge()
    agent = workshop.add_live(base, most_steps=2)
    workshop.runtime.model = [call(search), call(search), say("too late")]
    session = workshop.ask(workshop.asha, agent, "Hello")
    workshop.runtime.work()
    turn = workshop.read(workshop.asha, agent, session)
    assert (turn["status"], "2 times" in turn["problem"]) == ("failed", True)


def test_a_run_ends_at_its_tokens_and_without_an_answer(workshop: Workshop) -> None:
    base, search = workshop.add_knowledge()
    agent = workshop.add_live(base, most_tokens=1000)
    workshop.runtime.model = [call(search) for _ in range(10)]  # each time the model reads and writes 100 tokens
    session = workshop.ask(workshop.asha, agent, "Hello")
    workshop.runtime.work()
    turn = workshop.read(workshop.asha, agent, session)
    assert (turn["status"], "1000 tokens" in turn["problem"], workshop.runtime.model) == ("failed", True, [])

    workshop.runtime.model = [say("")]
    session = workshop.ask(workshop.asha, agent, "Hello")
    workshop.runtime.work()
    turn = workshop.read(workshop.asha, agent, session)
    assert (turn["status"], "empty answer" in turn["problem"]) == ("failed", True)


def test_somebody_stops_an_agent_at_its_work(workshop: Workshop) -> None:
    base, search = workshop.add_knowledge()
    agent = workshop.add_live(base)
    session = workshop.ask(workshop.asha, agent, "Hello")
    run = workshop.read(workshop.asha, agent, session)["id"]

    def stop_meanwhile(_: dict[str, Any]) -> dict[str, Any]:
        stop = f"/agents/{agent}/sessions/{session}/runs/{run}/stop"
        workshop.do(workshop.asha, "POST", stop, expected=204)
        return {"content": [text("delivered")]}

    workshop.runtime.tool = stop_meanwhile
    workshop.runtime.model = [call(search), say("This is asked no more")]
    workshop.runtime.work()
    turn = workshop.read(workshop.asha, agent, session)
    assert (turn["status"], turn["answer"], len(workshop.runtime.model)) == ("stopped", "", 1)


class SlowRuntime(Runtime):
    """Something in it takes long: the model, or the tool."""

    def __init__(self, database: Database, slow_question: bytes) -> None:
        super().__init__(database)
        self._slow_question = slow_question

    async def _answer(self, request: httpx2.Request) -> httpx2.Response:
        if self._slow_question in request.read():
            self.is_at_work.set()
            await asyncio.sleep(60)
        return await super()._answer(request)

    def work_until(self, meanwhile: Callable[[asyncio.Task[bool]], object]) -> None:
        """meanwhile: what happens as soon as it takes long."""

        async def begin(engine: AsyncEngine) -> None:
            self.is_at_work = asyncio.Event()
            http = httpx2.AsyncClient(transport=httpx2.MockTransport(self._answer), base_url="http://gateway")
            parts = Engine(engine, Gateway(http, http, Passes(http, "token")), Conversations(AGENT_RUNTIME_TOKEN))
            task = asyncio.create_task(Worker(engine, parts).take_one())
            await asyncio.wait_for(self.is_at_work.wait(), 10)
            meanwhile(task)
            await asyncio.wait([task], timeout=10)
            assert task.done()

        self.use(begin)


TO_MODEL, TO_TOOL = b'"messages"', b'"tools/call"'


def test_a_stopped_agent_does_not_wait_for_its_model(
    workshop: Workshop, database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(worker, "ALIVE_EVERY_SECONDS", 0.05)
    slow = SlowRuntime(database, TO_MODEL)
    agent = workshop.add_live()
    session = workshop.ask(workshop.asha, agent, "Hello")
    run = workshop.read(workshop.asha, agent, session)["id"]
    stop = f"/agents/{agent}/sessions/{session}/runs/{run}/stop"
    slow.work_until(lambda _: workshop.do(workshop.asha, "POST", stop, expected=204))
    assert workshop.read(workshop.asha, agent, session)["status"] == "stopped"


def test_a_newer_copy_of_the_program_goes_on(workshop: Workshop, database: Database) -> None:
    """At each release the old one is told to stop. What it was asking a model can be asked again."""
    slow_model, slow_tool = SlowRuntime(database, TO_MODEL), SlowRuntime(database, TO_TOOL)
    base, search = workshop.add_knowledge()
    agent = workshop.add_live(base)
    session = workshop.ask(workshop.asha, agent, "Hello")
    slow_model.work_until(lambda task: task.cancel())
    assert workshop.read(workshop.asha, agent, session)["status"] == "queued"
    workshop.runtime.model = [say("Hello")]
    workshop.runtime.work()
    assert workshop.read(workshop.asha, agent, session)["answer"] == "Hello"

    # A tool may have done something already, so its call is never made again.
    session = workshop.ask(workshop.asha, agent, "Hello")
    slow_tool.model = [call(search)]
    slow_tool.work_until(lambda task: task.cancel())
    assert workshop.read(workshop.asha, agent, session)["status"] == "running"
    with database.transaction("postgres") as owner:
        owner.execute("DELETE FROM agents.sessions WHERE id = %s", [session])


def test_what_a_model_does_wrong_is_told_to_it(workshop: Workshop, database: Database) -> None:
    base, search = workshop.add_knowledge()
    skill = {"name": "apology", "description": "How we say sorry", "content": "Once."}
    agent = workshop.add_live(base, workshop.do(workshop.dev, "POST", "/skills", skill, 201)["id"], remembers=True)
    broken = call(search)
    broken["tool_calls"][0]["function"]["arguments"] = "[1"
    workshop.runtime.model = [
        broken,
        call("unknown"),
        call("read_skill", name="nobody has it"),
        call("remember", note="  "),
        say("Sorry"),
    ]
    session = workshop.ask(workshop.asha, agent, "Hello")
    workshop.runtime.work()
    turn = workshop.read(workshop.asha, agent, session)
    told = [step["result"] for step in turn["steps"] if step["is_error"]]
    assert (turn["status"], len(told)) == ("done", 4), turn
    for words, result in zip(
        ("not a JSON object", "no tool unknown", "no such skill", "nothing to note"), told, strict=True
    ):
        assert words in result

    with database.transaction("postgres") as owner:
        add = """INSERT INTO agents.memories (agent_id, person_id, text)
                 SELECT %s, %s, 'note ' || number FROM generate_series(1, 50) AS number"""
        owner.execute(add, [agent, workshop.asha.id])
    workshop.runtime.model = [call("remember", note="One more"), say("I cannot")]
    session = workshop.ask(workshop.asha, agent, "Hello")
    workshop.runtime.work()
    assert "no room" in workshop.read(workshop.asha, agent, session)["steps"][1]["result"]


def test_what_a_team_cannot_make_of_an_agent(workshop: Workshop, team_b: Team) -> None:
    agent = workshop.add_agent()
    form = {"title": "Helper", "role_id": workshop.role}
    where = f"/agents/{agent}"
    stranger = workshop.console.add_person("stranger", team_b.id, "Developer")
    their_role = str(workshop.console.make_role(team_b.id, "agents.edit"))
    admin = str(workshop.console.find_role(workshop.team, "Admin"))
    for changes, status in (
        ({"role_id": their_role}, 422),
        ({"role_id": admin}, 403),  # more than its maker may do
        ({"owner_id": str(stranger.id)}, 422),
        ({"owner_id": str(workshop.asha.id)}, 204),
    ):
        workshop.do(workshop.dev, "PUT", where, form | changes, status)
    version = workshop.add_version(agent)
    workshop.release(agent, version)
    workshop.release(agent, version, 409)  # it is live already
    workshop.release(agent, str(uuid.uuid4()), 404)
    schedule = {"name": "Morning", "question": "What is new?", "days": [1], "at_time": "08:00"}
    workshop.do(workshop.dev, "PUT", f"{where}/schedules/{uuid.uuid4()}", schedule, 404)

    far = form | {"name": "far", "runs_elsewhere": True}
    elsewhere = workshop.do(workshop.dev, "POST", "/agents", far, 201)["id"]
    workshop.do(workshop.dev, "POST", f"/agents/{elsewhere}/versions", {"instructions": "Help.", "model": "auto"}, 422)
    workshop.do(workshop.dev, "POST", f"/agents/{elsewhere}/schedules", schedule, 422)
    workshop.do(workshop.dev, "POST", "/agents", far, 409)


def test_it_remembers_and_forgets(workshop: Workshop) -> None:
    agent = workshop.add_live(remembers=True)
    runtime = workshop.runtime
    runtime.model = [call("remember", note=f"Eats no onions, {PHONE}"), say("Noted")]
    workshop.ask(workshop.asha, agent, "I eat no onions")
    runtime.work()
    [note] = workshop.do(workshop.asha, "GET", f"/agents/{agent}/memories")
    assert note["text"] == "Eats no onions, [phone]"
    assert workshop.do(workshop.mina, "GET", f"/agents/{agent}/memories") == []
    workshop.do(workshop.mina, "DELETE", f"/agents/{agent}/memories/{note['id']}", expected=404)

    for person, knows in ((workshop.asha, True), (workshop.mina, False)):
        runtime.model = [say("Hello")]
        workshop.ask(person, agent, "Hello")
        runtime.work()
        assert ("no onions" in runtime.questions[-1]["messages"][0]["content"]) == knows
    workshop.do(workshop.asha, "DELETE", f"/agents/{agent}/memories/{note['id']}", expected=204)
    assert workshop.do(workshop.asha, "GET", f"/agents/{agent}/memories") == []


HOME = "192.0.2.1"  # from where the programs call


@contextmanager
def refuses(status: int) -> Iterator[None]:
    with pytest.raises(RefusedCall) as refused:
        yield
    assert refused.value.status == status


def test_a_program_asks_with_a_key(workshop: Workshop, database: Database, team_b: Team) -> None:
    agent = workshop.add_live()
    [name] = [one["name"] for one in workshop.do(workshop.dev, "GET", "/agents") if one["id"] == agent]

    def make_key(team: uuid.UUID) -> str:
        person = workshop.console.add_person("dev", team, "Developer")
        status, made = workshop.console.ask(person, "POST", f"/api/teams/{team}/own-keys", {"name": "mine"})
        assert status == 201, made
        return f"Bearer {made['secret']}"

    def ask(key: str, **changes: object) -> Any:  # noqa: ANN401
        question = QuestionToAgent.model_validate({"message": "Hello"} | changes)
        return workshop.runtime.use(
            lambda engine: AgentAddresses(engine, Conversations(AGENT_RUNTIME_TOKEN)).ask(
                Proof(key, HOME), name, question
            )
        )

    def read(key: str, run: uuid.UUID) -> Any:  # noqa: ANN401
        return workshop.runtime.use(
            lambda engine: AgentAddresses(engine, Conversations(AGENT_RUNTIME_TOKEN)).read(Proof(key, HOME), run)
        )

    ours, other = make_key(workshop.team), make_key(workshop.team)
    begun = ask(ours)
    workshop.runtime.model = [say("Hello yourself")]
    workshop.runtime.work()
    assert (read(ours, begun.id).status, read(ours, begun.id).answer) == ("done", "Hello yourself")
    with refuses(404):
        read(other, begun.id)  # a colleague
    with refuses(404):
        ask(other, session_id=begun.session_id)
    with refuses(404):
        ask(make_key(team_b.id))  # another team
    with database.transaction("postgres") as owner:
        owner.execute("UPDATE control.api_keys SET uses = '{models}' WHERE prefix = %s", [other[7:15]])
    for wrong in ("", "Bearer tmt_nonsense", other):
        with refuses(401):
            ask(wrong)
