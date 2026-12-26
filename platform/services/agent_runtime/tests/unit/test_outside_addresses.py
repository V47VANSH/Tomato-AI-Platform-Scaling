"""The addresses that programs outside can reach. What stands behind them is tried in the tests of the control plane."""

import uuid
from typing import cast

import httpx2
import pytest
from agent_runtime.agents.api import AgentAddresses, AgentRunAnswer, Proof, QuestionToAgent, RefusedCall
from agent_runtime.agents.networks import works_from
from agent_runtime.app import create_runtime
from agent_runtime.customers.api import Chat, CustomerAddresses, CustomerQuestion, NewCustomer, Visit
from agent_runtime.knowledge.search import Found, Question
from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit

RUN = uuid.uuid4()


class NoSearch:
    async def ask(self, question: Question) -> Found:
        raise AssertionError(question)


class Pretend:
    """The agents and the chat with customers in one. It notes who came, and lets in everybody with a key."""

    def __init__(self, *, is_behind_proxy: bool) -> None:
        self.is_behind_proxy = is_behind_proxy
        self.came: list[Proof] = []

    def _let_in(self, proof: Proof) -> None:
        self.came.append(proof)
        if not proof.authorization:
            raise RefusedCall(401, "invalid_api_key", "This key is wrong.")

    async def ask(self, proof: Proof, *question: str | QuestionToAgent | CustomerQuestion) -> AgentRunAnswer | None:
        self._let_in(proof)
        return AgentRunAnswer(id=RUN, session_id=RUN, status="queued") if len(question) == 2 else None

    async def read(self, proof: Proof, *run: uuid.UUID) -> AgentRunAnswer | Chat:
        self._let_in(proof)
        if run:
            return AgentRunAnswer(id=run[0], session_id=RUN, status="done", answer="Hello")
        return Chat(name="Asha", turns=[], refunds=[], orders=[])

    async def add_visitor(self, proof: Proof, visit: Visit) -> NewCustomer:
        self._let_in(proof)
        return NewCustomer(customer_id=RUN, name=visit.who)


def open_door(*, is_behind_proxy: bool = False) -> tuple[TestClient, Pretend]:
    pretend = Pretend(is_behind_proxy=is_behind_proxy)
    agents, customers = cast("AgentAddresses", pretend), cast("CustomerAddresses", pretend)
    app = create_runtime(NoSearch(), "right", agents, customers)
    return TestClient(app, client=("9.9.9.9", 1), headers={"Authorization": "Bearer key"}), pretend


def test_programs_ask_agents_and_read_answers() -> None:
    client, _ = open_door()
    asked = client.post("/v1/agents/refunds/runs", json={"message": "Hello"})
    assert (asked.status_code, asked.json()["status"]) == (202, "queued")
    assert client.get(f"/v1/agents/runs/{RUN}").json()["answer"] == "Hello"


def test_customers_come_and_write() -> None:
    client, _ = open_door()
    assert {person["who"] for person in client.get("/v1/customers/invented").json()} >= {"asha"}
    visit = {"who": "asha", "address": "1.1.1.1"}
    assert client.post("/v1/customers/visits", json=visit).status_code == 201
    assert client.get("/v1/customers/chat").json()["name"] == "Asha"
    assert client.post("/v1/customers/chat", json={"message": "Hello"}).status_code == 202


def test_a_refusal_looks_like_one_of_the_gateway() -> None:
    client, _ = open_door()
    error = {"message": "This key is wrong.", "type": "authentication_error", "code": "invalid_api_key", "param": None}
    for answer in (
        client.get(f"/v1/agents/runs/{RUN}", headers={"Authorization": ""}),
        client.get("/v1/customers/chat", headers={"Authorization": ""}),
    ):
        assert (answer.status_code, answer.json()) == (401, {"error": error})


@pytest.mark.parametrize("message", ["", "   ", "a\x00b", "x" * 20_001])
def test_what_is_no_question_goes_no_further(message: str) -> None:
    client, pretend = open_door()
    for address in ("/v1/agents/refunds/runs", "/v1/customers/chat"):
        answer: httpx2.Response = client.post(address, json={"message": message})
        assert answer.status_code == 422
    assert pretend.came == []


@pytest.mark.parametrize(
    ("is_behind_proxy", "headers", "expected"),
    [
        (False, {"X-Forwarded-For": "1.2.3.4"}, "9.9.9.9"),  # anybody can write that
        (True, {"X-Forwarded-For": "1.2.3.4, 203.0.113.7"}, "203.0.113.7"),  # only the last one is from our own proxy
        (True, {}, "9.9.9.9"),
    ],
)
def test_nobody_can_invent_their_address(is_behind_proxy: bool, headers: dict[str, str], expected: str) -> None:
    client, pretend = open_door(is_behind_proxy=is_behind_proxy)
    client.get("/v1/customers/chat", headers=headers)
    assert [proof.address for proof in pretend.came] == [expected]


@pytest.mark.parametrize(
    ("networks", "address", "expected"),
    [
        ([], "anything", True),
        (["10.0.0.0/8"], "10.1.2.3", True),
        (["10.0.0.0/8"], "11.0.0.1", False),
        (["10.0.0.0/8", "11.0.0.1/32"], "11.0.0.1", True),
        (["10.0.0.0/8"], "::ffff:10.1.2.3", True),  # the same computer, written in the new way
        (["2001:db8::/32"], "2001:db8::1", True),
        (["10.0.0.0/8"], "2001:db8::1", False),
        (["0.0.0.0/0"], "", False),  # nobody knows from where
    ],
)
def test_a_key_works_only_from_its_networks(networks: list[str], address: str, expected: bool) -> None:
    assert works_from(networks, address) is expected
