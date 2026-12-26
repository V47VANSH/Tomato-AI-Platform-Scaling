"""The addresses of the embedder, with pretend models."""

import os

import pytest
from embedder.app import create_embedder
from embedder.judge import Judge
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


def test_two_questions_are_compared(client: TestClient) -> None:
    answers = [client.post("/compare", json={"question": "a", "other": other}).json() for other in ("b", "a")]
    assert answers == [{"same": 0.0}, {"same": 1.0}]
    assert client.post("/compare", json={"question": "a", "other": ""}).status_code == 422


class HalfAJudge(Judge):
    """Without the file of the model. It is as sure as the test wants, one way and then the other."""

    def __init__(self, *sure: float) -> None:
        self.sure = list(sure)

    def _follows(self, first: str, second: str) -> float:
        return self.sure.pop(0)


@pytest.mark.parametrize(
    ("both_ways", "expected", "left"),
    [
        ((0.95, 0.92), 0.92, 0),
        ((0.92, 0.95), 0.92, 0),
        ((0.95, 0.1), 0.1, 0),
        ((0.1, 0.95), 0.1, 1),
        ((0.5, 0.6), 0.5, 0),
    ],
)
def test_each_must_follow_from_the_other(both_ways: tuple[float, float], expected: float, left: int) -> None:
    judge = HalfAJudge(*both_ways)
    assert judge.compare("a refund for groceries", "a refund") == expected
    assert len(judge.sure) == left  # a clear no is not asked again


def test_the_library_does_not_report_to_its_makers() -> None:
    assert os.environ["ORT_DISABLE_TELEMETRY"] == "1"
