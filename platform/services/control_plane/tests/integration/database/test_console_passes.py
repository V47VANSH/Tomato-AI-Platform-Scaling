"""A pass for the playground: who gets one, and what is in it."""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from control_plane.domain.passes import PassKeys
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .console import PLATFORM, ConsoleForTests
from .teams import Team
from .throwaway_server import ENCRYPTION_KEY  # it signs the passes as well


@pytest.mark.parametrize(("role", "status"), [("Viewer", 403), ("Developer", 201), ("Manager", 201), ("Admin", 201)])
def test_who_gets_one(console: ConsoleForTests, team_a: Team, role: str, status: int) -> None:
    """The same people as may have a key of their own."""
    person = console.add_person("asha", team_a.id, role)
    assert console.ask(person, "POST", f"/api/teams/{team_a.id}/passes")[0] == status


def test_nobody_gets_one_for_a_team_they_are_not_in(console: ConsoleForTests, team_a: Team, team_b: Team) -> None:
    """Also not the platform's own people: whoever plays, spends the team's money."""
    colleague = console.add_person("asha", team_b.id, "Admin")
    platform = console.add_person("boss", PLATFORM, "Admin")
    for team in (team_a.id, uuid.uuid4()):
        assert console.ask(colleague, "POST", f"/api/teams/{team}/passes")[0] == 404
        assert console.ask(platform, "POST", f"/api/teams/{team}/passes")[0] in {403, 404}
    assert console.ask(platform, "POST", f"/api/teams/{PLATFORM}/passes")[0] == 201


def test_a_pass_names_the_person_and_the_team_and_lasts_five_minutes(console: ConsoleForTests, team_a: Team) -> None:
    person = console.add_person("asha", team_a.id, "Developer")
    before = datetime.now(UTC)
    answer = console.client.post(f"/api/teams/{team_a.id}/passes", headers=person.headers)
    assert answer.headers["Cache-Control"] == "no-store"
    given = answer.json()
    claims = jwt.decode(given["secret"], options={"verify_signature": False})
    assert (claims["sub"], claims["team"]) == (str(person.id), str(team_a.id))
    ends_at = datetime.fromisoformat(given["ends_at"])
    assert before + timedelta(minutes=5) <= ends_at <= datetime.now(UTC) + timedelta(minutes=5)
    assert claims["exp"] == int(ends_at.timestamp())


def test_a_pass_opens_nothing_in_the_console(console: ConsoleForTests, team_a: Team) -> None:
    """It is made for the gateway. Whoever steals one has five minutes of a playground, and not of a console."""
    person = console.add_person("asha", team_a.id, "Admin")
    secret = console.ask(person, "POST", f"/api/teams/{team_a.id}/passes")[1]["secret"]
    answer = console.client.get("/api/me", headers={"Authorization": f"Bearer {secret}"})
    assert answer.status_code == 401


def test_a_new_pass_leaves_no_entry_in_the_audit_log(console: ConsoleForTests, team_a: Team) -> None:
    """Nothing changes, and there would be one each time somebody opens the playground."""
    person = console.add_person("asha", team_a.id, "Developer")
    entries = console.read_log(team_a.id)
    console.ask(person, "POST", f"/api/teams/{team_a.id}/passes")
    assert console.read_log(team_a.id) == entries


def test_the_gateways_can_check_it(console: ConsoleForTests, team_a: Team) -> None:
    person = console.add_person("asha", team_a.id, "Developer")
    secret = console.ask(person, "POST", f"/api/teams/{team_a.id}/passes")[1]["secret"]
    [told] = PassKeys(ENCRYPTION_KEY).describe()
    assert jwt.get_unverified_header(secret)["kid"] == told["id"]
    public = Ed25519PublicKey.from_public_bytes(jwt.utils.base64url_decode(told["public_key"].encode()))
    assert jwt.decode(secret, public, algorithms=["EdDSA"])["sub"] == str(person.id)
