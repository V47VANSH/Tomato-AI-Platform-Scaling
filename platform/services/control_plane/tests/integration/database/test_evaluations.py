"""Data sets and comparisons, from the console to the results (docs/decisions/0066-evaluations-v1.md).

The console and the eval runner work on the same database, each with its own user. The gateway is a pretend one here.
"""

import asyncio
import json
import uuid
from collections.abc import Callable
from typing import Any

import httpx2
import psycopg
import pytest
from control_plane.api.service_access import ServiceAccess
from control_plane.apps import create_internal_app
from control_plane.database.connection import connect
from control_plane.domain.passes import PassKeys
from control_plane.services.gateway_settings import GatewaySettings
from control_plane.settings import Settings
from eval_runner.gateway import Gateway, Passes
from eval_runner.runner import Runner
from fastapi.testclient import TestClient
from sqlalchemy import URL
from sqlalchemy.ext.asyncio import create_async_engine

from .console import ConsoleForTests, Person
from .teams import Team
from .throwaway_server import PASSWORD, Database, describe_environment

YES = {"message": "May I get it back?", "expected": "Yes"}

Say = Callable[[dict[str, Any]], httpx2.Response]


def answer(text: str, cost: int = 7) -> httpx2.Response:
    headers = {"X-Tomato-Cost-Micro-Inr": str(cost), "X-Request-Id": str(uuid.uuid4())}
    return httpx2.Response(200, json={"choices": [{"message": {"content": text}}]}, headers=headers)


class Laboratory:
    """One team with a prompt in two versions, and the eval runner with its own database user."""

    def __init__(self, console: ConsoleForTests, team: Team, database: Database) -> None:
        self.console, self.team, self.database = console, team.id, database
        self.dev = console.add_person("dev", team.id, "Developer")
        self.questions: list[dict[str, Any]] = []
        self.passes: list[dict[str, Any]] = []
        self.name = f"p-{uuid.uuid4().hex[:8]}"
        prompt = self.do("POST", "/prompts", {"name": self.name}, 201)["id"]
        self.full_name = next(one["name"] for one in self.do("GET", "/prompts") if one["id"] == prompt)
        texts = ("Say yes.", "Say yes to {{customer}}.")
        self.versions = [
            self.do("POST", f"/prompts/{prompt}/versions", {"messages": [{"role": "system", "content": text}]}, 201)[
                "id"
            ]
            for text in texts
        ]

    def do(self, method: str, path: str, body: object = None, expected: int = 200, person: Person | None = None) -> Any:  # noqa: ANN401
        status, content = self.console.ask(person or self.dev, method, f"/api/teams/{self.team}{path}", body)
        assert status == expected, content
        return content

    def add_dataset(self, *items: dict[str, Any]) -> str:
        dataset = str(self.do("POST", "/datasets", {"name": uuid.uuid4().hex}, 201)["id"])
        if items:
            self.do("POST", f"/datasets/{dataset}/items", {"items": items}, 204)
        return dataset

    def start(self, dataset: str, expected: int = 201, **changes: object) -> Any:  # noqa: ANN401
        wish = {"dataset_id": dataset, "version_ids": self.versions, "models": ["small", "large"]} | changes
        return self.do("POST", "/evaluations", wish, expected)

    def run(self, say: Say) -> None:
        """The eval runner, until nothing is left to do."""

        async def reply(request: httpx2.Request) -> httpx2.Response:
            body = json.loads(request.read())
            if request.url.path == "/internal/evaluation-passes":
                self.passes.append(body)
                return httpx2.Response(200, json={"secret": "a-pass", "ends_at": "2099-01-01T00:00:00Z"})
            assert request.headers["Authorization"] == "Bearer a-pass"
            self.questions.append(body)
            return say(body)

        async def begin() -> None:
            address = URL.create(
                "postgresql+asyncpg", "eval_runner", PASSWORD, "127.0.0.1", self.database.port, self.database.name
            )
            engine = create_async_engine(address, hide_parameters=True)
            http = httpx2.AsyncClient(transport=httpx2.MockTransport(reply), base_url="http://gateway")
            try:
                while await Runner(engine, Gateway(http, Passes(http, "token"))).take_one():
                    pass
            finally:
                await engine.dispose()

        asyncio.run(begin())

    def look(self, run: str) -> Any:  # noqa: ANN401
        return self.do("GET", f"/evaluations/{run}")


@pytest.fixture
def laboratory(console: ConsoleForTests, team_a: Team, database: Database) -> Laboratory:
    return Laboratory(console, team_a, database)


def number_of(question: dict[str, Any]) -> int:
    number: int = question["tomato"]["prompt"]["version"]
    return number


