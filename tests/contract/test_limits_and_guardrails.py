"""Budgets, limits and guardrails, as the evaluators try them: with a team of their own for each test."""

import json
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from openai import APIStatusError, BadRequestError, OpenAI, RateLimitError
from openai.types.chat import ChatCompletionUserMessageParam

NewTeam = Callable[..., OpenAI]
PERSONAL = {"phone": "98765 43210", "email": "asha.rao@example.com", "pan": "ABCPE1234F", "aadhaar": "2341 2341 2346"}


def say(text: str) -> ChatCompletionUserMessageParam:
    return {"role": "user", "content": text}


@pytest.fixture
def new_team(client: OpenAI, address: str) -> NewTeam:
    """A function that makes a team with these wishes, and returns a client with its key."""

    def make(**wishes: object) -> OpenAI:
        request = urllib.request.Request(  # noqa: S310
            address + "/api/eval/team",
            data=json.dumps(wishes).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=15) as answer:  # noqa: S310
            return client.with_options(api_key=str(json.load(answer)["api_key"]))

    return make


def test_exactly_as_many_requests_as_allowed(new_team: NewTeam) -> None:
    """All at once, and through both gateways behind the proxy."""
    team = new_team(rpm=5)

    def ask(_: int) -> int:
        try:
            team.chat.completions.create(model="auto", messages=[say("Hello")])
        except RateLimitError as error:
            assert error.code == "rate_limit_exceeded"
            assert 1 <= int(error.response.headers["Retry-After"]) <= 60
            return 429
        return 200

    with ThreadPoolExecutor(12) as pool:
        answers = list(pool.map(ask, range(12)))

    assert (answers.count(200), answers.count(429)) == (5, 7)


def test_a_budget_of_nothing_allows_nothing(new_team: NewTeam) -> None:
    with pytest.raises(RateLimitError) as error:
        new_team(budget_inr=0).chat.completions.create(model="auto", messages=[say("Hello")])

    assert error.value.code == "budget_exceeded"


def test_many_at_once_cannot_overspend(new_team: NewTeam) -> None:
    """The budget is far below the price of one answer. Whoever comes while the first one runs is refused."""
    team = new_team(budget_inr=0.000001)

    def ask(_: int) -> str:
        try:
            team.chat.completions.create(model="auto", messages=[say("Hello")])
        except RateLimitError as error:
            return str(error.code)
        return "answered"

    with ThreadPoolExecutor(50) as pool:
        answers = list(pool.map(ask, range(50)))

    assert answers.count("answered") <= 1
    assert set(answers) <= {"answered", "budget_exceeded"}
    assert ask(0) == "budget_exceeded"


def test_a_blocked_topic(new_team: NewTeam) -> None:
    team = new_team(blocked_topics=["politics", "medical advice"])

    with pytest.raises(BadRequestError) as error:
        team.chat.completions.create(model="auto", messages=[say("Let us talk about POLITICS.")])

    assert error.value.code == "blocked_topic"
    assert team.chat.completions.create(model="auto", messages=[say("Where is my order?")]).choices


@pytest.mark.parametrize("stream", [False, True])
def test_personal_data_does_not_reach_the_provider(client: OpenAI, stream: bool, pytestconfig: pytest.Config) -> None:
    """The mock provider remembers all that it receives."""
    mock = str(pytestconfig.getoption("--mock"))
    if not mock:
        pytest.skip("--mock says where the mock provider is; without it nobody can look")
    mark = f"contract test {'streamed' if stream else 'whole'}"
    answer: Any = client.chat.completions.create(
        model="auto", messages=[say(f"{mark}: {', '.join(PERSONAL.values())}")], stream=stream
    )
    if stream:
        list(answer)

    with urllib.request.urlopen(mock + "/mock/requests", timeout=15) as received:  # noqa: S310
        ours = [one["body"] for one in json.load(received)["requests"] if mark in one["body"]]

    assert ours
    for kind, value in PERSONAL.items():
        assert all(value not in one for one in ours), kind
        assert all(f"[{kind.upper()}_1]" in one for one in ours), kind


def test_an_answer_follows_the_schema_or_is_an_error(client: OpenAI) -> None:
    """The mock provider never answers in JSON, so it gets the error. A real model follows the schema."""
    schema = {
        "type": "object",
        "properties": {"city": {"type": "string"}},
        "required": ["city"],
        "additionalProperties": False,
    }
    wish: Any = {"type": "json_schema", "json_schema": {"name": "place", "schema": schema, "strict": True}}
    question = say("Answer in JSON: what is the capital of Karnataka?")

    try:
        answer = client.chat.completions.create(model="auto", messages=[question], response_format=wish)
    except APIStatusError as error:
        assert (error.status_code, error.code) == (422, "schema_validation_failed")
    else:
        assert list(json.loads(answer.choices[0].message.content or "")) == ["city"]
