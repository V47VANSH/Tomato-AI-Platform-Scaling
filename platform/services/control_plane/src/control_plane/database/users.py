"""Create the database users that the design describes (docs, Database, "Keeping teams apart").

Only the server's administrator (a "superuser") can do this, so it is not a migration: migrations run as the user
"migrator", who owns the tables and nothing else. Users belong to the whole server. Running this again changes nothing
that is already right.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field

import psycopg
from psycopg import sql

MIGRATOR = "migrator"

# Each service logs in as its own user. None is an administrator, and none may skip the row rules.
SERVICES = [
    "control_app",
    "control_platform",
    "control_snapshot",
    "gateway",
    "ingester",
    "eval_runner",
    "agent_runtime",
]

# Owns the few functions that may do more than their caller. Nobody can log in as this user.
FUNCTION_OWNER = "function_owner"


@dataclass(frozen=True)
class Layout:
    """What one of our databases needs before its migrations can run."""

    schemas: list[str]  # locally infra/postgres/init.sql has created these already
    function_schemas: list[str]  # where FUNCTION_OWNER owns tables, so that nobody else can write to them
    services: list[str]  # who may connect
    extensions: list[str] = field(default_factory=list)


MAIN = Layout(
    schemas=["control", "audit", "billing", "cache", "knowledge", "agents", "demo"],
    function_schemas=["audit", "billing"],
    services=SERVICES,
    extensions=["vector"],
)
TELEMETRY = Layout(
    schemas=["telemetry"],
    function_schemas=["telemetry"],
    services=["control_app", "control_platform", "ingester"],
)


def password_variable(user: str) -> str:
    """control_app  ->  CONTROL_APP_DB_PASSWORD"""
    return f"{user.upper()}_DB_PASSWORD"


def prepare_server(administrator: psycopg.Connection, environment: Mapping[str, str], layout: Layout = MAIN) -> None:
    """Create users and schemas and share out the rights that migrations rely on, all in one transaction.

    The users belong to the server. Both databases may stand on one server or on two, so this is done for each.
    """
    with administrator.transaction():
        for user in [MIGRATOR, *SERVICES]:
            create_user(administrator, user)
            password = environment.get(password_variable(user), "")
            if password:
                allow_login(administrator, user, password)
        create_user(administrator, FUNCTION_OWNER)

        # The migrator may hand a table to the function owner, but does not have its rights all the time.
        run(administrator, "GRANT {} TO {} WITH INHERIT FALSE, SET TRUE", FUNCTION_OWNER, MIGRATOR)
        prepare_database(administrator, layout)
        for schema in layout.schemas:
            run(administrator, "CREATE SCHEMA IF NOT EXISTS {}", schema)
            run(administrator, "ALTER SCHEMA {} OWNER TO {}", schema, MIGRATOR)
        for schema in layout.function_schemas:
            run(administrator, "GRANT USAGE, CREATE ON SCHEMA {} TO {}", schema, FUNCTION_OWNER)


def create_user(administrator: psycopg.Connection, user: str) -> None:
    """Create a user that cannot log in yet, unless it exists."""
    exists = administrator.execute("SELECT FROM pg_roles WHERE rolname = %s", [user]).fetchone() is not None
    if not exists:
        run(administrator, "CREATE ROLE {} NOLOGIN", user)
    # Said every time, so that a right given by hand does not stay.
    run(administrator, "ALTER ROLE {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS", user)


def allow_login(administrator: psycopg.Connection, user: str, password: str) -> None:
    """Set the password. We send only its scrambled form, so that the server cannot write the real one to its log."""
    scrambled = administrator.pgconn.encrypt_password(password.encode(), user.encode(), b"scram-sha-256").decode()
    statement = sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(user), sql.Literal(scrambled))
    administrator.execute(statement)


def prepare_database(administrator: psycopg.Connection, layout: Layout) -> None:
    for extension in layout.extensions:
        run(administrator, "CREATE EXTENSION IF NOT EXISTS {}", extension)

    # By default every user of a server may connect to every database in it, and create temporary tables there.
    database = administrator.info.dbname
    run(administrator, "REVOKE ALL ON DATABASE {} FROM PUBLIC", database)
    for user in [MIGRATOR, *layout.services]:
        run(administrator, "GRANT CONNECT ON DATABASE {} TO {}", database, user)


def run(administrator: psycopg.Connection, statement: str, *names: str) -> None:
    """Run a statement whose {} are names. Names cannot be sent as values, so they are quoted here."""
    identifiers = [sql.Identifier(name) for name in names]
    administrator.execute(sql.SQL(statement).format(*identifiers))
