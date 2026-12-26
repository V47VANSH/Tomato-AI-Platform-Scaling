"""A bigger budget cap: a team asks, and somebody else on the Platform team decides."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import psycopg
import pytest
from control_plane.domain.change_requests import BiggerCap
from psycopg.errors import CheckViolation, InsufficientPrivilege

from .console import PLATFORM, ConsoleForTests, Person
from .teams import Team
from .throwaway_server import Database

RUPEE = 1_000_000
DECIDE = "/api/platform/change-requests/bigger-caps"
FOR_DINNER = {"period": "month", "cap_micro_inr": 9 * RUPEE, "note": "More orders at New Year"}


@pytest.fixture
def approver(console: ConsoleForTests) -> Person:
    """The lowest role of the Platform team that may decide about caps."""
    return console.add_person("mina", PLATFORM, "Manager")


@pytest.fixture
def capped(console: ConsoleForTests, team_a: Team) -> Team:
    """A team with a cap of 5 rupees a month."""
    boss = console.add_person("boss", PLATFORM, "Admin")
    status, _ = console.ask(boss, "PUT", f"/api/platform/teams/{team_a.id}/caps/month", {"cap_micro_inr": 5 * RUPEE})
    assert status == 204
    return team_a


@pytest.fixture
def asker(console: ConsoleForTests, capped: Team) -> Person:
    return console.add_person("max", capped.id, "Manager")


def ask_for(console: ConsoleForTests, person: Person, team: Team, **changes: object) -> tuple[int, Any]:
    address = f"/api/teams/{team.id}/change-requests/bigger-caps"
    return console.ask(person, "POST", address, FOR_DINNER | changes)


def list_requests(console: ConsoleForTests, person: Person, team: Team) -> list[dict[str, Any]]:
    status, requests = console.ask(person, "GET", f"/api/teams/{team.id}/change-requests")
    assert status == 200
    found: list[dict[str, Any]] = requests
    return found


def read_cap(console: ConsoleForTests, person: Person, team: Team) -> int:
    budgets = console.ask(person, "GET", f"/api/teams/{team.id}/budgets")[1]
    cap: int = next(one["cap_micro_inr"] for one in budgets if one["period"] == "month")
    return cap


# Asking


def test_from_the_wish_to_the_bigger_budget(
    console: ConsoleForTests, capped: Team, asker: Person, approver: Person
) -> None:
    budget = f"/api/teams/{capped.id}/budgets/month"
    status, refusal = console.ask(asker, "PUT", budget, {"limit_micro_inr": 9 * RUPEE})
    assert (status, refusal["code"]) == (409, "over_the_cap")

    status, made = ask_for(console, asker, capped)
    assert status == 201
    everywhere = console.ask(approver, "GET", "/api/platform/change-requests")[1]
    waiting = next(one for one in everywhere if one["id"] == made["id"])
    assert (waiting["requester"], waiting["status"], waiting["note"]) == ("Max", "waiting", "More orders at New Year")
    assert waiting["proposal"] == {
        **{"kind": "budget_cap", "period": "month"},
        **{"from_micro_inr": 5 * RUPEE, "to_micro_inr": 9 * RUPEE},
    }

    assert console.ask(approver, "PUT", f"{DECIDE}/{made['id']}", {"is_approved": True})[0] == 204
    assert console.ask(asker, "PUT", budget, {"limit_micro_inr": 9 * RUPEE})[0] == 204
    decided = list_requests(console, asker, capped)[0]
    assert (decided["status"], decided["decider"]) == ("approved", None)  # they do not see who works elsewhere
    assert console.ask(approver, "GET", f"/api/teams/{capped.id}/change-requests")[1][0]["decider"] == "Mina"

    assert [action for action, _, _ in console.read_changes(capped.id, "request")] == [
        "request.created",
        "request.approved",
    ]
    log = [action for _, action in console.read_log(capped.id)]
    assert log[-4:] == ["request.created", "budget.cap_set", "request.approved", "budget.changed"]


def test_who_may_ask(console: ConsoleForTests, capped: Team, team_b: Team) -> None:
    for role, expected in [("Viewer", 403), ("Developer", 403), ("Manager", 201)]:
        assert ask_for(console, console.add_person("p", capped.id, role), capped)[0] == expected, role
    assert ask_for(console, console.add_person("p", team_b.id, "Admin"), capped)[0] == 404


def test_a_wish_that_makes_no_sense(console: ConsoleForTests, capped: Team, asker: Person) -> None:
    status, refusal = ask_for(console, asker, capped, period="day")
    assert (status, "no cap" in refusal["detail"]) == (409, True)
    assert ask_for(console, asker, capped, cap_micro_inr=5 * RUPEE)[0] == 422
    assert ask_for(console, asker, capped, note="  ")[0] == 422
    assert ask_for(console, asker, capped, cap_micro_inr=5 * RUPEE + 1)[0] == 201


def test_one_request_for_the_same_cap_at_a_time(console: ConsoleForTests, capped: Team, asker: Person) -> None:
    boss = console.add_person("boss", PLATFORM, "Admin")
    console.ask(boss, "PUT", f"/api/platform/teams/{capped.id}/caps/day", {"cap_micro_inr": RUPEE})
    assert ask_for(console, asker, capped)[0] == 201
    status, refusal = ask_for(console, asker, capped, cap_micro_inr=10 * RUPEE)
    assert (status, refusal["code"]) == (409, "conflict")
    assert ask_for(console, asker, capped, period="day")[0] == 201


def test_only_the_person_who_asked_can_withdraw(
    console: ConsoleForTests, capped: Team, team_b: Team, asker: Person, approver: Person
) -> None:
    request = ask_for(console, asker, capped)[1]["id"]
    address = f"/api/teams/{capped.id}/change-requests/{request}"
    colleague = console.add_person("ann", capped.id, "Admin")
    assert console.ask(colleague, "DELETE", address)[0] == 403
    console.add_member(team_b.id, asker, "Viewer")
    assert console.ask(asker, "DELETE", f"/api/teams/{team_b.id}/change-requests/{request}")[0] == 404

    assert console.ask(asker, "DELETE", address)[0] == 204
    assert console.ask(asker, "DELETE", address)[0] == 409
    assert console.ask(approver, "PUT", f"{DECIDE}/{request}", {"is_approved": True})[0] == 409
    assert list_requests(console, asker, capped)[0]["status"] == "withdrawn"
    assert ask_for(console, asker, capped)[0] == 201  # now there is room for another one


# Deciding


def test_nobody_decides_about_their_own_wish(console: ConsoleForTests, capped: Team, approver: Person) -> None:
    """Even an admin of both teams."""
    boss = console.add_person("boss", PLATFORM, "Admin")
    console.add_member(capped.id, boss, "Admin")
    request = ask_for(console, boss, capped)[1]["id"]
    for form in ({"is_approved": True}, {"is_approved": False, "reason": "No"}):
        status, refusal = console.ask(boss, "PUT", f"{DECIDE}/{request}", form)
        assert (status, refusal["code"]) == (409, "needs_a_second_person")
    assert read_cap(console, boss, capped) == 5 * RUPEE
    assert console.ask(approver, "PUT", f"{DECIDE}/{request}", {"is_approved": True})[0] == 204
    assert read_cap(console, boss, capped) == 9 * RUPEE


def test_who_may_decide(console: ConsoleForTests, capped: Team, asker: Person) -> None:
    request = ask_for(console, asker, capped)[1]["id"]
    yes = {"is_approved": True}
    assert console.ask(console.add_person("a", capped.id, "Admin"), "PUT", f"{DECIDE}/{request}", yes)[0] == 404
    for role, expected in [("Viewer", 403), ("Developer", 403), ("Manager", 204)]:
        person = console.add_person("p", PLATFORM, role)
        assert console.ask(person, "PUT", f"{DECIDE}/{request}", yes)[0] == expected, role
    assert console.ask(person, "PUT", f"{DECIDE}/{uuid.uuid4()}", yes)[0] == 404


def test_a_wish_for_money_is_only_decided_at_its_own_address(
    console: ConsoleForTests, capped: Team, asker: Person, approver: Person
) -> None:
    """Each kind of request needs another right."""
    request = ask_for(console, asker, capped)[1]["id"]
    for kind in ("endpoints", "tools"):
        address = f"/api/platform/change-requests/{kind}/{request}"
        assert console.ask(approver, "PUT", address, {"is_approved": True})[0] == 404, kind
    assert list_requests(console, asker, capped)[0]["status"] == "waiting"


def test_a_refusal_says_why_and_changes_nothing(
    console: ConsoleForTests, capped: Team, asker: Person, approver: Person
) -> None:
    request = ask_for(console, asker, capped)[1]["id"]
    assert console.ask(approver, "PUT", f"{DECIDE}/{request}", {"is_approved": False})[0] == 422
    form = {"is_approved": False, "reason": "Please use the cheaper route first"}
    assert console.ask(approver, "PUT", f"{DECIDE}/{request}", form)[0] == 204
    answer = list_requests(console, asker, capped)[0]
    assert (answer["status"], answer["reason"]) == ("refused", "Please use the cheaper route first")
    assert read_cap(console, asker, capped) == 5 * RUPEE
    assert console.read_changes(capped.id, "request")[-1][2]["requested_by"] == str(asker.id)


def test_nobody_approves_a_step_that_changed_meanwhile(
    console: ConsoleForTests, capped: Team, asker: Person, approver: Person
) -> None:
    """They asked to go from 5 to 9. Now it would be from 1 to 9."""
    request = ask_for(console, asker, capped)[1]["id"]
    boss = console.add_person("boss", PLATFORM, "Admin")
    console.ask(boss, "PUT", f"/api/platform/teams/{capped.id}/caps/month", {"cap_micro_inr": RUPEE})
    status, refusal = console.ask(approver, "PUT", f"{DECIDE}/{request}", {"is_approved": True})
    assert (status, "changed" in refusal["detail"]) == (409, True)
    assert read_cap(console, asker, capped) == RUPEE
    assert list_requests(console, asker, capped)[0]["status"] == "waiting"  # the decision was not saved either


def test_two_decisions_at_the_same_moment_count_once(console: ConsoleForTests, capped: Team, asker: Person) -> None:
    request = ask_for(console, asker, capped)[1]["id"]
    approvers = [console.add_person("mina", PLATFORM, "Manager") for _ in range(6)]
    with ThreadPoolExecutor(len(approvers)) as pool:
        answers = pool.map(
            lambda one: console.ask(one, "PUT", f"{DECIDE}/{request}", {"is_approved": True})[0], approvers
        )
        assert sorted(answers) == [204] + [409] * 5
    log = [action for _, action in console.read_log(capped.id)]
    assert (log.count("request.approved"), log.count("budget.cap_set")) == (1, 2)  # one of these set the first cap


# What the database refuses by itself, if our code is ever wrong

ASK = """INSERT INTO control.change_requests (team_id, kind, subject, proposal, note, requested_by)
         VALUES (%s, 'budget_cap', 'month', %s, 'why', %s) RETURNING id"""
# As our code writes it: the request stays in the database, and other tests read the list of all of them.
WISH = BiggerCap(period="month", from_micro_inr=5 * RUPEE, to_micro_inr=9 * RUPEE).model_dump_json()


@pytest.fixture
def request_id(database: Database, team_a: Team) -> uuid.UUID:
    with database.transaction("control_app", team_a.id, team_a.person) as app:
        return insert_request(app, team_a.id, team_a.person)


def insert_request(
    connection: psycopg.Connection, team: uuid.UUID, person: uuid.UUID, proposal: str = WISH
) -> uuid.UUID:
    row = connection.execute(ASK, [team, proposal, person]).fetchone()
    assert row is not None
    request: uuid.UUID = row[0]
    return request


def test_a_team_can_only_ask_in_its_own_name(database: Database, team_a: Team, team_b: Team) -> None:
    for team, person in [(team_b.id, team_a.person), (team_a.id, team_b.person)]:
        with (
            database.transaction("control_app", team_a.id, team_a.person) as app,
            pytest.raises(InsufficientPrivilege),
        ):
            insert_request(app, team, person)


@pytest.mark.parametrize("proposal", ["{}", '{"kind": null}', '{"kind": "endpoint"}'])
def test_a_request_cannot_mean_something_else(database: Database, team_a: Team, proposal: str) -> None:
    """The row rules look at the column. Our code carries out the proposal."""
    with (
        database.transaction("control_app", team_a.id, team_a.person) as app,
        pytest.raises(CheckViolation, match="the_proposal_is_of_this_kind"),
    ):
        insert_request(app, team_a.id, team_a.person, proposal)


@pytest.mark.parametrize(
    "change",
    [
        "status = 'approved', decided_at = now()",
        "status = 'approved', decided_at = now(), decided_by = gen_random_uuid()",
        "proposal = proposal",
        "status = 'withdrawn', decided_at = now(), proposal = proposal",  # nor rewrite what it once asked for
    ],
)
def test_a_team_can_never_approve(database: Database, team_a: Team, request_id: uuid.UUID, change: str) -> None:
    with (
        database.transaction("control_app", team_a.id, team_a.person) as app,
        pytest.raises((InsufficientPrivilege, CheckViolation)),
    ):
        statement = f"UPDATE control.change_requests SET {change} WHERE id = %s"  # noqa: S608  written above
        app.execute(statement.encode(), [request_id])


def test_a_team_sees_only_its_own_requests(database: Database, team_b: Team, request_id: uuid.UUID) -> None:
    with database.transaction("control_app", team_b.id, team_b.person) as app:
        assert app.execute("SELECT FROM control.change_requests").rowcount == 0
    with database.transaction("control_platform") as platform:
        assert platform.execute("SELECT FROM control.change_requests WHERE id = %s", [request_id]).rowcount == 1


def test_a_team_changes_only_a_wish_of_the_person_who_asks(
    database: Database, team_a: Team, team_b: Team, request_id: uuid.UUID
) -> None:
    withdraw = "UPDATE control.change_requests SET status = 'withdrawn', decided_at = now() WHERE id = %s"
    for team, person in [(team_a.id, team_b.person), (team_b.id, team_a.person)]:
        with database.transaction("control_app", team, person) as app:
            assert app.execute(withdraw, [request_id]).rowcount == 0


def test_the_platform_signs_with_its_own_name_and_only_once(
    database: Database, team_a: Team, team_b: Team, request_id: uuid.UUID
) -> None:
    approve = """UPDATE control.change_requests SET status = 'approved', decided_at = now(), decided_by = %s
                 WHERE id = %s"""
    with (
        database.transaction("control_platform", person=team_a.person) as platform,
        pytest.raises(CheckViolation, match="nobody_decides_on_their_own"),
    ):
        platform.execute(approve, [team_a.person, request_id])
    with (
        database.transaction("control_platform", person=team_b.person) as platform,
        pytest.raises(InsufficientPrivilege),
    ):
        platform.execute(approve, [uuid.uuid4(), request_id])
    with database.transaction("control_platform", person=team_b.person) as platform:
        assert platform.execute(approve, [team_b.person, request_id]).rowcount == 1
        assert platform.execute(approve, [team_b.person, request_id]).rowcount == 0
