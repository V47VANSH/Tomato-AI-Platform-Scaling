"""The cache of a team: its settings, what the gateway may do with the answers in it, and what goes when."""

import psycopg
import pytest
from control_plane.repositories.snapshot import TEAMS
from psycopg.errors import InsufficientPrivilege

from .console import ConsoleForTests, Person
from .teams import Team
from .test_traces import add, trace
from .throwaway_server import Database

VECTOR = str([0.0] * 384)
ADD = """
INSERT INTO cache.entries
  (team_id, place, question, words, meaning, answer, model, input_tokens, output_tokens, created_at)
VALUES (%s, 'here', %s, 'words', %s, 'an answer', 'a-model', 1, 1, now() - make_interval(secs => %s))
"""


@pytest.fixture
def admin(console: ConsoleForTests, team_a: Team) -> Person:
    return console.add_person("admin", team_a.id, "Admin")


def keep(database: Database, team: Team, question: str, age: int = 0) -> None:
    with database.transaction("gateway", team.id) as gateway:
        gateway.execute(ADD, [team.id, question, VECTOR, age])


def questions_of(database: Database, team: Team) -> set[str]:
    with database.transaction("gateway", team.id) as gateway:
        return {row[0] for row in gateway.execute("SELECT question FROM cache.entries").fetchall()}


def switch_on(console: ConsoleForTests, admin: Person, team: Team, seconds: int = 600) -> None:
    form = {"enabled": True, "similarity_threshold": 0.95, "ttl_seconds": seconds}
    assert console.ask(admin, "PUT", f"/api/teams/{team.id}/cache", form)[0] == 204


def read_cache_of(database: Database, team: Team) -> object:
    with database.transaction("control_snapshot") as reader:
        rows = reader.execute(TEAMS.encode()).fetchall()
    return next(row[-1] for row in rows if row[0] == team.id)


def test_it_is_off_until_a_team_wants_it(
    console: ConsoleForTests, database: Database, team_a: Team, admin: Person
) -> None:
    address = f"/api/teams/{team_a.id}/cache"
    console.ask(admin, "PUT", f"/api/teams/{team_a.id}/default-route", {"route_id": str(team_a.route)})
    assert console.ask(admin, "GET", address)[1]["policy"]["enabled"] is False
    assert read_cache_of(database, team_a) is None
    switch_on(console, admin, team_a, seconds=7 * 86400)
    assert read_cache_of(database, team_a) == {"similarity": 0.95, "seconds": 7 * 86400}
    # An answer is a text, and no text stays longer than the team wants.
    console.ask(admin, "PUT", f"/api/teams/{team_a.id}/kept", {"text_days": 2})
    assert read_cache_of(database, team_a) == {"similarity": 0.95, "seconds": 2 * 86400}
    console.ask(admin, "PUT", f"/api/teams/{team_a.id}/kept", {"text_days": 0})
    assert read_cache_of(database, team_a) is None
    wrong = {"enabled": True, "similarity_threshold": 0.5, "ttl_seconds": 600}
    assert console.ask(admin, "PUT", address, wrong)[0] == 422


def test_no_team_gets_an_answer_of_another(database: Database, team_a: Team, team_b: Team) -> None:
    keep(database, team_a, "ours")
    assert questions_of(database, team_a) == {"ours"}
    assert questions_of(database, team_b) == set()
    with pytest.raises(InsufficientPrivilege), database.transaction("gateway", team_b.id) as gateway:
        gateway.execute(ADD, [team_a.id, "slipped in", VECTOR, 0])
    with database.transaction("gateway") as gateway:  # it forgot to say for which team it works
        assert gateway.execute("SELECT question FROM cache.entries").fetchall() == []


@pytest.mark.parametrize("wrong", ["SELECT question FROM cache.entries", "SELECT answer FROM cache.entries"])
def test_the_console_counts_and_cannot_read(database: Database, team_a: Team, wrong: str) -> None:
    keep(database, team_a, "ours")
    with database.transaction("control_app", team_a.id) as app:
        assert app.execute("SELECT count(*) FROM cache.entries WHERE team_id = %s", [team_a.id]).fetchone() == (1,)
    with pytest.raises(InsufficientPrivilege), database.transaction("control_app", team_a.id) as app:
        app.execute(wrong.encode())


def test_the_gateway_has_no_other_right(database: Database, team_a: Team) -> None:
    for statement in ("SELECT * FROM control.teams", "DELETE FROM cache.entries", "SELECT * FROM audit.audit_log"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege), database.transaction("gateway", team_a.id) as gateway:
            gateway.execute(statement.encode())


def test_old_answers_go_and_so_do_too_many(
    console: ConsoleForTests, database: Database, team_a: Team, team_b: Team, admin: Person
) -> None:
    switch_on(console, admin, team_a)
    for number in range(4):
        keep(database, team_a, f"number {number}", age=number)
    keep(database, team_a, "too old", age=700)
    keep(database, team_b, "its cache is off")
    with database.transaction("gateway") as gateway:
        gateway.execute("SELECT cache.forget_old(3)")
    assert questions_of(database, team_a) == {"number 0", "number 1", "number 2"}
    assert questions_of(database, team_b) == set()


def test_a_manager_sees_how_good_it_is_and_empties_it(
    console: ConsoleForTests, database: Database, telemetry: Database, team_a: Team, team_b: Team
) -> None:
    manager = console.add_person("manager", team_a.id, "Manager")
    keep(database, team_a, "ours")
    keep(database, team_b, "theirs")
    results = ("exact_hit", "semantic_hit", "semantic_hit", "miss", "bypass")
    add(telemetry, *(trace(str(team_a.id), cache_result=result) for result in results))
    add(telemetry, trace(str(team_b.id), cache_result="miss"))
    address = f"/api/teams/{team_a.id}/cache"
    shown = console.ask(manager, "GET", address)[1]
    assert shown["entries"] == 1
    assert shown["last_days"] == {"same_words": 1, "other_words": 2, "misses": 1, "not_asked": 1}
    assert console.ask(manager, "DELETE", f"{address}/entries")[0] == 204
    assert (questions_of(database, team_a), questions_of(database, team_b)) == (set(), {"theirs"})
