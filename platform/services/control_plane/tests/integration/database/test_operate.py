"""The commands of an operator, from the terminal to what the gateway is told."""

import hashlib
import re

import pytest
from control_plane.database.migrate import migrate_forwards
from control_plane.operate import main

from .throwaway_server import Database, create_database, describe_environment


@pytest.fixture(scope="module")
def database(server_port: int) -> Database:
    database = create_database(server_port, "operate")
    migrate_forwards(database.migrator_address())
    return database


@pytest.fixture(autouse=True)
def use_database(database: Database, monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in describe_environment(database).items():
        monkeypatch.setenv(name, value)


def test_a_team_gets_a_key_and_loses_it(database: Database, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["create-team", "support", "Customer support"]) == 0
    team = capsys.readouterr().out.strip()
    assert main(["create-key", "support", "--application", "support-chat"]) == 0
    key = capsys.readouterr().out.strip()

    assert re.fullmatch(r"tmt_[A-Za-z0-9_-]{43}", key)
    with database.transaction("control_platform") as platform:
        stored = platform.execute(
            """SELECT keys.team_id::text, prefix, key_hash, uses, application, environment, rpm_limit, expires_at,
                      revoked_at, roles.name, roles.team_id
               FROM control.api_keys AS keys JOIN control.roles ON roles.id = role_id"""
        ).fetchall()
    assert stored == [
        (
            *(team, key[:8], hashlib.sha256(key.encode()).hexdigest(), ["models"], "support-chat", "development"),
            *(None, None, None, "Viewer", None),
        )
    ]

    assert main(["revoke-key", "support", key[:8]]) == 0
    assert capsys.readouterr().out.strip() == "revoked"
    assert main(["revoke-key", "support", key[:8]]) == 1
    assert f"no working key that begins with {key[:8]}" in capsys.readouterr().err

    with database.transaction("control_platform") as platform:
        log = platform.execute(
            "SELECT action, actor_kind, actor_id, team_id::text, after::text FROM audit.audit_log ORDER BY id"
        ).fetchall()
    assert [entry[0] for entry in log] == ["team.created", "application.created", "key.created", "key.revoked"]
    assert {entry[1:4] for entry in log} == {("service", "operator command", team)}
    assert key[:8] in log[2][4]
    assert all(key not in entry[4] and stored[0][2] not in entry[4] for entry in log)  # neither the key nor its hash


def test_revoking_is_limited_to_the_named_team(database: Database, capsys: pytest.CaptureFixture[str]) -> None:
    main(["create-team", "one", "One"])
    main(["create-team", "two", "Two"])
    capsys.readouterr()
    main(["create-key", "one", "--application", "a", "--environment", "production"])
    key = capsys.readouterr().out.strip()

    assert main(["revoke-key", "two", key[:8]]) == 1

    with database.transaction("control_platform") as platform:
        row = platform.execute(
            "SELECT revoked_at, environment FROM control.api_keys WHERE prefix = %s", [key[:8]]
        ).fetchone()
    assert row == (None, "production")


@pytest.mark.parametrize(
    ("arguments", "reason"),
    [
        (["create-team", "platform", "Again"], "The name platform is taken"),
        (["create-team", "Not Allowed", "X"], "lower-case letters"),
        (["create-key", "nobody", "--application", "x"], "There is no team nobody"),
        (["revoke-key", "nobody", "tmt_abcd"], "There is no team nobody"),
    ],
)
def test_what_cannot_be_done_says_why(
    database: Database, capsys: pytest.CaptureFixture[str], arguments: list[str], reason: str
) -> None:
    assert main(arguments) == 1

    output = capsys.readouterr()
    assert (output.out, reason in output.err) == ("", True)
    with database.transaction("control_platform") as platform:
        refused = platform.execute("SELECT FROM audit.audit_log WHERE after ->> 'name' IN ('Again', 'X')").fetchall()
    assert refused == []
