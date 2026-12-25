"""Saved prompts, through the console's API and as the gateways get them (docs/decisions/0065)."""

import asyncio
import uuid
from typing import Any

import psycopg
import pytest
from control_plane.repositories.snapshot import read_snapshot
from sqlalchemy.ext.asyncio import create_async_engine

from .console import ConsoleForTests, Person
from .teams import Team
from .throwaway_server import PASSWORD, Database

TEXT = {"messages": [{"role": "system", "content": "Answer {{customer}}. Be {{ tone }}."}], "usual": {"tone": "kind"}}


class Desk:
    """A team with somebody who writes prompts, and two who release them."""

    def __init__(self, console: ConsoleForTests, team: Team) -> None:
        self.console, self.team = console, team
        self.dev = console.add_person("dev", team.id, "Developer")
        self.manager = console.add_person("mina", team.id, "Manager")
        self.other = console.add_person("omar", team.id, "Manager")
        self.admin = console.add_person("ada", team.id, "Admin")

    def do(self, person: Person, method: str, path: str, body: object = None, expected: int = 200) -> Any:  # noqa: ANN401
        status, content = self.console.ask(person, method, f"/api/teams/{self.team.id}{path}", body)
        assert status == expected, content
        return content

    def add_prompt(self) -> str:
        return str(self.do(self.dev, "POST", "/prompts", {"name": f"p-{uuid.uuid4().hex[:8]}"}, 201)["id"])

    def add_version(self, prompt: str, **changes: object) -> str:
        return str(self.do(self.dev, "POST", f"/prompts/{prompt}/versions", {**TEXT, **changes}, 201)["id"])

    def live(self, prompt: str) -> int | None:
        found = next(one for one in self.do(self.dev, "GET", "/prompts") if one["id"] == prompt)
        number: int | None = found["live_number"]
        return number


@pytest.fixture
def desk(console: ConsoleForTests, team_a: Team) -> Desk:
    return Desk(console, team_a)


def test_versions_and_their_variables(desk: Desk) -> None:
    prompt = desk.add_prompt()
    desk.add_version(prompt, note="First")
    desk.add_version(prompt, temperature=0.2, max_tokens=50, model="fast", answer_schema={"type": "object"})

    inside = desk.do(desk.dev, "GET", f"/prompts/{prompt}")

    second, first = inside["versions"]
    assert (first["number"], first["note"], first["made_by"], first["temperature"]) == (1, "First", "Dev", None)
    assert first["variables"] == [{"name": "customer", "usual": None}, {"name": "tone", "usual": "kind"}]
    assert (second["number"], second["temperature"], second["answer_schema"]) == (2, 0.2, {"type": "object"})
    wrong = {**TEXT, "usual": {"mood": "good"}}
    desk.do(desk.dev, "POST", f"/prompts/{prompt}/versions", wrong, 422)
    desk.do(desk.dev, "POST", f"/prompts/{prompt}/versions", {"messages": []}, 422)


def test_a_release_needs_somebody_else(desk: Desk) -> None:
    prompt = desk.add_prompt()
    first, second = desk.add_version(prompt), desk.add_version(prompt)
    releases = f"/prompts/{prompt}/releases"

    desk.do(desk.dev, "POST", releases, {"version_id": first, "note": "Better"}, 403)
    request = desk.do(desk.manager, "POST", releases, {"version_id": first, "note": "Better"}, 201)["request_id"]
    assert desk.live(prompt) is None
    desk.do(desk.other, "POST", releases, {"version_id": second, "note": "Mine"}, 409)  # one waits already

    decide = f"/change-requests/releases/{request}"
    desk.do(desk.manager, "PUT", decide, {"is_approved": True}, 409)  # their own
    desk.do(desk.dev, "PUT", decide, {"is_approved": True}, 403)
    desk.do(desk.other, "PUT", decide, {"is_approved": True}, 204)
    assert desk.live(prompt) == 1
    desk.do(desk.other, "PUT", decide, {"is_approved": True}, 409)

    # Refused, and approved after something else went live.
    request = desk.do(desk.manager, "POST", releases, {"version_id": second, "note": "New"}, 201)["request_id"]
    refusal = {"is_approved": False, "reason": "Too long"}
    desk.do(desk.other, "PUT", f"/change-requests/releases/{request}", refusal, 204)
    assert desk.live(prompt) == 1


def test_a_team_can_release_alone_if_its_admin_says_so(desk: Desk) -> None:
    prompt = desk.add_prompt()
    first, second = desk.add_version(prompt), desk.add_version(prompt)
    old = desk.do(desk.manager, "POST", f"/prompts/{prompt}/releases", {"version_id": first, "note": "New"}, 201)
    desk.do(desk.manager, "PUT", "/release-rule", {"needs_approval": False}, 403)
    desk.do(desk.admin, "PUT", "/release-rule", {"needs_approval": False}, 204)

    for version, number in ((second, 2), (first, 1), (second, 2)):  # forwards, back, and forwards again
        wish = {"version_id": version, "note": "Better"}
        assert desk.do(desk.manager, "POST", f"/prompts/{prompt}/releases", wish, 201) == {"request_id": None}
        assert desk.live(prompt) == number
    # What waits from before was asked when nothing was live, so nobody can approve it by mistake.
    desk.do(desk.other, "PUT", f"/change-requests/releases/{old['request_id']}", {"is_approved": True}, 409)


