"""What a team may spend, and its guardrails, through the console's API."""

import uuid
from typing import Any

import pytest

from .console import PLATFORM, ConsoleForTests, Person
from .teams import Team
from .throwaway_server import Database

RUPEE = 1_000_000


@pytest.fixture
def manager(console: ConsoleForTests, team_a: Team) -> Person:
    return console.add_person("mina", team_a.id, "Manager")


def set_cap(database: Database, team: Team, period: str, rupees: int, cap: int) -> None:
    with database.transaction("control_platform") as platform:
        platform.execute(
            """INSERT INTO control.budgets (team_id, period, limit_micro_inr, ceiling_micro_inr) VALUES (%s, %s, %s, %s)
               ON CONFLICT (team_id, period) DO UPDATE SET limit_micro_inr = %s, ceiling_micro_inr = %s""",
            [team.id, period, *(rupees * RUPEE, cap * RUPEE) * 2],
        )


def budgets_of(console: ConsoleForTests, person: Person, team: Team) -> dict[str, dict[str, Any]]:
    status, budgets = console.ask(person, "GET", f"/api/teams/{team.id}/budgets")
    assert (status, [budget["period"] for budget in budgets]) == (200, ["day", "month", "total"])
    return {budget.pop("period"): budget for budget in budgets}


# Budgets


def test_setting_and_removing_a_budget(console: ConsoleForTests, team_b: Team) -> None:
    manager = console.add_person("mina", team_b.id, "Manager")
    base = f"/api/teams/{team_b.id}/budgets"
    nothing = {"limit_micro_inr": None, "limit_tokens": None}
    assert console.ask(manager, "PUT", f"{base}/day", {"limit_micro_inr": 0})[0] == 204  # 0 is a real budget
    assert console.ask(manager, "PUT", f"{base}/total", {"limit_tokens": 500})[0] == 204
    budgets = budgets_of(console, manager, team_b)
    assert budgets["day"] == {**nothing, "limit_micro_inr": 0, "cap_micro_inr": None} | {
        "spent_micro_inr": 0,
        "spent_tokens": 0,
    }
    assert (budgets["month"]["limit_micro_inr"], budgets["total"]["limit_tokens"]) == (5 * RUPEE, 500)

    for _ in range(2):  # twice changes nothing and is no mistake
        assert console.ask(manager, "DELETE", f"{base}/day")[0] == 204
    assert budgets_of(console, manager, team_b)["day"]["limit_micro_inr"] is None
    assert console.read_changes(team_b.id, "budget") == [
        ("budget.changed", nothing, {"limit_micro_inr": 0, "limit_tokens": None}),
        ("budget.changed", nothing, {"limit_micro_inr": None, "limit_tokens": 500}),
        ("budget.removed", {"limit_micro_inr": 0, "limit_tokens": None}, None),
    ]


@pytest.mark.parametrize(
    ("period", "form"),
    [
        ("day", {}),
        ("day", {"limit_micro_inr": -1}),
        ("day", {"limit_tokens": -1}),
        ("day", {"limit_micro_inr": 0.5}),
        ("day", {"limit_micro_inr": 10**15 + 1}),
        ("week", {"limit_tokens": 1}),
    ],
)
def test_a_budget_that_makes_no_sense(
    console: ConsoleForTests, team_a: Team, manager: Person, period: str, form: dict[str, object]
) -> None:
    status, refusal = console.ask(manager, "PUT", f"/api/teams/{team_a.id}/budgets/{period}", form)
    assert (status, refusal["code"]) == (422, "invalid")


def test_a_team_goes_up_to_its_cap_and_no_further(
    console: ConsoleForTests, database: Database, team_a: Team, manager: Person
) -> None:
    set_cap(database, team_a, "month", rupees=10, cap=50)
    address = f"/api/teams/{team_a.id}/budgets/month"
    assert console.ask(manager, "PUT", address, {"limit_micro_inr": 50 * RUPEE})[0] == 204
    for form in ({"limit_micro_inr": 50 * RUPEE + 1}, {"limit_tokens": 5}):
        status, refusal = console.ask(manager, "PUT", address, form)
        assert (status, refusal["code"]) == (409, "over_the_cap")
        assert "₹50.00" in refusal["detail"]
    status, refusal = console.ask(manager, "DELETE", address)
    assert (status, refusal["code"]) == (409, "conflict")
    month = budgets_of(console, manager, team_a)["month"]
    assert (month["limit_micro_inr"], month["cap_micro_inr"]) == (50 * RUPEE, 50 * RUPEE)