def test_two_versions_on_two_models(laboratory: Laboratory) -> None:
    """The brief: accuracy, delay and cost for all four combinations."""
    dataset = laboratory.add_dataset({**YES, "variables": {"customer": "Asha"}}, {**YES, "variables": {"customer": ""}})
    run = laboratory.start(dataset)["id"]
    assert laboratory.look(run)["evaluation"]["status"] == "queued"

    laboratory.run(lambda body: answer("Yes" if number_of(body) == 2 else "No", 9 if body["model"] == "large" else 3))

    inside = laboratory.look(run)
    assert (inside["evaluation"]["status"], inside["evaluation"]["done"], inside["evaluation"]["expected"]) == (
        "done",
        8,
        8,
    )
    found = [
        (one["number"], one["model"], one["accuracy"], one["right"], one["cost_micro_inr"])
        for one in inside["variants"]
    ]
    assert found == [(1, "large", 0, 0, 18), (1, "small", 0, 0, 6), (2, "large", 1, 2, 18), (2, "small", 1, 2, 6)]
    assert all(one["usual_ms"] is not None for one in inside["variants"])
    assert len(inside["items"]) == 2
    assert {one["reason"] for one in inside["items"][0]["answers"]} == {"", "Another text"}
    asked = laboratory.questions[0]
    assert asked["tomato"]["prompt"]["name"] == laboratory.full_name
    assert asked["messages"] == [{"role": "user", "content": "May I get it back?"}]
    assert laboratory.passes == [{"run_id": run}]


def test_fields_and_a_judge(laboratory: Laboratory) -> None:
    dataset = laboratory.add_dataset(
        {"expected": '{"refund": true, "amount": 5}', "scorer": "json_fields", "variables": {"customer": "A"}},
        {"expected": "Says sorry", "scorer": "judge", "variables": {"customer": "B"}},
    )
    laboratory.start(dataset, 422)  # nobody to judge
    run = laboratory.start(dataset, models=["small"], judge_model="wise")["id"]

    def say(body: dict[str, Any]) -> httpx2.Response:
        if body["model"] == "wise":
            assert "prompt" not in body.get("tomato", {})
            return answer('{"reason": "Only half", "verdict": "partly"}', 100)
        return answer('{"refund": true, "amount": 6}. Call 98765 43210' if number_of(body) == 1 else '{"refund": true}')

    laboratory.run(say)
    inside = laboratory.look(run)
    first, second = inside["variants"]
    assert (first["accuracy"], second["accuracy"]) == (0.25, 0.5)
    assert first["cost_micro_inr"] == 14  # without the judge
    assert inside["evaluation"]["judge_cost_micro_inr"] == 200
    assert "98765" not in json.dumps(inside)


def test_what_goes_wrong(laboratory: Laboratory) -> None:
    dataset = laboratory.add_dataset({**YES, "variables": {"customer": "A"}}, {**YES, "variables": {"customer": "B"}})

    def refuse(status: int, message: str) -> Say:
        return lambda _: httpx2.Response(status, json={"error": {"message": message}})

    one = laboratory.start(dataset, models=["secret"])["id"]
    laboratory.run(refuse(403, "You may not use it."))
    inside = laboratory.look(one)
    assert (inside["evaluation"]["status"], inside["variants"][0]["failed"]) == ("done", 2)
    assert inside["items"][0]["answers"][0]["error"] == "You may not use it."

    laboratory.questions.clear()
    other = laboratory.start(dataset)["id"]
    laboratory.run(refuse(429, "The budget is used up."))
    inside = laboratory.look(other)
    assert inside["evaluation"]["status"] == "failed"
    assert "The budget is used up." in inside["evaluation"]["problem"]
    assert len(laboratory.questions) <= 4  # and not all eight


def test_after_a_crash_nothing_is_asked_twice(laboratory: Laboratory) -> None:
    dataset = laboratory.add_dataset({**YES, "variables": {"customer": "A"}}, {**YES, "variables": {"customer": "B"}})
    run = laboratory.start(dataset)["id"]
    laboratory.run(lambda _: answer("Yes"))
    with laboratory.database.transaction("postgres") as owner:  # as if it had stopped after five answers
        owner.execute(
            """DELETE FROM control.eval_results WHERE id IN (
              SELECT results.id FROM control.eval_results AS results
              JOIN control.eval_variants AS variants ON variants.id = results.variant_id
              WHERE variants.run_id = %s LIMIT 3)""",
            [run],
        )
        owner.execute(
            "UPDATE control.eval_runs SET status = 'running', alive_at = now() - interval '2 minutes' WHERE id = %s",
            [run],
        )
    laboratory.questions.clear()
    laboratory.run(lambda _: answer("Yes"))
    assert len(laboratory.questions) == 3
    assert laboratory.look(run)["evaluation"]["done"] == 8


