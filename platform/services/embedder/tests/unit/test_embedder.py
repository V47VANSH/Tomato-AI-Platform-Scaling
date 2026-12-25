"""The addresses of the embedder, with pretend models."""

import pytest
from embedder.app import create_embedder
from embedder.model import NAME, Kind
from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit


class PretendModel:
    def embed(self, text: str, kind: Kind) -> list[float]:
        return [float(len(text)), 1.0 if kind == "question" else 0.0]


class PretendJudge:
    def compare(self, first: str, second: str) -> float:
        return 1.0 if first == second else 0.0


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_embedder(PretendModel(), PretendJudge(), at_once=1))


def test_each_text_gets_its_vector_in_the_same_order(client: TestClient) -> None:
    answer = client.post("/embed", json={"kind": "question", "texts": ["one", "three"]})
    assert answer.json() == {"model": NAME, "vectors": [[3.0, 1.0], [5.0, 1.0]]}


@pytest.mark.parametrize(
    "wrong",
    [{"kind": "question", "texts": []}, {"kind": "poem", "texts": ["a"]}, {"kind": "passage", "texts": ["a"] * 65}],
)
def test_what_makes_no_sense_is_refused(client: TestClient, wrong: dict[str, object]) -> None:
    assert client.post("/embed", json=wrong).status_code == 422


def test_a_question_is_compared_with_each_of_the_others(client: TestClient) -> None:
    answer = client.post("/compare", json={"question": "a", "others": ["b", "a"]})
    assert answer.json() == {"same": [0.0, 1.0]}
    assert client.post("/compare", json={"question": "a", "others": []}).status_code == 422