def test_other_labels_need_nobody(desk: Desk) -> None:
    prompt = desk.add_prompt()
    first = desk.add_version(prompt)
    desk.do(desk.dev, "PUT", f"/prompts/{prompt}/labels/production", {"version_id": first}, 422)
    desk.do(desk.dev, "PUT", f"/prompts/{prompt}/labels/staging", {"version_id": first}, 204)
    assert [one["label"] for one in desk.do(desk.dev, "GET", f"/prompts/{prompt}")["labels"]] == ["staging"]
    desk.do(desk.dev, "DELETE", f"/prompts/{prompt}/labels/staging", None, 204)
    desk.do(desk.dev, "DELETE", f"/prompts/{prompt}/labels/staging", None, 404)


def test_nobody_else_can_reach_them(console: ConsoleForTests, desk: Desk, team_b: Team) -> None:
    prompt = desk.add_prompt()
    version = desk.add_version(prompt)
    request = desk.do(desk.manager, "POST", f"/prompts/{prompt}/releases", {"version_id": version, "note": "New"}, 201)[
        "request_id"
    ]
    stranger = console.add_person("eve", team_b.id, "Admin")
    theirs = f"/api/teams/{team_b.id}"
    mine = console.ask(stranger, "POST", f"{theirs}/prompts", {"name": "theirs"})[1]["id"]

    assert prompt not in str(console.ask(stranger, "GET", f"{theirs}/prompts"))
    for method, path, body in (
        ("GET", f"/prompts/{prompt}", None),
        ("PUT", f"/prompts/{prompt}", {"description": "Mine"}),
        ("DELETE", f"/prompts/{prompt}", None),
        ("POST", f"/prompts/{prompt}/versions", TEXT),
        ("PUT", f"/prompts/{prompt}/labels/staging", {"version_id": version}),
        ("PUT", f"/prompts/{mine}/labels/staging", {"version_id": version}),
        ("POST", f"/prompts/{prompt}/releases", {"version_id": version, "note": "Mine"}),
        ("PUT", f"/change-requests/releases/{request}", {"is_approved": True}),
    ):
        assert console.ask(stranger, method, theirs + path, body)[0] == 404, path
    assert desk.live(prompt) is None


def test_the_database_wants_the_second_person_too(database: Database, desk: Desk) -> None:
    prompt = desk.add_prompt()
    version = desk.add_version(prompt)
    label = """INSERT INTO control.prompt_labels (prompt_id, team_id, label, version_id, changed_by)
               VALUES (%s, %s, %s, %s, %s)"""
    person = uuid.UUID(str(desk.manager.id))
    values = [prompt, desk.team.id, "production", version, person]
    with (
        pytest.raises(psycopg.errors.CheckViolation, match="a second person"),
        database.transaction("control_app", desk.team.id, person) as app,
    ):
        app.execute(label.encode(), values)
    with (
        pytest.raises(psycopg.errors.InsufficientPrivilege),
        database.transaction("control_app", desk.team.id, person) as app,
    ):
        app.execute("UPDATE control.prompt_versions SET note = 'x' WHERE id = %s", [version])


@pytest.mark.usefixtures("models")  # and with them the default route, without which no team reaches a gateway
def test_what_the_gateways_get(database: Database, desk: Desk) -> None:
    prompt = desk.add_prompt()
    desk.do(desk.admin, "PUT", "/release-rule", {"needs_approval": False}, 204)
    versions = [desk.add_version(prompt) for _ in range(22)]
    wish = {"version_id": versions[0], "note": "The first is the best"}
    desk.do(desk.manager, "POST", f"/prompts/{prompt}/releases", wish, 201)

    async def read() -> dict[str, Any]:
        engine = create_async_engine(database.migrator_address().set(username="control_snapshot", password=PASSWORD))
        async with engine.connect() as connection:
            snapshot = await read_snapshot(connection)
        await engine.dispose()
        return snapshot

    snapshot = asyncio.run(read())
    [found] = [one for one in snapshot["prompts"] if str(one["id"]) == prompt]
    assert found["labels"] == {"production": 1}
    assert [one["number"] for one in found["versions"]] == [1, *range(3, 23)]  # the newest twenty, and the one in use

    lists = {one["id"]: {thing["id"] for thing in one["things"]} for one in snapshot["access"]}
    has = {member["team_id"]: prompt in lists[member["access"]] for member in snapshot["members"]}
    assert [team for team, may_use in has.items() if may_use] == [desk.team.id]
