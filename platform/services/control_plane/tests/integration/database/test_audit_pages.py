"""Reading the audit log in the console, and noticing that somebody changed it."""

import asyncio
import logging
import uuid

import pytest
from control_plane.database.connection import connect
from control_plane.services.audit_watch import AuditWatch

from .console import PLATFORM, ConsoleForTests, Person
from .teams import Team
from .throwaway_server import Database, make_settings


@pytest.fixture
def ann(console: ConsoleForTests, team_a: Team) -> Person:
    return console.add_person("ann", team_a.id, "Admin")


def rename(console: ConsoleForTests, person: Person, team: Team, times: int = 1) -> None:
    """Something small that leaves an entry each time."""
    for number in range(times):
        form = {"pii_mode": "block", "blocked_topics": [f"topic {number}"], "schema_repair": True}
        assert console.ask(person, "PUT", f"/api/teams/{team.id}/guardrails", form)[0] == 204


# Reading


def test_an_entry_says_who_did_what_to_whom(console: ConsoleForTests, team_a: Team, ann: Person) -> None:
    ben = console.add_person("ben")
    role = str(console.find_role(team_a.id, "Viewer"))
    assert console.ask(ann, "POST", f"/api/teams/{team_a.id}/members", {"email": ben.email, "role_id": role})[0] == 201
    boss = console.add_person("boss", PLATFORM, "Admin")
    assert console.ask(boss, "PUT", f"/api/platform/teams/{team_a.id}/caps/day", {"cap_micro_inr": 1})[0] == 204

    viewer = console.add_person("vera", team_a.id, "Viewer")
    status, page = console.ask(viewer, "GET", f"/api/teams/{team_a.id}/audit-log")
    assert (status, page["has_more"]) == (200, False)
    by_platform, by_ann = page["entries"][:2]
    assert (by_ann["actor"], by_ann["action"], by_ann["person"]) == ("Ann", "member.added", "Ben")
    assert (by_ann["before"], by_ann["after"]["role"]) == (None, "Viewer")
    assert (by_platform["actor"], by_platform["after"]) == (None, {"cap_micro_inr": 1})

    seen_by_boss = console.ask(boss, "GET", f"/api/teams/{team_a.id}/audit-log")[1]["entries"]
    assert [one["actor"] for one in seen_by_boss[:2]] == ["Boss", "Ann"]


def test_page_after_page_nothing_is_missing_or_twice(console: ConsoleForTests, team_a: Team, ann: Person) -> None:
    rename(console, ann, team_a, times=101)
    address = f"/api/teams/{team_a.id}/audit-log?kind=guardrail"
    found, sizes, last = [], [], ""
    while True:
        page = console.ask(ann, "GET", address + last)[1]
        found += [one["after"]["blocked_topics"][0] for one in page["entries"]]
        sizes.append(len(page["entries"]))
        last = f"&older_than={page['entries'][-1]['id']}"
        if not page["has_more"]:
            break
    assert sizes == [50, 50, 1]
    assert found == [f"topic {number}" for number in reversed(range(101))]


def test_a_last_page_that_is_just_full(console: ConsoleForTests, team_a: Team, ann: Person) -> None:
    rename(console, ann, team_a, times=50)
    page = console.ask(ann, "GET", f"/api/teams/{team_a.id}/audit-log?kind=guardrail")[1]
    assert (len(page["entries"]), page["has_more"]) == (50, False)


def test_only_one_kind_or_one_person(console: ConsoleForTests, team_a: Team, ann: Person) -> None:
    max_ = console.add_person("max", team_a.id, "Manager")
    rename(console, ann, team_a)
    rename(console, max_, team_a)
    log = f"/api/teams/{team_a.id}/audit-log"
    assert console.ask(ann, "GET", f"{log}?kind=member")[1]["entries"] == []
    of_max = console.ask(ann, "GET", f"{log}?kind=guardrail&actor={max_.id}")[1]["entries"]
    assert [one["actor"] for one in of_max] == ["Max"]
    assert console.ask(ann, "GET", f"{log}?kind=guardrail.changed")[0] == 422


