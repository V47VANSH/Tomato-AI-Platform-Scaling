"""All settings of a team as one file, through the console's API."""

import uuid
from typing import Any

import pytest

from .console import ConsoleForTests, Person
from .teams import Team

GROUP = {"name": "words", "checks": [{"kind": "words", "when_found": "hide", "values": ["Project Basil"]}]}
POLICY = {"name": "Basil", "group": "words", "places": ["question"]}
LIMIT = {"name": "Each person", "for_each": "person", "period": "day", "limit_requests": 100}
RULE = {"name": "Refunds", "outcome": "ask", "tools": ["shop/refund"]}
SKILL = {"name": "tone", "description": "How we write", "content": "Be short.", "enabled": False}
COPIES = {"model": "rt-second", "percent": 5}
CHAT = {"name": "new-chat", "description": "Chats", "networks": ["203.0.113.0/24"], "text_readers": "nobody"}


@pytest.fixture(autouse=True)
def has_models(models: dict[str, str]) -> None:
    """The model rt-first is there."""


@pytest.fixture
def admin(console: ConsoleForTests, team_a: Team) -> Person:
    return console.add_person("admin", team_a.id, "Admin")


def take_out(console: ConsoleForTests, person: Person, team: uuid.UUID) -> dict[str, Any]:
    status, file = console.ask(person, "GET", f"/api/teams/{team}/settings-file")
    assert status == 200, file
    return dict(file)


def bring_in(
    console: ConsoleForTests, person: Person, team: uuid.UUID, settings: object, end: str = "", **more: object
) -> dict[str, Any]:
    status, report = console.ask(
        person, "POST", f"/api/teams/{team}/settings-file{end}", {"settings": settings, **more}
    )
    assert status == 200, report
    return dict(report)


def names(items: list[dict[str, Any]]) -> set[str]:
    return {item["name"] for item in items}


def everything(model: str) -> dict[str, object]:
    return {
        "applications": [CHAT],
        "guardrail_groups": [GROUP],
        "policies": [POLICY],
        "limits": [LIMIT],
        "tool_rules": [RULE],
        "routes": [{"name": "quick", "strategy": "in_order", "targets": [{"model": model}], "shadow": COPIES}],
        "default_route": "quick",
        "skills": [SKILL],
        "guardrails": {"pii_mode": "block", "blocked_topics": ["Politics"], "schema_repair": False},
        "text_days": 2,
    }


def test_a_file_is_checked_applied_and_taken_out_again(console: ConsoleForTests, team_a: Team, admin: Person) -> None:
    before = take_out(console, admin, team_a.id)
    wish = everything("rt-first")

    checked = bring_in(console, admin, team_a.id, wish, "/check")
    assert (checked["is_applied"], checked["troubles"]) == (False, [])
    assert "policies: Usual" in checked["not_in_file"]
    assert take_out(console, admin, team_a.id) == before  # a check changes nothing

    applied = bring_in(console, admin, team_a.id, wish)
    assert applied["is_applied"]
    actions = [change["action"] for change in applied["changes"]]
    assert actions == [change["action"] for change in checked["changes"]]
    assert "guardrail.policy_created" in actions

    after = take_out(console, admin, team_a.id)
    for part in ("applications", "guardrail_groups", "policies", "limits", "tool_rules", "routes", "skills"):
        assert names(wish[part]) <= names(after[part]), part  # type: ignore[arg-type]
    assert names(before["policies"]) <= names(after["policies"])  # what the file does not have stays
    chat = next(one for one in after["applications"] if one["name"] == "new-chat")
    assert (chat["networks"], chat["text_readers"]) == (["203.0.113.0/24"], "nobody")
    assert (after["default_route"], after["text_days"]) == ("quick", 2)
    assert next(route for route in after["routes"] if route["name"] == "quick")["shadow"] == COPIES
    assert after["skills"] == [SKILL]  # without the name of the team in front of it

    again = bring_in(console, admin, team_a.id, after)
    assert again["changes"] == []


