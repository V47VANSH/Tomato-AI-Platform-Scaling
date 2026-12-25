"""Keys, through the console's API. What a gateway makes of them is tested in test_snapshot.py and in Go."""

import hashlib
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from .console import PLATFORM, ConsoleForTests, Person
from .teams import Team


@pytest.fixture
def admin(console: ConsoleForTests, team_a: Team) -> Person:
    return console.add_person("admin", team_a.id, "Admin")


def wish(team: Team, role: uuid.UUID | None = None, **changes: object) -> dict[str, object]:
    ids = {"application_id": str(team.application), "role_id": str(role or team.role)}
    return {"name": "Chat", "environment": "production", **ids, **changes}


def test_a_new_key_is_shown_once_and_kept_as_a_hash(console: ConsoleForTests, team_a: Team, admin: Person) -> None:
    base = f"/api/teams/{team_a.id}/keys"
    status, made = console.ask(admin, "POST", base, wish(team_a, rpm_limit=30, days=10, uses=["tools", "models"]))
    assert status == 201
    assert made["secret"].startswith(made["prefix"])

    with console.database.transaction("control_platform") as platform:
        row = platform.execute("SELECT key_hash FROM control.api_keys WHERE id = %s", [made["id"]]).fetchone()
        stored = platform.execute("SELECT string_agg(log::text, ' ') FROM audit.audit_log AS log").fetchone()
    assert row == (hashlib.sha256(made["secret"].encode()).hexdigest(),)
    assert stored is not None
    assert made["secret"] not in stored[0]

    answer = console.client.get(base, headers=admin.headers)
    assert answer.headers["Cache-Control"] == "no-store"
    assert made["secret"] not in answer.text
    assert row[0] not in answer.text
    key = next(key for key in answer.json() if key["id"] == made["id"])
    end = datetime.fromisoformat(key.pop("expires_at"))
    assert abs(end - datetime.now(UTC) - timedelta(days=10)) < timedelta(minutes=1)
    assert {name: key[name] for name in key if name not in ("id", "created_at")} == {
        "name": "Chat",
        "prefix": made["prefix"],
        "owner_kind": "application",
        "owner_id": None,
        "owner": None,
        "role": "Tester",
        "application_id": str(team_a.application),
        "application": "support-chat",
        "environment": "production",
        "uses": ["models", "tools"],
        "rpm_limit": 30,
        "revoked_at": None,
        "works": True,
        "is_renewed": False,
    }


def test_no_answer_of_the_console_may_be_kept(console: ConsoleForTests, team_a: Team, admin: Person) -> None:
    for address in ("/api/me", f"/api/teams/{team_a.id}/keys", f"/api/teams/{uuid.uuid4()}", "/api/nothing"):
        assert console.client.get(address, headers=admin.headers).headers["Cache-Control"] == "no-store"
    answer = console.client.post(f"/api/teams/{team_a.id}/keys", json=wish(team_a), headers=admin.headers)
    assert (answer.status_code, answer.headers["Cache-Control"]) == (201, "no-store")


def test_a_key_that_nobody_revokes_works_for_ever_only_if_asked(
    console: ConsoleForTests, team_a: Team, admin: Person
) -> None:
    made = console.ask(admin, "POST", f"/api/teams/{team_a.id}/keys", wish(team_a))[1]
    keys = console.ask(admin, "GET", f"/api/teams/{team_a.id}/keys")[1]
    key = next(key for key in keys if key["id"] == made["id"])
    assert (key["expires_at"], key["rpm_limit"], key["uses"]) == (None, None, ["models"])


@pytest.mark.parametrize(
    "mistake",
    [
        {"application_id": "Chat Bot"},
        {"environment": "moon"},
        {"uses": []},
        {"uses": ["reports"]},
        {"rpm_limit": 0},
        {"days": 0},
        {"name": ""},
    ],
)
def test_a_wrong_wish_makes_no_key(
    console: ConsoleForTests, team_a: Team, admin: Person, mistake: dict[str, object]
) -> None:
    status, refusal = console.ask(admin, "POST", f"/api/teams/{team_a.id}/keys", wish(team_a, None, **mistake))
    assert (status, refusal["field"].split(".")[0]) == (422, next(iter(mistake)))


def test_a_key_never_gets_more_than_its_maker_has(
    console: ConsoleForTests, team_a: Team, team_b: Team, admin: Person
) -> None:
    role = console.make_role(team_a.id, "application_keys.manage", "usage.read")
    helper = console.add_person("helper", team_a.id, role)
    base = f"/api/teams/{team_a.id}/keys"
    assert console.ask(helper, "POST", base, wish(team_a, console.find_role(team_a.id, "Admin")))[0] == 403
    assert console.ask(helper, "POST", base, wish(team_a))[0] == 201
    assert console.ask(admin, "POST", base, wish(team_a, team_b.role))[0] == 404