def test_the_platforms_own_log_is_apart(console: ConsoleForTests, team_a: Team, ann: Person) -> None:
    boss = console.add_person("boss", PLATFORM, "Admin")
    form = {"email": f"new-{uuid.uuid4().hex[:6]}@tomato.example", "name": "New"}
    assert console.ask(boss, "POST", "/api/platform/accounts", form)[0] == 201
    rename(console, ann, team_a)
    viewer = console.add_person("vera", PLATFORM, "Viewer")
    entry = console.ask(viewer, "GET", "/api/platform/audit-log")[1]["entries"][0]
    assert (entry["actor"], entry["action"], entry["person"]) == ("Boss", "user.created", "New")
    assert console.ask(ann, "GET", "/api/platform/audit-log")[0] == 404


# Noticing


def test_a_changed_entry_is_found(console: ConsoleForTests, database: Database, team_a: Team, ann: Person) -> None:
    rename(console, ann, team_a, times=3)
    address = f"/api/teams/{team_a.id}/audit-log"
    entries = console.ask(ann, "GET", address)[1]["entries"]
    assert console.ask(ann, "GET", f"{address}/check") == (200, {"entries": len(entries), "first_broken": None})
    with database.connect("postgres") as administrator:
        administrator.execute("UPDATE audit.audit_log SET actor_id = 'nobody' WHERE id = %s", [entries[1]["id"]])
    assert console.ask(ann, "GET", f"{address}/check")[1]["first_broken"] == entries[1]["id"]


def test_the_platforms_own_log_can_be_checked(console: ConsoleForTests) -> None:
    viewer = console.add_person("vera", PLATFORM, "Viewer")
    status, check = console.ask(viewer, "GET", "/api/platform/audit-log/check")
    assert (status, check["first_broken"]) == (200, None)
    with console.database.transaction("control_platform") as platform:
        row = platform.execute("SELECT count(*) FROM audit.audit_log WHERE team_id IS NULL").fetchone()
    assert row == (check["entries"],)


@pytest.mark.parametrize(
    "statement",
    [
        "DELETE FROM audit.audit_log WHERE id = %s",
        "UPDATE audit.audit_log SET row_hash = 'written anew' WHERE id = %s",
    ],
)
def test_a_lost_end_of_the_log_is_noticed_within_the_hour(
    console: ConsoleForTests,
    database: Database,
    team_a: Team,
    ann: Person,
    caplog: pytest.LogCaptureFixture,
    statement: str,
) -> None:
    """The chain alone cannot show a removed end: what is left of it is whole."""
    rename(console, ann, team_a, times=2)
    newest = console.ask(ann, "GET", f"/api/teams/{team_a.id}/audit-log")[1]["entries"][0]["id"]

    async def look_three_times() -> list[list[logging.LogRecord]]:
        connections = connect(make_settings(database))
        watch, seen = AuditWatch(connections.platform), []
        for look in range(3):
            if look == 2:
                with database.connect("postgres") as administrator:
                    administrator.execute(statement.encode(), [newest])
            caplog.clear()
            await watch.look()
            seen.append(list(caplog.records))
        await connections.close()
        return seen

    with caplog.at_level(logging.INFO, "control_plane.services.audit_watch"):
        first, second, third = asyncio.run(look_three_times())
    assert [one.entry for one in first if one.team == str(team_a.id)] == [newest]  # type: ignore[attr-defined]
    assert "platform" in [one.team for one in first]  # type: ignore[attr-defined]
    assert second == []  # nothing new, so there is nothing to write down
    lost = [one for one in third if one.levelno == logging.ERROR]
    assert [one.entry for one in lost] == [newest]  # type: ignore[attr-defined]


def test_without_a_database_the_watch_goes_on(caplog: pytest.LogCaptureFixture) -> None:
    async def look() -> None:
        connections = connect(make_settings(Database(1, "nowhere")))
        await AuditWatch(connections.platform).look()
        await connections.close()

    asyncio.run(look())
    assert [one.message for one in caplog.records] == ["the audit log could not be read"]
