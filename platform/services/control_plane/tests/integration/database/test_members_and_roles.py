"""People and roles of a team, through the console's API. `rights` tests what the database refuses by itself."""

import uuid

import pytest

from .console import PLATFORM, ConsoleForTests, Person
from .teams import Team


@pytest.fixture
def admin(console: ConsoleForTests, team_a: Team) -> Person:
    return console.add_person("admin", team_a.id, "Admin")


def members_of(console: ConsoleForTests, person: Person, team: Team) -> dict[str, str]:
    """Id -> role."""
    status, members = console.ask(person, "GET", f"/api/teams/{team.id}/members")
    assert status == 200
    return {member["id"]: member["role"] for member in members}


# The frame of a team


def test_the_frame_says_who_i_am_here(console: ConsoleForTests, team_a: Team, admin: Person) -> None:
    status, frame = console.ask(admin, "GET", f"/api/teams/{team_a.id}")
    assert status == 200
    assert (frame["team"]["id"], frame["role"]) == (str(team_a.id), "Admin")
    assert "members.manage" in frame["permissions"]
    visitor = console.add_person("olga", PLATFORM, "Viewer")
    status, frame = console.ask(visitor, "GET", f"/api/teams/{team_a.id}")
    assert (status, frame["role"], frame["permissions"]) == (200, None, [])


# People


def test_only_who_needs_the_emails_sees_them(console: ConsoleForTests, team_a: Team, admin: Person) -> None:
    def look(person: Person) -> str | None:
        members = console.ask(person, "GET", f"/api/teams/{team_a.id}/members")[1]
        email: str | None = next(one["email"] for one in members if one["id"] == str(admin.id))
        return email

    def look_in_the_file(person: Person) -> bool:
        return admin.email in str(console.ask(person, "GET", f"/api/teams/{team_a.id}/settings-file"))

    application = {"name": "menus", "description": "", "owner_id": str(admin.id)}
    assert console.ask(admin, "POST", f"/api/teams/{team_a.id}/applications", application)[0] == 201
    viewer, manager = (console.add_person(role.lower(), team_a.id, role) for role in ("Viewer", "Manager"))
    from_the_platform = console.add_person("olga", PLATFORM, "Viewer")
    assert [look(person) for person in (admin, manager, viewer, from_the_platform)] == [admin.email] * 2 + [None] * 2
    seen = [look_in_the_file(person) for person in (admin, manager, viewer, from_the_platform)]
    assert seen == [True, True, False, False]


def test_adding_changing_and_removing_a_person(console: ConsoleForTests, team_a: Team, admin: Person) -> None:
    ravi = console.add_person("ravi")
    form = {"email": ravi.email.upper(), "role_id": str(console.find_role(team_a.id, "Viewer"))}
    assert console.ask(admin, "POST", f"/api/teams/{team_a.id}/members", form) == (201, {"id": str(ravi.id)})
    assert members_of(console, admin, team_a)[str(ravi.id)] == "Viewer"

    status, refusal = console.ask(admin, "POST", f"/api/teams/{team_a.id}/members", form)
    assert (status, refusal["detail"]) == (409, "This person belongs to the team already.")

    address = f"/api/teams/{team_a.id}/members/{ravi.id}"
    manager = {"role_id": str(console.find_role(team_a.id, "Manager"))}
    for _ in range(2):  # twice the same is no second change
        assert console.ask(admin, "PUT", address, manager)[0] == 204
    assert members_of(console, admin, team_a)[str(ravi.id)] == "Manager"

    assert console.ask(admin, "DELETE", address)[0] == 204
    assert str(ravi.id) not in members_of(console, admin, team_a)
    assert console.ask(admin, "DELETE", address)[0] == 404
    assert console.ask(admin, "PUT", address, manager)[0] == 404

    assert console.read_changes(team_a.id, "member") == [
        ("member.added", None, {"role": "Viewer"}),
        ("member.role_changed", {"role": "Viewer"}, {"role": "Manager"}),
        ("member.removed", {"role": "Manager"}, None),
    ]


def test_who_has_no_account_cannot_be_added(console: ConsoleForTests, team_a: Team, admin: Person) -> None:
    form = {"email": "nobody@tomato.example", "role_id": str(console.find_role(team_a.id, "Viewer"))}
    status, refusal = console.ask(admin, "POST", f"/api/teams/{team_a.id}/members", form)
    assert (status, "Nobody has an account" in refusal["detail"]) == (404, True)