def test_what_is_not_in_the_file_can_go_away(console: ConsoleForTests, team_a: Team, admin: Person) -> None:
    bring_in(console, admin, team_a.id, {"guardrail_groups": [GROUP], "policies": [POLICY]})
    only: dict[str, object] = {"guardrail_groups": [], "policies": []}
    report = bring_in(console, admin, team_a.id, only, removes_others=True)
    assert report["is_applied"], report
    after = take_out(console, admin, team_a.id)
    assert after["guardrail_groups"] == after["policies"] == []
    assert names(after["applications"]) == {"support-chat"}  # this part was not in the file
    # An application is never removed, so such a file changes nothing at all.
    report = bring_in(console, admin, team_a.id, {"applications": [], "limits": [LIMIT]}, removes_others=True)
    assert [trouble["part"] for trouble in report["troubles"]] == ["applications"]
    assert "Each person" not in names(take_out(console, admin, team_a.id)["limits"])


def test_with_one_trouble_nothing_changes(console: ConsoleForTests, team_a: Team, admin: Person) -> None:
    wrong = {
        "limits": [LIMIT],
        "policies": [POLICY | {"group": "nowhere"}],
        "routes": [{"name": "quick", "strategy": "in_order", "targets": [{"model": "nobody/none"}]}],
    }
    report = bring_in(console, admin, team_a.id, wrong)
    assert not report["is_applied"]
    assert [(one["part"], one["name"]) for one in report["troubles"]] == [("policies", "Basil"), ("routes", "quick")]
    assert "Each person" not in names(take_out(console, admin, team_a.id)["limits"])
    address = f"/api/teams/{team_a.id}/settings-file/check"
    for strange in ({"limit": [LIMIT]}, {"limits": [LIMIT, LIMIT]}, {"limits": [LIMIT | {"for": "all"}]}):
        assert console.ask(admin, "POST", address, {"settings": strange})[0] == 422, strange


def test_everybody_can_only_do_what_their_role_allows(console: ConsoleForTests, team_a: Team, team_b: Team) -> None:
    developer = console.add_person("dev", team_a.id, "Developer")
    report = bring_in(console, developer, team_a.id, {"limits": [LIMIT], "skills": [SKILL], "text_days": 7 - 1})
    assert {trouble["part"] for trouble in report["troubles"]} == {"limits", "text_days"}
    assert "agents.edit" not in str(report["troubles"])  # that one they may do

    # A rule for all teams needs a right of the Platform team.
    manager = console.add_person("mina", team_a.id, "Manager")
    for part, item in (("limits", LIMIT), ("tool_rules", RULE)):
        report = bring_in(console, manager, team_a.id, {part: [item | {"covers": "all"}]})
        assert not report["is_applied"], part

    # Whoever makes applications, but does not decide about access, cannot let more people read texts.
    strict = {"applications": [{"name": "support-chat", "text_readers": "nobody"}]}
    admin = console.add_person("admin", team_a.id, "Admin")
    assert bring_in(console, admin, team_a.id, strict)["is_applied"]
    maker = console.add_person("mo", team_a.id, console.make_role(team_a.id, "application_keys.manage"))
    assert not bring_in(console, maker, team_a.id, {"applications": [{"name": "support-chat"}]})["is_applied"]

    stranger = console.add_person("ravi", team_b.id, "Admin")
    base = f"/api/teams/{team_a.id}/settings-file"
    assert console.ask(stranger, "GET", base)[0] == 404
    for end in ("", "/check"):
        assert console.ask(stranger, "POST", base + end, {"settings": {}})[0] == 404


def test_the_file_of_one_team_fits_another(console: ConsoleForTests, team_a: Team, team_b: Team, admin: Person) -> None:
    bring_in(console, admin, team_a.id, everything("rt-first"))
    file = take_out(console, admin, team_a.id)
    other = console.add_person("ravi", team_b.id, "Admin")
    file["applications"] = [one | {"owner": None} for one in file["applications"]]  # their people are not here
    report = bring_in(console, other, team_b.id, file)
    assert report["is_applied"], report["troubles"]
    mine, theirs = take_out(console, admin, team_a.id), take_out(console, other, team_b.id)
    assert theirs["policies"] == mine["policies"]
    assert theirs["skills"] == mine["skills"]