def test_before_it_costs_money(laboratory: Laboratory) -> None:
    empty = laboratory.add_dataset()
    assert "no question yet" in laboratory.start(empty, 422)["detail"]
    without = laboratory.add_dataset(YES)
    assert 'needs the variable "customer", and question 1' in laboratory.start(without, 422)["detail"]
    laboratory.start(without, 404, version_ids=[str(uuid.uuid4())])
    laboratory.start(without, 422, models=["small", "small"])
    first = laboratory.versions[:1]
    runs = [laboratory.start(without, version_ids=first)["id"] for _ in range(3)]
    laboratory.start(without, 409, version_ids=first)
    for run in runs:
        laboratory.do("POST", f"/evaluations/{run}/stop", None, 204)
    laboratory.run(lambda _: answer("Yes"))
    assert laboratory.questions == []
    not_an_object = {"items": [{"expected": "5", "scorer": "json_fields"}]}
    laboratory.do("POST", f"/datasets/{without}/items", not_an_object, 422)


def test_a_data_set_has_an_end(laboratory: Laboratory) -> None:
    dataset = laboratory.add_dataset(*[YES] * 499)
    laboratory.do("POST", f"/datasets/{dataset}/items", {"items": [YES] * 2}, 422)
    laboratory.do("POST", f"/datasets/{dataset}/items", {"items": [YES]}, 204)
    models = ["a", "b", "c"]  # 500 questions, two versions and three models
    assert "3,000 answers" in laboratory.start(dataset, 422, models=models)["detail"]


def test_another_team_sees_and_reaches_nothing(
    laboratory: Laboratory, console: ConsoleForTests, team_b: Team, database: Database
) -> None:
    dataset = laboratory.add_dataset({**YES, "variables": {"customer": "A"}})
    run = laboratory.start(dataset)["id"]
    stranger = console.add_person("ravi", team_b.id, "Admin")
    theirs = f"/api/teams/{team_b.id}"
    for method, path, body in (
        ("GET", f"/datasets/{dataset}", None),
        ("DELETE", f"/datasets/{dataset}", None),
        ("POST", f"/datasets/{dataset}/items", {"items": [YES]}),
        ("GET", f"/evaluations/{run}", None),
        ("POST", f"/evaluations/{run}/stop", None),
        ("POST", "/evaluations", {"dataset_id": dataset, "version_ids": laboratory.versions, "models": ["a"]}),
    ):
        assert console.ask(stranger, method, theirs + path, body)[0] == 404, path
    own = str(console.ask(stranger, "POST", f"{theirs}/datasets", {"name": "Mine"})[1]["id"])
    console.ask(stranger, "POST", f"{theirs}/datasets/{own}/items", {"items": [YES]})
    wish = {"dataset_id": own, "version_ids": laboratory.versions, "models": ["a"]}
    assert console.ask(stranger, "POST", f"{theirs}/evaluations", wish)[0] == 404
    # The database says no too, if our own code ever forgets to ask.
    with database.transaction("control_app", team_b.id) as app:
        assert app.execute("SELECT count(*) FROM control.eval_runs WHERE id = %s", [run]).fetchone() == (0,)
        assert app.execute("SELECT count(*) FROM control.eval_results").fetchone() == (0,)
    with pytest.raises(psycopg.errors.InsufficientPrivilege), database.transaction("eval_runner") as runner:
        runner.execute("SELECT messages FROM control.prompt_versions")


def test_the_runner_gets_a_pass_only_for_a_comparison_at_work(
    laboratory: Laboratory, database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, value in describe_environment(database).items():
        monkeypatch.setenv(name, value)
    connections = connect(Settings())
    keys = PassKeys("cHBwcHBwcHBwcHBwcHBwcHBwcHBwcHBwcHBwcHBwcHA=")
    access = ServiceAccess({"eval_runner": "right", "agent_runtime": "other"})
    app = create_internal_app(connections, access, GatewaySettings(connections.snapshot), pass_keys=keys)
    run = laboratory.start(laboratory.add_dataset({**YES, "variables": {"customer": "A"}}))["id"]
    with TestClient(app) as client:

        def ask(token: str) -> int:
            headers = {"Authorization": f"Bearer {token}"}
            return client.post("/internal/evaluation-passes", json={"run_id": run}, headers=headers).status_code

        assert (ask("right"), ask("wrong"), ask("other")) == (404, 401, 403)  # it is still in the queue
        with laboratory.database.transaction("postgres") as owner:
            owner.execute("UPDATE control.eval_runs SET status = 'running', alive_at = now() WHERE id = %s", [run])
        assert ask("right") == 200
        laboratory.do("POST", f"/evaluations/{run}/stop", None, 204)
        assert ask("right") == 404