def test_what_is_spent_comes_from_the_ledger(
    console: ConsoleForTests, database: Database, team_a: Team, team_b: Team, manager: Person
) -> None:
    with database.connect("postgres") as administrator:
        for team, hour, cost in (
            (team_a, "now()", 5),
            (team_a, "date_trunc('month', now(), 'Asia/Kolkata')", 20),
            (team_a, "date_trunc('month', now(), 'Asia/Kolkata') - interval '1 hour'", 100),
            (team_b, "now()", 7000),
        ):
            administrator.execute(
                f"INSERT INTO billing.usage_hour VALUES ({hour}, %s, %s, 1, 10, 1, %s)",  # noqa: S608
                [team.id, uuid.uuid4(), cost],
            )
        row = administrator.execute(
            "SELECT date_trunc('day', now(), 'Asia/Kolkata') = date_trunc('month', now(), 'Asia/Kolkata')"
        ).fetchone()
    is_first_day = row == (True,)
    budgets = budgets_of(console, manager, team_a)
    spent = {period: (budget["spent_micro_inr"], budget["spent_tokens"]) for period, budget in budgets.items()}
    assert spent == {"day": (25, 22) if is_first_day else (5, 11), "month": (25, 22), "total": (125, 33)}


def test_who_may_not_set_budgets(console: ConsoleForTests, team_a: Team) -> None:
    address = f"/api/teams/{team_a.id}/budgets/day"
    developer = console.add_person("dev", team_a.id, "Developer")
    assert console.ask(developer, "PUT", address, {"limit_tokens": 1})[0] == 403
    assert console.ask(developer, "DELETE", address)[0] == 403
    boss = console.add_person("boss", PLATFORM, "Admin")
    assert console.ask(boss, "PUT", address, {"limit_tokens": 1})[0] == 404


# Guardrails


def test_a_team_that_changed_nothing_has_the_defaults(console: ConsoleForTests) -> None:
    boss = console.add_person("boss", PLATFORM, "Admin")
    status, guardrails = console.ask(boss, "GET", f"/api/teams/{PLATFORM}/guardrails")
    assert (status, guardrails) == (200, {"pii_mode": "redact", "blocked_topics": [], "schema_repair": True})


def test_changing_guardrails(console: ConsoleForTests, team_a: Team, manager: Person) -> None:
    address = f"/api/teams/{team_a.id}/guardrails"
    form = {"pii_mode": "block", "blocked_topics": [" Politics ", "gambling", "politics"], "schema_repair": False}
    assert console.ask(manager, "PUT", address, form)[0] == 204
    new = {**form, "blocked_topics": ["Politics", "gambling"]}
    assert console.ask(manager, "GET", address) == (200, new)
    old = {"pii_mode": "redact", "blocked_topics": [], "schema_repair": True}
    assert console.read_changes(team_a.id, "guardrail") == [("guardrail.changed", old, new)]
    developer = console.add_person("dev", team_a.id, "Developer")
    assert console.ask(developer, "PUT", address, form)[0] == 403


@pytest.mark.parametrize(
    "mistake",
    [
        {"pii_mode": "off"},
        {"blocked_topics": [""]},
        {"blocked_topics": ["x" * 101]},
        {"blocked_topics": [str(number) for number in range(21)]},
        {"blocked_topics": [7]},
    ],
)
def test_guardrails_that_no_gateway_would_understand(
    console: ConsoleForTests, team_a: Team, manager: Person, mistake: dict[str, object]
) -> None:
    address = f"/api/teams/{team_a.id}/guardrails"
    assert console.ask(manager, "PUT", address, mistake)[0] == 422
    assert console.ask(manager, "GET", address)[1]["pii_mode"] == "redact"
