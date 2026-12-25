"""The address for searches. What it finds is tried in the tests of the control plane, with a real database."""

import uuid

import httpx2
import pytest
from agent_runtime.app import create_runtime
from agent_runtime.embedder import Embedder
from agent_runtime.knowledge.search import NOTHING, Found, NotYours, Question, write
from agent_runtime.knowledge.storage import Hit
from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit

ADDRESS = "/internal/knowledge/search"
OURS = uuid.uuid4()


class PretendSearch:
    async def ask(self, question: Question) -> Found:
        if question.team_id != OURS:
            raise NotYours
        return Found(text=f"About {question.question}", count=1)


def ask(team: uuid.UUID, *, is_gateway: bool = True) -> httpx2.Response:
    client = TestClient(create_runtime(PretendSearch(), "right"))
    question = {"application": "a", "question": "leave", "question_to_keep": "leave"}
    form = {"base_id": str(uuid.uuid4()), "team_id": str(team), **question}
    return client.post(ADDRESS, json=form, headers={"Authorization": f"Bearer {'right' if is_gateway else 'wrong'}"})


def test_only_the_gateway_may_search() -> None:
    assert ask(OURS).json() == {"text": "About leave", "count": 1}
    assert ask(OURS, is_gateway=False).status_code == 401
    assert ask(uuid.uuid4()).status_code == 404


def test_a_model_reads_where_each_passage_comes_from() -> None:
    passage = uuid.UUID("01900000-0000-7000-8000-0000003f9a2c")
    hit = Hit(passage, uuid.uuid4(), "Refund rules", 3, "Cold food", "In full.", 0.9, has_words=True)
    assert "[3f9a2c] Refund rules, version 3, Cold food\nIn full." in write([hit])
    assert write([]) == NOTHING


async def answer(request: httpx2.Request) -> httpx2.Response:
    texts = request.read().count(b"text ")
    return httpx2.Response(200, json={"model": "small", "vectors": [[1.0]] * texts})


def test_many_texts_are_sent_in_parts() -> None:
    import asyncio

    http = httpx2.AsyncClient(transport=httpx2.MockTransport(answer), base_url="http://embedder")
    found = asyncio.run(Embedder(http).embed("passage", [f"text {number}" for number in range(70)]))
    assert len(found) == 70
