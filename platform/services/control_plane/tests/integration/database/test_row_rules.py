"""What the database itself refuses, asked directly and as the user of each service.

The console looks first, and says it in better words. So a test that goes through the console cannot see whether the
rule behind it still holds. These tests do what our code would do if somebody had forgotten to look.
"""

import json
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from psycopg.errors import CheckViolation, InsufficientPrivilege

from .teams import Team, create_team, insert, insert_key
from .test_usage_ledger import add, record
from .throwaway_server import Database, set_identity

YESTERDAY = datetime.now(UTC) - timedelta(days=1)


@pytest.fixture
def team_c(database: Database) -> Team:
    return create_team(database)


@contextmanager
def only_trying(
    database: Database, team: uuid.UUID, person: uuid.UUID, user: str = "control_app"
) -> Iterator[psycopg.Connection]:
    """A transaction that is never saved. With a broken rule it would change the rows of all other tests."""
    with database.connect(user) as connection:
        set_identity(connection, team, person)
        try:
            yield connection
        finally:
            connection.rollback()


def add_person(database: Database, team: Team) -> uuid.UUID:
    """Somebody else in the same team."""
    person = uuid.uuid4()
    with database.transaction("control_platform") as platform:
        platform.execute("INSERT INTO control.users VALUES (%s, %s, 'Ravi')", [person, f"{person}@example.com"])
    with database.transaction("control_app", team.id) as app:
        app.execute("INSERT INTO control.team_members VALUES (%s, %s, %s)", [team.id, person, team.role])
    return person


# Who may use what