def test_a_role_of_another_team_does_not_exist(
    console: ConsoleForTests, team_a: Team, team_b: Team, admin: Person
) -> None:
    ravi = console.add_person("ravi", team_a.id)
    for role in (team_b.role, console.find_role(PLATFORM, "Viewer"), uuid.uuid4()):
        form = {"role_id": str(role)}
        assert console.ask(admin, "PUT", f"/api/teams/{team_a.id}/members/{ravi.id}", form)[0] == 404
        form["email"] = console.add_person("new").email
        assert console.ask(admin, "POST", f"/api/teams/{team_a.id}/members", form)[0] == 404


def test_in_the_platform_team_only_its_own_roles_are_given(console: ConsoleForTests) -> None:
    """The shared Admin would look the same there, and could do nothing for the platform."""
    boss = console.add_person("boss", PLATFORM, "Admin")
    ravi = console.add_person("ravi")
    status, roles = console.ask(boss, "GET", f"/api/teams/{PLATFORM}/roles")
    assert status == 200
    assert not any(role["is_shared"] for role in roles)
    form = {"email": ravi.email, "role_id": str(console.find_role(uuid.uuid4(), "Admin"))}
    assert console.ask(boss, "POST", f"/api/teams/{PLATFORM}/members", form)[0] == 404
    form["role_id"] = str(console.find_role(PLATFORM, "Viewer"))
    assert console.ask(boss, "POST", f"/api/teams/{PLATFORM}/members", form)[0] == 201


def test_nobody_gives_or_takes_more_than_they_have(console: ConsoleForTests, team_a: Team, admin: Person) -> None:
    """Somebody who may only manage members would otherwise make themselves an admin, or remove the real ones."""
    helper = console.add_person("helper", team_a.id, console.make_role(team_a.id, "members.manage", "usage.read"))
    other = console.add_person("other", team_a.id, team_a.role)  # may only read usage
    everything = {"role_id": str(console.find_role(team_a.id, "Admin"))}
    little = {"role_id": str(team_a.role)}
    base = f"/api/teams/{team_a.id}/members"

    for person in (helper, other):
        status, refusal = console.ask(helper, "PUT", f"{base}/{person.id}", everything)
        assert (status, "rights that you have yourself" in refusal["detail"]) == (403, True)
    assert console.ask(helper, "POST", base, {"email": console.add_person("x").email, **everything})[0] == 403
    for method, form in (("PUT", little), ("DELETE", None)):
        status, refusal = console.ask(helper, method, f"{base}/{admin.id}", form)
        assert (status, "rights that you do not have yourself" in refusal["detail"]) == (403, True)

    assert console.ask(helper, "DELETE", f"{base}/{other.id}")[0] == 204
    assert members_of(console, admin, team_a)[str(admin.id)] == "Admin"


def test_the_last_admin_stays(console: ConsoleForTests, team_a: Team, admin: Person) -> None:
    address = f"/api/teams/{team_a.id}/members/{admin.id}"
    for method, form in (("DELETE", None), ("PUT", {"role_id": str(team_a.role)})):
        status, refusal = console.ask(admin, method, address, form)
        assert (status, "at least one admin" in refusal["detail"]) == (409, True)
    assert members_of(console, admin, team_a)[str(admin.id)] == "Admin"


# Roles


def test_the_list_of_rights_explains_each(console: ConsoleForTests, admin: Person) -> None:
    status, rights = console.ask(admin, "GET", "/api/permissions")
    assert (status, len(rights)) == (200, 39)
    assert all(right["meaning"] for right in rights)
    assert {right["name"] for right in rights if right["is_platform"]} == {
        right["name"] for right in rights if right["name"].startswith("platform.")
    }


def test_roles_come_with_how_often_they_are_used(console: ConsoleForTests, team_a: Team, admin: Person) -> None:
    status, roles = console.ask(admin, "GET", f"/api/teams/{team_a.id}/roles")
    assert status == 200
    # The default ones first, the one with the fewest rights at the top. "Tester" belongs to the team.
    assert [role["name"] for role in roles] == ["Viewer", "Developer", "Manager", "Admin", "Tester"]
    assert [(role["people"], role["keys"]) for role in roles] == [(0, 0), (0, 0), (0, 0), (1, 0), (1, 1)]
    assert [role["is_shared"] for role in roles] == [True, True, True, True, False]


