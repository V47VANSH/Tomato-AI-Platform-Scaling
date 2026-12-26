"""Every role against every address. What should happen is written down in who-may-do-what.md, by hand."""

import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from control_plane.api.person_access import list_addresses
from fastapi import FastAPI

from .console import PLATFORM, ConsoleForTests, Person
from .teams import Team

ROLES = ("Viewer", "Developer", "Manager", "Admin")
# What somebody hears who has no role in this place. They do not even learn whether the team exists.
NOT_YOURS = {"There is no such team, or you do not belong to it.", "This page is only for the Platform team."}
SIGN_OUT = "/api/me/sign-out"
# About oneself, and what each right means.
WITHOUT_A_ROLE = ["/api/me", "/api/me/password", SIGN_OUT, "/api/permissions"]


@dataclass(frozen=True)
class Line:
    method: str
    path: str
    in_team: frozenset[str]  # roles in the team of the address
    on_platform: frozenset[str]  # roles in the Platform team

    def fill(self, team: uuid.UUID) -> str:
        """The address with this team, and with ids that do not exist. So nothing is changed in this test."""
        address = self.path.replace("{team_id}", str(team)).replace("{period}", "day")
        while "{" in address:
            begin, end = address.index("{"), address.index("}") + 1
            address = address[:begin] + str(uuid.uuid4()) + address[end:]
        return address


def read_table() -> list[Line]:
    lines = []
    for row in Path(__file__).with_name("who-may-do-what.md").read_text().splitlines():
        cells = [cell.strip(" `") for cell in row.split("|")[1:-1]]
        if len(cells) == 10 and cells[1].startswith("/api/"):  # not a title
            marks = [cell == "x" for cell in cells[2:]]
            roles = [{role for role, mark in zip(ROLES, part, strict=True) if mark} for part in (marks[:4], marks[4:])]
            lines.append(Line(cells[0], cells[1], frozenset(roles[0]), frozenset(roles[1])))
    return lines


TABLE = read_table()


def is_let_in(status: int, answer: dict[str, Any]) -> bool:
    """The rest of a refusal does not matter: with an empty form or an unknown id, nobody gets further than the door."""
    assert status < 500, answer
    if status in (401, 403):
        return False
    return not (status == 404 and answer["detail"] in NOT_YOURS)


def ask_everywhere(
    console: ConsoleForTests, person: Person, team: uuid.UUID, new_password: str = ""
) -> set[tuple[str, str]]:
    """Return the addresses that let this person in. Without a new password nothing at all is changed."""
    found = set()
    for line in sorted(TABLE, key=lambda line: line.path == SIGN_OUT):  # last, because nothing works after it
        form = {"password": new_password} if line.path == "/api/me/password" else {}
        if is_let_in(*console.ask(person, line.method, line.fill(team), form if line.method != "GET" else None)):
            found.add((line.method, line.path))
    return found


def test_the_table_has_every_address(console: ConsoleForTests) -> None:
    app = console.client.app
    assert isinstance(app, FastAPI)
    assert sorted((line.method, line.path) for line in TABLE) == sorted(
        (address.method, address.path) for address in list_addresses(app)
    )


@pytest.mark.parametrize("role", ROLES)
def test_every_role_of_a_team_at_every_address(console: ConsoleForTests, team_a: Team, role: str) -> None:
    person = console.add_person("ann", team_a.id, role)
    expected = {(line.method, line.path) for line in TABLE if role in line.in_team}
    assert ask_everywhere(console, person, team_a.id) == expected


@pytest.mark.parametrize("role", ROLES)
def test_every_role_of_the_platform_at_every_address(console: ConsoleForTests, team_a: Team, role: str) -> None:
    person = console.add_person("olga", PLATFORM, role)
    expected = {(line.method, line.path) for line in TABLE if role in line.on_platform}
    assert ask_everywhere(console, person, team_a.id) == expected


def test_a_custom_role_opens_only_what_it_names(console: ConsoleForTests, team_a: Team) -> None:
    role = console.make_role(team_a.id, "guardrails.edit")
    person = console.add_person("noor", team_a.id, role)
    pages = ("guardrails", "guardrail-groups", "policies", "tool-rules")
    guardrails = {
        (line.method, line.path) for line in TABLE if line.path.split("/")[4:5] and line.path.split("/")[4] in pages
    }
    usage = [
        f"/api/teams/{{team_id}}/{page}"
        for page in (
            *("overview", "alerts", "guardrail-findings", "requests", "requests/{request_id}"),
            *("numbers", "downloads/numbers", "downloads/requests", "routes/{route_id}/report"),
            *("opinions", "requests/{request_id}/opinions", "requests/{request_id}/opinion"),
            "report-keys",  # has a right of its own
        )
    ]
    tools = {line.path for line in TABLE if "/tool-s" in line.path and "sign-in" in line.path}  # they need tools.use
    for_everybody = {
        (line.method, line.path) for line in TABLE if line.in_team == set(ROLES) and line.path not in tools.union(usage)
    }
    assert ask_everywhere(console, person, team_a.id) == for_everybody | guardrails


def test_the_admin_of_another_team_is_let_in_nowhere(console: ConsoleForTests, team_a: Team, team_b: Team) -> None:
    person = console.add_person("ravi", team_b.id, "Admin")
    assert {path for _, path in ask_everywhere(console, person, team_a.id)} == set(WITHOUT_A_ROLE)


def test_who_is_not_signed_in_is_let_in_nowhere(console: ConsoleForTests, team_a: Team) -> None:
    for line in TABLE:
        answer = console.client.request(line.method, line.fill(team_a.id), json={})
        assert (answer.status_code, line.path) == (401, line.path)


def test_an_account_that_cannot_be_used_opens_nothing(console: ConsoleForTests, team_a: Team) -> None:
    """Unknown here, disabled, or still with the password that somebody else has chosen."""
    stranger = console.sign_in_directly(f"{uuid.uuid4().hex}@tomato.example")
    disabled = console.add_person("kabir", team_a.id, "Admin")
    temporary = console.add_person("meera", team_a.id, "Admin")
    with console.database.transaction("control_platform") as platform:
        platform.execute("UPDATE control.users SET disabled_at = now() WHERE id = %s", [disabled.id])
        platform.execute("UPDATE control.users SET must_change_password = true WHERE id = %s", [temporary.id])
    for person in (stranger, disabled):  # with a real password: an empty one is refused before anybody looks who it is
        opened = ask_everywhere(console, person, team_a.id, new_password="chosen-by-myself")  # noqa: S106
        assert {path for _, path in opened} == {SIGN_OUT, "/api/permissions"}
    assert {path for _, path in ask_everywhere(console, temporary, team_a.id)} == set(WITHOUT_A_ROLE)
