"""How long texts are kept, who may read them, and what people think of answers."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from control_plane.database.connection import connect
from control_plane.repositories.snapshot import KEYS, TEAMS
from control_plane.services.kept import Forgetting

from .console import ConsoleForTests, Person
from .teams import Team
from .test_traces import add, trace
from .throwaway_server import Database, make_settings

DAYS_AGO_3 = (datetime.now(UTC) - timedelta(days=3)).isoformat()


@pytest.fixture
def admin(console: ConsoleForTests, team_a: Team) -> Person:
    return console.add_person("admin", team_a.id, "Admin")


@pytest.fixture
def developer(console: ConsoleForTests, team_a: Team) -> Person:
    return console.add_person("dev", team_a.id, "Developer")


def ask_of(
    console: ConsoleForTests, person: Person, team: Team, sent: dict[str, Any], what: str = "text"
) -> tuple[int, Any]:
    return console.ask(person, "GET", f"/api/teams/{team.id}/requests/{sent['request_id']}/{what}")


def make_application(console: ConsoleForTests, admin: Person, team: Team, name: str) -> str:
    form = {"name": name, "owner_id": str(admin.id)}
    made = console.ask(admin, "POST", f"/api/teams/{team.id}/applications", form)[1]
    return str(made["id"])


def set_texts(
    console: ConsoleForTests, person: Person, team: Team, application: str, readers: str, *, keeps: bool = True
) -> int:
    form = {"keeps_texts": keeps, "text_readers": readers}
    return console.ask(person, "PUT", f"/api/teams/{team.id}/kept/applications/{application}", form)[0]


def test_a_team_can_keep_texts_for_fewer_days(
    console: ConsoleForTests, telemetry: Database, database: Database, team_a: Team, team_b: Team, admin: Person
) -> None:
    old, new = trace(str(team_a.id), started_at=DAYS_AGO_3), trace(str(team_a.id))
    of_others = trace(str(team_b.id), started_at=DAYS_AGO_3)
    add(telemetry, old, new, of_others)
    assert ask_of(console, admin, team_a, old)[0] == 200
    assert console.ask(admin, "PUT", f"/api/teams/{team_a.id}/kept", {"text_days": 2})[0] == 204
    # At once nobody can read it, and within the hour it is gone.
    assert ask_of(console, admin, team_a, old)[0] == 404
    assert ask_of(console, admin, team_a, new)[0] == 200

    async def forget() -> None:
        connections = connect(make_settings(database))
        await Forgetting(connections.platform, connections.all_traces).forget()
        await connections.close()

    asyncio.run(forget())
    with telemetry.transaction("postgres") as owner:
        kept = owner.execute(
            "SELECT request_id::text FROM telemetry.trace_bodies WHERE team_id = ANY(%s)", [[team_a.id, team_b.id]]
        ).fetchall()
    assert {row[0] for row in kept} == {new["request_id"], of_others["request_id"]}


def test_the_gateways_hear_what_is_kept(
    console: ConsoleForTests, database: Database, team_a: Team, admin: Person
) -> None:
    def read() -> tuple[object, object]:
        with database.transaction("control_snapshot") as reader:
            teams = reader.execute(TEAMS.encode()).fetchall()
            keys = reader.execute(KEYS.encode()).fetchall()
        # The last field but one of a team, and the last but two of a key.
        of_team = next(one[-2] for one in teams if one[0] == team_a.id)
        return of_team, next(one[-3] for one in keys if one[0] == team_a.key)

    assert console.ask(admin, "PUT", f"/api/teams/{team_a.id}/default-route", {"route_id": str(team_a.route)})[0] == 204
    kept = console.ask(admin, "GET", f"/api/teams/{team_a.id}/kept")[1]
    assert (kept["text_days"], read()) == (7, (True, True))
    with database.transaction("postgres") as owner:
        row = owner.execute("SELECT application_id FROM control.api_keys WHERE id = %s", [team_a.key]).fetchone()
    assert row is not None
    assert set_texts(console, admin, team_a, str(row[0]), "role", keeps=False) == 204
    assert read() == (True, False)
    assert console.ask(admin, "PUT", f"/api/teams/{team_a.id}/kept", {"text_days": 0})[0] == 204
    assert read() == (False, False)


def test_an_application_can_have_fewer_readers(
    console: ConsoleForTests, telemetry: Database, team_a: Team, admin: Person, developer: Person
) -> None:
    application = make_application(console, admin, team_a, "salaries")
    sent, other = trace(str(team_a.id), application="salaries"), trace(str(team_a.id), application="lunch")
    add(telemetry, sent, other)
    past = f"/api/teams/{team_a.id}/past-requests"

    def seen_by(person: Person) -> tuple[int, set[str]]:
        found = console.ask(person, "GET", past)[1]
        return ask_of(console, person, team_a, sent)[0], {one["request_id"] for one in found}

    both = {sent["request_id"], other["request_id"]}
    assert seen_by(developer) == (200, both)
    assert set_texts(console, admin, team_a, application, "owner") == 204
    assert seen_by(developer) == (403, {other["request_id"]})
    assert seen_by(admin) == (200, both)
    assert set_texts(console, admin, team_a, application, "nobody") == 204
    assert seen_by(admin) == (403, {other["request_id"]})


def test_only_an_admin_opens_texts_again(console: ConsoleForTests, team_a: Team, team_b: Team, admin: Person) -> None:
    application = make_application(console, admin, team_a, "salaries")
    maker = console.add_person("maker", team_a.id, console.make_role(team_a.id, "application_keys.manage"))
    assert set_texts(console, maker, team_a, application, "nobody", keeps=False) == 204
    assert set_texts(console, maker, team_a, application, "owner", keeps=False) == 403
    assert set_texts(console, maker, team_a, application, "nobody") == 403
    assert console.ask(maker, "PUT", f"/api/teams/{team_a.id}/kept", {"text_days": 7})[0] == 403
    stranger = console.add_person("ravi", team_b.id, "Admin")
    assert set_texts(console, stranger, team_b, application, "role") == 404
    assert set_texts(console, admin, team_a, application, "role") == 204


def test_a_text_that_was_not_kept_says_so(
    console: ConsoleForTests, telemetry: Database, team_a: Team, admin: Person
) -> None:
    sent = trace(str(team_a.id), request_redacted={}, response_redacted=None)
    add(telemetry, sent)
    status, answer = ask_of(console, admin, team_a, sent)
    assert status == 404
    assert "was not kept" in str(answer)
    assert console.ask(admin, "GET", f"/api/teams/{team_a.id}/past-requests")[1] == []


def test_people_judge_answers(
    console: ConsoleForTests, telemetry: Database, team_a: Team, team_b: Team, admin: Person, developer: Person
) -> None:
    sent = trace(str(team_a.id))
    add(telemetry, sent)
    address = f"/api/teams/{team_a.id}/requests/{sent['request_id']}/opinion"
    assert console.ask(admin, "PUT", address, {"is_good": True, "reason": "wrong"})[0] == 422
    assert console.ask(admin, "PUT", address, {"is_good": True, "reason": None})[0] == 204
    assert console.ask(developer, "PUT", address, {"is_good": True, "reason": None})[0] == 204
    assert console.ask(developer, "PUT", address, {"is_good": False, "reason": "wrong"})[0] == 204
    assert ask_of(console, developer, team_a, sent, "opinions")[1] == {
        "mine": {"is_good": False, "reason": "wrong"},
        "good": 1,
        "bad": 1,
    }
    of_models = console.ask(admin, "GET", f"/api/teams/{team_a.id}/opinions")[1]
    assert of_models == [{"model": "groq/small", "good": 1, "bad": 1}]
    stranger = console.add_person("ravi", team_b.id, "Admin")
    of_b = f"/api/teams/{team_b.id}/requests/{sent['request_id']}/opinion"
    assert console.ask(stranger, "PUT", of_b, {"is_good": False, "reason": None})[0] == 404
    assert console.ask(stranger, "PUT", address, {"is_good": False, "reason": None})[0] in (403, 404)
    assert console.ask(admin, "DELETE", address)[0] == 204
    assert ask_of(console, admin, team_a, sent, "opinions")[1]["mine"] is None


def test_nobody_judges_what_is_not_there(console: ConsoleForTests, team_a: Team, admin: Person) -> None:
    address = f"/api/teams/{team_a.id}/requests/{uuid.uuid4()}/opinion"
    assert console.ask(admin, "PUT", address, {"is_good": True, "reason": None})[0] == 404