def test_making_changing_and_removing_a_role(console: ConsoleForTests, team_a: Team, admin: Person) -> None:
    base = f"/api/teams/{team_a.id}/roles"
    status, made = console.ask(
        admin, "POST", base, {"name": " Reader ", "permissions": ["usage.read", "messages.read"]}
    )
    assert status == 201
    ravi = console.add_person("ravi", team_a.id, uuid.UUID(made["id"]))
    assert console.ask(ravi, "GET", f"/api/teams/{team_a.id}")[1]["permissions"] == ["messages.read", "usage.read"]

    form = {"name": "Reader", "permissions": ["usage.read", "budgets.edit"]}
    assert console.ask(admin, "PUT", f"{base}/{made['id']}", form)[0] == 204
    assert console.ask(ravi, "GET", f"/api/teams/{team_a.id}")[1]["permissions"] == ["budgets.edit", "usage.read"]

    status, refusal = console.ask(admin, "DELETE", f"{base}/{made['id']}")
    assert (status, "has 1 people" in refusal["detail"]) == (409, True)
    assert console.ask(admin, "DELETE", f"/api/teams/{team_a.id}/members/{ravi.id}")[0] == 204
    assert console.ask(admin, "DELETE", f"{base}/{made['id']}")[0] == 204
    assert console.ask(admin, "DELETE", f"{base}/{made['id']}")[0] == 404

    first = {"name": "Reader", "permissions": ["messages.read", "usage.read"]}
    second = {"name": "Reader", "permissions": ["budgets.edit", "usage.read"]}
    assert console.read_changes(team_a.id, "role") == [
        ("role.created", None, first),
        ("role.changed", first, second),
        ("role.removed", second, None),
    ]


def test_a_role_that_a_key_has_or_had_stays(console: ConsoleForTests, team_a: Team, admin: Person) -> None:
    role = console.make_role(team_a.id, "usage.read")
    key = {
        "name": "bot",
        "application_id": str(team_a.application),
        "environment": "staging",
        "role_id": str(role),
    }
    made = console.ask(admin, "POST", f"/api/teams/{team_a.id}/keys", key)[1]
    assert console.ask(admin, "DELETE", f"/api/teams/{team_a.id}/keys/{made['id']}")[0] == 204
    status, refusal = console.ask(admin, "DELETE", f"/api/teams/{team_a.id}/roles/{role}")
    assert (status, "Take its rights away" in refusal["detail"]) == (409, True)


def test_default_roles_and_those_of_others_cannot_be_changed(
    console: ConsoleForTests, team_a: Team, team_b: Team, admin: Person
) -> None:
    form = {"name": "Better", "permissions": ["usage.read"]}
    base = f"/api/teams/{team_a.id}/roles"
    for role, expected in (
        (console.find_role(team_a.id, "Viewer"), 404),  # it belongs to all teams, so not to this one
        (team_b.role, 404),
        (uuid.uuid4(), 404),
    ):
        assert console.ask(admin, "PUT", f"{base}/{role}", form)[0] == expected
        assert console.ask(admin, "DELETE", f"{base}/{role}")[0] == expected
    boss = console.add_person("boss", PLATFORM, "Admin")
    own = f"/api/teams/{PLATFORM}/roles/{console.find_role(PLATFORM, 'Viewer')}"
    for method, body in (("PUT", form), ("DELETE", None)):
        status, refusal = console.ask(boss, method, own, body)
        assert (status, "never change" in refusal["detail"]) == (409, True)


@pytest.mark.parametrize("name", ["tester", "Admin", "VIEWER"])
def test_two_roles_with_one_name_would_mislead(
    console: ConsoleForTests, team_a: Team, admin: Person, name: str
) -> None:
    status, refusal = console.ask(
        admin, "POST", f"/api/teams/{team_a.id}/roles", {"name": name, "permissions": ["usage.read"]}
    )
    assert (status, refusal["code"]) == (409, "conflict")


def test_a_role_never_gets_more_than_its_maker_has(console: ConsoleForTests, team_a: Team, admin: Person) -> None:
    maker = console.add_person("maker", team_a.id, console.make_role(team_a.id, "roles.manage", "usage.read"))
    base = f"/api/teams/{team_a.id}/roles"
    status, refusal = console.ask(maker, "POST", base, {"name": "More", "permissions": ["usage.read", "routes.edit"]})
    assert (status, "routes.edit" in refusal["detail"]) == (403, True)
    # Not by adding to one that exists, and not by taking away from one that has more.
    small, large = console.make_role(team_a.id, "usage.read"), console.make_role(team_a.id, "routes.edit")
    assert console.ask(maker, "PUT", f"{base}/{small}", {"name": "S", "permissions": ["routes.edit"]})[0] == 403
    assert console.ask(maker, "PUT", f"{base}/{large}", {"name": "L", "permissions": []})[0] == 403
    assert console.ask(maker, "DELETE", f"{base}/{large}")[0] == 403
    assert console.ask(maker, "PUT", f"{base}/{small}", {"name": "S", "permissions": []})[0] == 204
    # A right of the platform does not exist outside its team, whoever asks.
    form = {"name": "Boss", "permissions": ["platform.teams.manage"]}
    assert console.ask(admin, "POST", base, form)[0] == 403