class Shop:
    """An account of one team with one model in it, that others can get."""

    def __init__(self, database: Database, owner: Team, *, is_approved: bool = True) -> None:
        self.database, self.owner = database, owner
        with database.transaction("control_app", owner.id, owner.person) as app:
            self.box = insert(
                app,
                """INSERT INTO control.providers (team_id, name, kind, base_url, is_custom, prepared_by)
                   VALUES (%s, %s, 'openai_format', 'https://x.example', true, %s) RETURNING id""",
                *(owner.id, f"shop-{uuid.uuid4().hex[:8]}", owner.person),
            )
            self.model = insert(
                app,
                """INSERT INTO control.models (provider_id, alias, upstream_name, context_window, prepared_by)
                   VALUES (%s, %s, 'x', 1000, %s) RETURNING id""",
                *(self.box, f"model-{uuid.uuid4().hex[:8]}", owner.person),
            )
        if is_approved:
            self.approve()

    def approve(self) -> None:
        somebody_else = add_person(self.database, self.owner)
        with self.database.transaction("control_platform") as platform:
            platform.execute("UPDATE control.providers SET approved_by = %s WHERE id = %s", [somebody_else, self.box])
            platform.execute("UPDATE control.models SET approved_by = %s WHERE id = %s", [somebody_else, self.model])

    def give(
        self,
        thing: uuid.UUID,
        giver: Team,
        to: Team,
        person: uuid.UUID | None = None,
        *,
        may: str = "use",
        ends_at: datetime | None = None,
    ) -> None:
        with self.database.transaction("control_app", giver.id, giver.person) as app:
            app.execute(
                """INSERT INTO control.grants
                     (thing_id, given_in_team_id, may, to_kind, to_team_id, to_id, given_by, ends_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                [thing, giver.id, may, "person" if person else "team", to.id, person, giver.person, ends_at],
            )

    def usable(self, team: Team, person: uuid.UUID | None = None) -> set[uuid.UUID]:
        """What of this shop the gateways let somebody use."""
        with self.database.transaction("control_snapshot") as snapshot:
            rows = snapshot.execute(
                "SELECT thing_id FROM control.usable_things(%s, p_person => %s)", [team.id, person]
            ).fetchall()
        return {thing for (thing,) in rows} & {self.box, self.model}

    def known(self, team: Team) -> set[uuid.UUID]:
        with self.database.transaction("control_app", team.id) as app:
            rows = app.execute("SELECT id FROM control.things").fetchall()
        return {thing for (thing,) in rows} & {self.box, self.model}


def test_what_waits_for_approval_is_for_nobody_else(database: Database, team_a: Team, team_b: Team) -> None:
    shop = Shop(database, team_a, is_approved=False)
    shop.give(shop.box, team_a, team_b)
    with database.transaction("control_app", team_a.id, team_a.person) as app:
        app.execute("UPDATE control.things SET is_listed = true WHERE id = %s", [shop.box])
    assert (shop.usable(team_b), shop.known(team_b)) == (set(), set())
    shop.approve()
    assert (shop.usable(team_b), shop.known(team_b)) == ({shop.box, shop.model}, {shop.box, shop.model})


def test_a_team_reads_only_what_it_knows(database: Database, team_a: Team, team_b: Team) -> None:
    shop = Shop(database, team_a, is_approved=False)
    with database.transaction("control_app", team_a.id, team_a.person) as app:
        app.execute(
            """INSERT INTO control.model_prices (model_id, input_micro_inr_per_mtok, output_micro_inr_per_mtok,
                 usd_inr_rate, source_url, effective_from) VALUES (%s, 1, 1, 90, 'https://x.example', now())""",
            [shop.model],
        )
        route = insert(
            app,
            "INSERT INTO control.routes (team_id, name, strategy) VALUES (%s, %s, 'fastest') RETURNING id",
            *(team_a.id, f"route-{uuid.uuid4().hex[:8]}"),
        )
        app.execute("INSERT INTO control.route_targets VALUES (%s, %s, %s, 1)", [route, team_a.id, shop.model])
    shop.approve()

    def seen_by(team: Team) -> list[int]:
        with database.transaction("control_app", team.id) as app:
            row = app.execute(
                """SELECT (SELECT count(*) FROM control.providers WHERE id = %(box)s),
                          (SELECT count(*) FROM control.models WHERE id = %(model)s),
                          (SELECT count(*) FROM control.model_prices WHERE model_id = %(model)s),
                          (SELECT count(*) FROM control.routes WHERE id = %(route)s),
                          (SELECT count(*) FROM control.route_targets WHERE route_id = %(route)s)""",
                {"box": shop.box, "model": shop.model, "route": route},
            ).fetchone()
        return list(row or ())

    assert (seen_by(team_a), seen_by(team_b)) == ([1, 1, 1, 1, 1], [0, 0, 0, 0, 0])
    shop.give(shop.box, team_a, team_b)
    shop.give(route, team_a, team_b)
    assert seen_by(team_b) == [1, 1, 1, 1, 0]  # which models are behind the route is the business of its owner


def test_what_is_only_shown_can_be_known_and_not_used(database: Database, team_a: Team, team_b: Team) -> None:
    shop = Shop(database, team_a)
    assert shop.known(team_b) == set()
    with database.transaction("control_app", team_a.id, team_a.person) as app:
        app.execute("UPDATE control.things SET is_listed = true WHERE id = %s", [shop.box])
    assert (shop.known(team_b), shop.usable(team_b)) == ({shop.box}, set())


def test_access_ends_at_its_end(database: Database, team_a: Team, team_b: Team, team_c: Team) -> None:
    shop = Shop(database, team_a)
    shop.give(shop.box, team_a, team_b, ends_at=YESTERDAY)
    shop.give(shop.box, team_a, team_c, ends_at=datetime.now(UTC) + timedelta(days=1))
    assert shop.usable(team_b) == set()
    assert shop.usable(team_c) == {shop.box, shop.model}


def test_what_is_switched_off_works_for_nobody(database: Database, team_a: Team, team_b: Team) -> None:
    shop = Shop(database, team_a)
    shop.give(shop.box, team_a, team_b)
    with database.transaction("control_app", team_a.id, team_a.person) as app:
        app.execute("UPDATE control.models SET enabled = false WHERE id = %s", [shop.model])
    assert (shop.usable(team_a), shop.usable(team_b)) == ({shop.box}, {shop.box})


def test_only_the_owner_gives_something_away(database: Database, team_a: Team, team_b: Team, team_c: Team) -> None:
    shop = Shop(database, team_a)
    shop.give(shop.box, team_a, team_b)
    shop.give(shop.box, team_b, team_c)  # this row is allowed, and opens nothing
    assert (shop.usable(team_c), shop.known(team_c)) == (set(), set())


def test_a_team_keeps_a_box_with_all_that_is_in_it(database: Database, team_a: Team) -> None:
    shop, ravi = Shop(database, team_a), add_person(database, team_a)
    with database.transaction("control_app", team_a.id, team_a.person) as app:
        app.execute("INSERT INTO control.kept_things (team_id, thing_id) VALUES (%s, %s)", [team_a.id, shop.box])
    shop.give(shop.box, team_a, team_a, ravi)
    shop.give(shop.box, team_a, team_a, team_a.person, may="manage")  # looking after it is not using it
    assert shop.usable(team_a, ravi) == {shop.box, shop.model}
    assert shop.usable(team_a, team_a.person) == set()


def test_access_is_only_for_people_of_that_team(database: Database, team_a: Team, team_b: Team) -> None:
    shop = Shop(database, team_a)
    with pytest.raises(InsufficientPrivilege):
        shop.give(shop.box, team_a, team_b, team_a.person)
    shop.give(shop.box, team_a, team_b, team_b.person)
    assert shop.usable(team_b, team_b.person) == {shop.box, shop.model}
    assert shop.usable(team_b) == set()


# What belongs to another team


def test_no_team_changes_what_another_has_made(database: Database, team_a: Team, team_b: Team) -> None:
    """Without "WHERE", because then PostgreSQL asks only the rule for changing, and not also the one for reading."""
    shop = Shop(database, team_a)
    shop.give(shop.box, team_a, team_b)
    with only_trying(database, team_b.id, team_b.person) as app:
        assert app.execute("UPDATE control.providers SET enabled = false").rowcount == 0
        assert app.execute("UPDATE control.policies SET is_on = false").rowcount == 1  # its own


def test_a_policy_uses_only_checks_that_the_team_has(database: Database, team_a: Team, team_b: Team) -> None:
    add_policy = """INSERT INTO control.policies (team_id, name, group_id, places)
                    SELECT %s, 'Another', %s, '{question}'"""
    with database.transaction("control_app", team_a.id) as app:
        found = app.execute("SELECT group_id FROM control.policies WHERE team_id = %s", [team_a.id]).fetchone()
    assert found is not None
    with only_trying(database, team_a.id, team_a.person) as app:
        app.execute(add_policy, [team_a.id, found[0]])
    with only_trying(database, team_b.id, team_b.person) as app, pytest.raises(InsufficientPrivilege):
        app.execute(add_policy, [team_b.id, found[0]])


def server_of(database: Database, team: Team) -> tuple[uuid.UUID, uuid.UUID]:
    """The tool server that every team of the tests has, and its tool."""
    with database.transaction("control_app", team.id) as app:
        found = app.execute(
            "SELECT server_id, tools.id FROM control.tools JOIN control.tool_servers ON tool_servers.id = server_id"
            " WHERE team_id = %s",
            [team.id],
        ).fetchone()
    assert found is not None
    return found[0], found[1]


def test_no_team_approves_its_own_tool(database: Database, team_a: Team) -> None:
    _, tool = server_of(database, team_a)
    somebody_else = add_person(database, team_a)
    with only_trying(database, team_a.id, somebody_else) as app, pytest.raises(InsufficientPrivilege):
        app.execute("UPDATE control.tools SET approved_by = %s WHERE id = %s", [somebody_else, tool])


def test_nobody_approves_what_they_have_prepared(database: Database, team_a: Team) -> None:
    """Not even somebody of the Platform team, who may approve all the rest."""
    shop = Shop(database, team_a, is_approved=False)
    server, tool = server_of(database, team_a)
    somebody_else = add_person(database, team_a)
    with only_trying(database, team_a.id, team_a.person, "control_platform") as platform:
        for table, thing in (
            ("providers", shop.box),
            ("models", shop.model),
            ("tool_servers", server),
            ("tools", tool),
        ):
            approve = f"UPDATE control.{table} SET approved_by = %s WHERE id = %s".encode()  # noqa: S608
            with pytest.raises(CheckViolation), platform.transaction():
                platform.execute(approve, [team_a.person, thing])
            assert platform.execute(approve, [somebody_else, thing]).rowcount == 1


@pytest.mark.parametrize(
    ("columns", "values", "rule"),
    [
        ("is_custom", "true", "custom_ones_have_an_author"),
        ("is_custom, prepared_by", "false, %(person)s", "custom_ones_have_an_author"),
        ("is_custom, approved_by", "false, %(person)s", "only_custom_ones_are_approved"),
    ],
)
def test_an_account_says_who_has_made_it(
    database: Database, team_a: Team, columns: str, values: str, rule: str
) -> None:
    """Somebody has made each account that was typed in, and nobody those that came with the installation."""
    statement = f"""INSERT INTO control.providers (name, kind, base_url, {columns})
                    VALUES ('no-author', 'openai_format', 'https://x.example', {values})"""  # noqa: S608
    with pytest.raises(CheckViolation, match=rule), database.transaction("postgres") as owner:
        owner.execute(statement, {"person": team_a.person})


def test_the_keys_of_a_server_are_for_its_team(database: Database, team_a: Team, team_b: Team) -> None:
    server, _ = server_of(database, team_a)
    with only_trying(database, team_a.id, team_a.person) as app:
        app.execute("UPDATE control.tool_servers SET credential_ciphertext = 'sealed' WHERE id = %s", [server])
        assert app.execute("SELECT control.read_server_keys(%s)", [server]).fetchone() == (
            {"credential": "sealed", "headers": None},
        )
    with only_trying(database, team_b.id, team_b.person) as app:
        assert app.execute("SELECT control.read_server_keys(%s)", [server]).fetchone() == (None,)


def test_a_virtual_server_holds_only_tools_that_the_team_has(database: Database, team_a: Team, team_b: Team) -> None:
    _, tool = server_of(database, team_a)
    with only_trying(database, team_b.id, team_b.person) as app:
        virtual = insert(
            app,
            """INSERT INTO control.tool_servers (team_id, name, kind, prepared_by)
               VALUES (%s, %s, 'virtual', %s) RETURNING id""",
            *(team_b.id, f"mine-{uuid.uuid4().hex[:8]}", team_b.person),
        )
        with pytest.raises(InsufficientPrivilege):
            app.execute("INSERT INTO control.virtual_tools (server_id, tool_id) VALUES (%s, %s)", [virtual, tool])


# Calls of tools that wait for a person


def add_call(database: Database, team: Team, *, person: uuid.UUID | None = None, days: int = 1) -> uuid.UUID:
    with database.transaction("control_platform") as platform:
        return insert(
            platform,
            """INSERT INTO control.tool_calls
                 (team_id, fingerprint, tool_id, tool, effect, arguments, why, person_id, application,
                  request_id, ends_at)
               VALUES (%s, %s, %s, 'orders/cancel', 'write', '{}', '', %s, 'chat', 'x', now() + %s * interval '1 day')
               RETURNING id""",
            *(team.id, uuid.uuid4().hex, uuid.uuid4(), person, days),
        )


DECIDE = "UPDATE control.tool_calls SET status = 'approved', decided_by = %s, decided_at = now() WHERE id = %s"


def test_a_call_is_decided_once_in_time_and_by_somebody_else(database: Database, team_a: Team) -> None:
    ravi = add_person(database, team_a)
    call = add_call(database, team_a, person=ravi)
    with only_trying(database, team_a.id, ravi) as app:
        assert app.execute(DECIDE, [ravi, call]).rowcount == 0  # their own
    with only_trying(database, team_a.id, team_a.person) as app:
        assert app.execute(DECIDE, [team_a.person, call]).rowcount == 1
        assert app.execute(DECIDE, [team_a.person, call]).rowcount == 0  # a second time
        assert app.execute(DECIDE, [team_a.person, add_call(database, team_a, days=-1)]).rowcount == 0  # too late
        with pytest.raises(InsufficientPrivilege):
            app.execute(DECIDE, [ravi, add_call(database, team_a)])  # in the name of somebody else


# Documents, agents, prompts and comparisons


def test_no_team_decides_about_the_document_of_another(database: Database, team_a: Team, team_b: Team) -> None:
    with database.transaction("control_app", team_a.id, team_a.person) as app:
        base = insert(
            app,
            "INSERT INTO knowledge.bases (team_id, name, created_by) VALUES (%s, %s, %s) RETURNING id",
            *(team_a.id, f"base-{uuid.uuid4().hex[:8]}", team_a.person),
        )
        document = insert(
            app,
            "INSERT INTO knowledge.documents (base_id, team_id, name) VALUES (%s, %s, 'Refunds') RETURNING id",
            *(base, team_a.id),
        )
        app.execute(
            """INSERT INTO knowledge.versions (document_id, team_id, number, file_name, kind, content, uploaded_by)
               VALUES (%s, %s, 1, 'a.txt', 'text', 'x', %s)""",
            [document, team_a.id, team_a.person],
        )
    refuse_all = "UPDATE knowledge.versions SET decision = 'refused', decided_by = %s, decided_at = now()"
    with only_trying(database, team_a.id, team_a.person) as app:
        assert app.execute(refuse_all.encode(), [team_a.person]).rowcount == 1
    with only_trying(database, team_b.id, team_b.person) as app:
        assert app.execute(refuse_all.encode(), [team_b.person]).rowcount == 0


class Helper:
    """An agent of a team, and a conversation of one person with it."""

    def __init__(self, database: Database, team: Team) -> None:
        self.database, self.team = database, team
        with database.transaction("control_app", team.id, team.person) as app:
            self.id = insert(
                app,
                "INSERT INTO control.applications (team_id, name) VALUES (%s, %s) RETURNING id",
                *(team.id, f"agent-{uuid.uuid4().hex[:8]}"),
            )
            app.execute(
                "INSERT INTO control.agents (id, team_id, name, title, role_id) VALUES (%s, %s, %s, 'Helper', %s)",
                [self.id, team.id, f"agent-{uuid.uuid4().hex[:8]}", team.role],
            )
            self.version = insert(
                app,
                """INSERT INTO control.agent_versions
                     (agent_id, team_id, number, instructions, model, things, remembers, most_steps, most_seconds,
                      most_tokens, note, created_by)
                   VALUES (%s, %s, 1, 'Help', 'auto', '{}', true, 5, 60, 10000, '', %s) RETURNING id""",
                *(self.id, team.id, team.person),
            )
            self.session = insert(
                app,
                """INSERT INTO agents.sessions (agent_id, team_id, asked_by_team, person_id, application, title)
                   VALUES (%s, %s, %s, %s, 'console', 'Hello') RETURNING id""",
                *(self.id, team.id, team.id, team.person),
            )

    def ask(self, app: psycopg.Connection) -> uuid.UUID:
        return insert(
            app,
            """INSERT INTO agents.runs (session_id, agent_id, team_id, version_id, began, question, question_shown)
               VALUES (%s, %s, %s, %s, 'chat', 'x', 'x') RETURNING id""",
            *(self.session, self.id, self.team.id, self.version),
        )


def test_a_conversation_belongs_to_one_person(database: Database, team_a: Team) -> None:
    helper, ravi = Helper(database, team_a), add_person(database, team_a)
    with database.transaction("agent_runtime") as runtime:
        runtime.execute(
            "INSERT INTO agents.memories (agent_id, person_id, text) VALUES (%s, %s, 'likes tea')",
            [helper.id, team_a.person],
        )
    read_notes = "SELECT text FROM agents.memories WHERE agent_id = %s"
    with only_trying(database, team_a.id, team_a.person) as app:
        assert app.execute(read_notes, [helper.id]).fetchall() == [("likes tea",)]
        helper.ask(app)
    with only_trying(database, team_a.id, ravi) as app:
        assert app.execute(read_notes, [helper.id]).fetchall() == []
        with pytest.raises(InsufficientPrivilege):
            helper.ask(app)


def test_from_the_console_a_run_can_only_be_stopped(database: Database, team_a: Team) -> None:
    helper = Helper(database, team_a)
    change = "UPDATE agents.runs SET status = %s, finished_at = now() WHERE id = %s"
    with only_trying(database, team_a.id, team_a.person) as app:
        run = helper.ask(app)
        assert app.execute(change, ["stopped", run]).rowcount == 1
        assert app.execute(change, ["queued", run]).rowcount == 0  # it is over
        with pytest.raises(InsufficientPrivilege):
            app.execute(change, ["done", helper.ask(app)])


class Prompt:
    """A prompt with two versions, in a team that wants a second person for releases."""

    def __init__(self, database: Database, team: Team) -> None:
        self.database, self.team = database, team
        with database.transaction("postgres") as owner:
            owner.execute("UPDATE control.teams SET release_needs_approval = true WHERE id = %s", [team.id])
        with database.transaction("control_app", team.id, team.person) as app:
            self.id = insert(
                app,
                "INSERT INTO control.prompts (team_id, name) VALUES (%s, %s) RETURNING id",
                *(team.id, f"prompt-{uuid.uuid4().hex[:8]}"),
            )
            self.versions = [
                insert(
                    app,
                    """INSERT INTO control.prompt_versions (prompt_id, team_id, number, messages, created_by)
                       VALUES (%s, %s, %s, '[{"role": "system", "content": "Help."}]', %s) RETURNING id""",
                    *(self.id, team.id, number, team.person),
                )
                for number in (1, 2)
            ]

    def ask_for(self, version: uuid.UUID) -> uuid.UUID:
        with self.database.transaction("control_app", self.team.id, self.team.person) as app:
            return insert(
                app,
                """INSERT INTO control.change_requests
                     (team_id, kind, subject, proposal, note, requested_by, decided_in_team_id)
                   VALUES (%s, 'release', 'x', %s, '', %s, %s) RETURNING id""",
                *(self.team.id, json.dumps({"kind": "release", "version_id": str(version)})),
                *(self.team.person, self.team.id),
            )

    def release(self, app: psycopg.Connection, version: uuid.UUID, person: uuid.UUID) -> None:
        app.execute(
            """INSERT INTO control.prompt_labels (prompt_id, team_id, label, version_id, changed_by)
               VALUES (%s, %s, 'production', %s, %s)""",
            [self.id, self.team.id, version, person],
        )


APPROVE = "UPDATE control.change_requests SET status = 'approved', decided_by = %s, decided_at = now() WHERE id = %s"


def test_an_approval_releases_one_version_at_once(database: Database, team_a: Team) -> None:
    prompt, ravi = Prompt(database, team_a), add_person(database, team_a)
    first, second = prompt.versions
    request = prompt.ask_for(first)
    with only_trying(database, team_a.id, ravi) as app:
        app.execute(APPROVE, [ravi, request])
        prompt.release(app, first, ravi)
    with only_trying(database, team_a.id, ravi) as app:
        app.execute(APPROVE, [ravi, request])
        with pytest.raises(CheckViolation, match="second person"):
            prompt.release(app, second, ravi)
    with database.transaction("control_app", team_a.id, ravi) as app:
        app.execute(APPROVE, [ravi, request])
    with only_trying(database, team_a.id, ravi) as app, pytest.raises(CheckViolation, match="second person"):
        prompt.release(app, first, ravi)  # in another transaction, so perhaps next week


def test_nobody_decides_in_the_name_of_somebody_else(database: Database, team_a: Team) -> None:
    prompt, ravi = Prompt(database, team_a), add_person(database, team_a)
    request = prompt.ask_for(prompt.versions[0])
    with only_trying(database, team_a.id, team_a.person) as app, pytest.raises(InsufficientPrivilege):
        app.execute(APPROVE, [ravi, request])


def test_a_comparison_uses_only_what_the_team_has(database: Database, team_a: Team, team_b: Team) -> None:
    add_questions = "INSERT INTO control.datasets (team_id, name, created_by) VALUES (%s, %s, %s) RETURNING id"
    add_run = """INSERT INTO control.eval_runs (team_id, dataset_id, judge_model, requested_by)
                 VALUES (%s, %s, 'auto', %s) RETURNING id"""
    add_side = (
        "INSERT INTO control.eval_variants (run_id, team_id, prompt_version_id, model) VALUES (%s, %s, %s, 'auto')"
    )
    prompts = {team.id: Prompt(database, team).versions[0] for team in (team_a, team_b)}
    with database.transaction("control_app", team_a.id, team_a.person) as app:
        theirs = insert(app, add_questions, team_a.id, uuid.uuid4().hex, team_a.person)
    with only_trying(database, team_b.id, team_b.person) as app:
        ours = insert(app, add_questions, team_b.id, uuid.uuid4().hex, team_b.person)
        run = insert(app, add_run, team_b.id, ours, team_b.person)
        app.execute(add_side, [run, team_b.id, prompts[team_b.id]])
        with pytest.raises(InsufficientPrivilege), app.transaction():
            app.execute(add_side, [run, team_b.id, prompts[team_a.id]])
        with pytest.raises(InsufficientPrivilege):
            insert(app, add_run, team_b.id, theirs, team_b.person)


# Refunds, and who opens the chat of the customers


def add_refund(database: Database, team: Team) -> uuid.UUID:
    helper = Helper(database, team)
    with database.transaction("control_platform") as platform:
        platform.execute(
            """INSERT INTO control.refund_rules (team_id, most_for_an_order_micro_inr, most_for_a_customer_micro_inr,
                 most_for_an_agent_micro_inr, ceiling_micro_inr, days) VALUES (%s, 1, 1, 1, 1000, 2)""",
            [team.id],
        )
    with database.transaction("agent_runtime") as runtime:
        customer = insert(runtime, "INSERT INTO demo.customers (name, visitor) VALUES ('Asha', 'x') RETURNING id")
        order = insert(
            runtime,
            """INSERT INTO demo.orders (customer_id, number, restaurant, status, ordered_at, delivered_at)
               VALUES (%s, %s, 'Biryani House', 'delivered', now(), now()) RETURNING id""",
            *(customer, uuid.uuid4().hex),
        )
        return insert(
            runtime,
            """INSERT INTO demo.refunds (team_id, agent_id, customer_id, order_id, amount_micro_inr, problem, words,
                 status, why) VALUES (%s, %s, %s, %s, 500, 'missing', '', 'waiting', 'large') RETURNING id""",
            *(team.id, helper.id, customer, order),
        )


def test_a_refund_is_seen_and_decided_in_its_team(database: Database, team_a: Team, team_b: Team) -> None:
    refund, ravi = add_refund(database, team_a), add_person(database, team_a)
    pay = "UPDATE demo.refunds SET status = 'paid', decided_by = %s, decided_at = now() WHERE id = %s"
    with only_trying(database, team_b.id, team_b.person) as app:
        assert app.execute("SELECT FROM demo.refunds").fetchall() == []
        assert app.execute("SELECT FROM demo.orders").fetchall() == []
        assert app.execute(pay, [team_b.person, refund]).rowcount == 0
    with only_trying(database, team_a.id, team_a.person) as app:
        with pytest.raises(InsufficientPrivilege), app.transaction():
            app.execute(pay, [ravi, refund])
        assert app.execute(pay, [team_a.person, refund]).rowcount == 1


def test_which_key_opens_the_chat_of_customers(database: Database, team_a: Team) -> None:
    def is_open(key_hash: str) -> bool:
        with database.transaction("agent_runtime") as runtime:
            found = runtime.execute("SELECT team_id FROM control.find_caller(%s, 'customer_passes')", [key_hash])
            return found.fetchall() == [(team_a.id,)]

    chat, other = uuid.uuid4().hex * 2, uuid.uuid4().hex * 2
    with database.transaction("control_app", team_a.id, team_a.person) as app:
        key = insert_key(app, team_a.id, key_hash=chat, uses=["customer_passes"], role_id=team_a.role)
        insert_key(app, team_a.id, key_hash=other, uses=["agents"], role_id=team_a.role)
    assert (is_open(chat), is_open(other)) == (True, False)

    switch = "UPDATE control.applications SET disabled_at = %s WHERE id = %s"
    with database.transaction("control_app", team_a.id, team_a.person) as app:
        app.execute(switch, [YESTERDAY, team_a.application])
    assert not is_open(chat)
    with database.transaction("control_app", team_a.id, team_a.person) as app:
        app.execute(switch, [None, team_a.application])
        app.execute("UPDATE control.api_keys SET revoked_at = now() WHERE id = %s", [key])
    assert not is_open(chat)


# What the limits count


def test_the_use_of_a_limit_adds_up_and_counts_nothing_twice(database: Database, team_a: Team) -> None:
    with database.transaction("control_app", team_a.id) as app:
        found = app.execute("SELECT id FROM control.limits WHERE team_id = %s", [team_a.id]).fetchone()
    assert found is not None
    counter = f"{found[0]}:together:total"
    counted_in = [{"limit_id": str(found[0]), "subject": "together", "counter": counter}]
    first, second = (record(str(team_a.id), counted_in=counted_in) for _ in range(2))
    assert add(database, first, first) == 1  # the same one twice in one batch
    assert add(database, first, second) == 1
    with database.transaction("ingester") as ingester:
        used = ingester.execute(
            "SELECT micro_inr, tokens, requests FROM billing.limits_in_use() WHERE counter = %s", [counter]
        ).fetchall()
    assert used == [(1400, 30, 2)]