def test_whoever_manages_keys_can_stop_any_of_them(console: ConsoleForTests, team_a: Team, admin: Person) -> None:
    base = f"/api/teams/{team_a.id}/keys"
    leaked = console.ask(admin, "POST", base, wish(team_a, console.find_role(team_a.id, "Admin")))[1]["id"]
    helper = console.add_person("helper", team_a.id, console.make_role(team_a.id, "application_keys.manage"))
    assert console.ask(helper, "DELETE", f"{base}/{leaked}")[0] == 204


def test_changing_and_revoking(console: ConsoleForTests, team_a: Team, admin: Person) -> None:
    address = f"/api/teams/{team_a.id}/keys/{team_a.key}"
    assert console.ask(admin, "PUT", address, {"name": "Chat 2", "rpm_limit": 5})[0] == 204
    assert console.ask(admin, "DELETE", address)[0] == 204
    for method, form in (("DELETE", None), ("PUT", {"name": "Back", "rpm_limit": None})):
        status, refusal = console.ask(admin, method, address, form)
        assert (status, "still works" in refusal["detail"]) == (404, True)
    key = console.ask(admin, "GET", f"/api/teams/{team_a.id}/keys")[1][0]
    assert (key["name"], key["rpm_limit"], key["works"]) == ("Chat 2", 5, False)
    assert [action for action, _, _ in console.read_changes(team_a.id, "key")] == ["key.changed", "key.revoked"]


def test_another_teams_key_does_not_exist(console: ConsoleForTests, team_a: Team, team_b: Team, admin: Person) -> None:
    address = f"/api/teams/{team_a.id}/keys/{team_b.key}"
    assert console.ask(admin, "DELETE", address)[0] == 404
    assert console.ask(admin, "PUT", address, {"name": "Mine", "rpm_limit": 1})[0] == 404


# A person's own key


def test_an_own_key_is_small_and_ends(console: ConsoleForTests, team_a: Team, admin: Person) -> None:
    dev = console.add_person("dev", team_a.id, "Developer")
    status, made = console.ask(dev, "POST", f"/api/teams/{team_a.id}/own-keys", {"name": "Laptop"})
    assert status == 201
    key = console.ask(dev, "GET", f"/api/teams/{team_a.id}/keys")[1][0]
    assert (key["id"], key["owner_id"], key["owner"], key["role"]) == (made["id"], str(dev.id), "Dev", None)
    assert (key["owner_kind"], key["environment"], key["rpm_limit"], key["uses"]) == (
        *("person", "development", 60),
        ["models", "tools", "agents"],
    )
    end = datetime.fromisoformat(key["expires_at"])
    assert abs(end - datetime.now(UTC) - timedelta(days=30)) < timedelta(minutes=1)
    for days in (0, 91):
        assert console.ask(dev, "POST", f"/api/teams/{team_a.id}/own-keys", {"name": "Laptop", "days": days})[0] == 422


def test_an_own_key_stops_with_its_owner(console: ConsoleForTests, team_a: Team, admin: Person) -> None:
    dev = console.add_person("dev", team_a.id, "Developer")
    console.ask(dev, "POST", f"/api/teams/{team_a.id}/own-keys", {"name": "Laptop"})
    assert console.ask(admin, "GET", f"/api/teams/{team_a.id}/keys")[1][0]["works"] is True
    assert console.ask(admin, "DELETE", f"/api/teams/{team_a.id}/members/{dev.id}")[0] == 204
    assert console.ask(admin, "GET", f"/api/teams/{team_a.id}/keys")[1][0]["works"] is False


def test_who_may_revoke_an_own_key(console: ConsoleForTests, team_a: Team, admin: Person) -> None:
    dev, colleague = (console.add_person(name, team_a.id, "Developer") for name in ("dev", "colleague"))
    own = f"/api/teams/{team_a.id}/own-keys"
    ids = [console.ask(dev, "POST", own, {"name": f"Laptop {number}"})[1]["id"] for number in range(2)]
    assert console.ask(colleague, "DELETE", f"{own}/{ids[0]}")[0] == 404
    assert console.ask(dev, "DELETE", f"{own}/{team_a.key}")[0] == 404  # one of an application is not theirs
    assert console.ask(dev, "DELETE", f"/api/teams/{team_a.id}/keys/{ids[0]}")[0] == 403
    assert console.ask(dev, "DELETE", f"{own}/{ids[0]}")[0] == 204
    assert console.ask(admin, "DELETE", f"/api/teams/{team_a.id}/keys/{ids[1]}")[0] == 204


def test_a_viewer_and_a_visitor_make_no_key(console: ConsoleForTests, team_a: Team) -> None:
    viewer = console.add_person("vera", team_a.id, "Viewer")
    assert console.ask(viewer, "POST", f"/api/teams/{team_a.id}/own-keys", {"name": "Laptop"})[0] == 403
    boss = console.add_person("boss", PLATFORM, "Admin")
    assert console.ask(boss, "GET", f"/api/teams/{team_a.id}/keys")[0] == 200
    assert console.ask(boss, "POST", f"/api/teams/{team_a.id}/own-keys", {"name": "Laptop"})[0] == 404
