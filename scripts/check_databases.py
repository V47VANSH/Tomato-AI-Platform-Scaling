"""Check that the running local databases have the layout described in docs/database-v5.md, and room for all services.

Start them first:  docker compose up -d --wait
Then run:          python scripts/check_databases.py
"""

import subprocess
import sys

MAIN_SCHEMAS = ["agents", "audit", "billing", "cache", "control", "demo", "knowledge"]
TELEMETRY_SCHEMAS = ["telemetry"]

LIST_SCHEMAS = "SELECT schema_name FROM information_schema.schemata"
LIST_EXTENSIONS = "SELECT extname FROM pg_extension"

# The most connections that each service may open to Postgres. Whoever comes after the last one gets an error.
MOST_CONNECTIONS = {
    "control-plane": 5 * 15,  # five users of the databases, each with SQLAlchemy's default of 5, and 10 more when busy
    "gateway-1": 10,
    "gateway-2": 10,
    "ingester": 2 * 3,
    "agent-runtime": 15,
    "eval-runner": 15,
}
KEPT_FOR_PEOPLE = 20  # for an administrator, a backup or a migration

# Schemas that every Postgres database has. They say nothing about our layout.
BUILT_IN_SCHEMAS = ["information_schema", "public"]


def run_in_container(service, command):
    """Run a command inside one of our containers and return the lines it prints."""
    full_command = ["docker", "compose", "exec", "-T", service] + command
    result = subprocess.run(full_command, check=True, capture_output=True, text=True)
    return result.stdout.split()


def query(database, sql):
    """Run SQL and return the first column as a list."""
    return run_in_container("postgres", ["psql", "-U", "tomato", "-d", database, "-tA", "-c", sql])


def find_our_schemas(database):
    our_schemas = []
    for name in query(database, LIST_SCHEMAS):
        is_built_in = name in BUILT_IN_SCHEMAS or name.startswith("pg_")
        if not is_built_in:
            our_schemas.append(name)
    return sorted(our_schemas)


def check(description, is_correct):
    print("ok    " if is_correct else "WRONG ", description)
    return is_correct


def main():
    eviction_policy = run_in_container("redis", ["redis-cli", "config", "get", "maxmemory-policy"])

    connections = int(query("tomato", "SHOW max_connections")[0])
    needed = sum(MOST_CONNECTIONS.values()) + KEPT_FOR_PEOPLE

    results = [
        check("main database has its schemas", find_our_schemas("tomato") == MAIN_SCHEMAS),
        check("telemetry database has its schema", find_our_schemas("tomato_telemetry") == TELEMETRY_SCHEMAS),
        check("Postgres can store vectors", "vector" in query("tomato", LIST_EXTENSIONS)),
        check(f"Postgres has connections for all: {connections}, needed {needed}", connections >= needed),
        check("Postgres does not compile queries (jit), which delays settings", query("tomato", "SHOW jit") == ["off"]),
        check("Redis never deletes data to save memory", "noeviction" in eviction_policy),
    ]
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
