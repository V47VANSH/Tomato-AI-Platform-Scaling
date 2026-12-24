"""Run the SQL files of a migration.

Our migrations are plain SQL, because most of what matters here, such as row rules and rights, has no Python form.
"""

from pathlib import Path

from alembic import op

MIGRATIONS = Path(__file__).parent / "migrations"
VERSIONS = MIGRATIONS / "versions"  # of the main database
TELEMETRY_VERSIONS = MIGRATIONS / "telemetry"


def run_all(folder: str, versions: Path = VERSIONS) -> None:
    """Run 1_teams.sql, 2_models.sql and so on, in the order of their numbers."""
    for file in sorted((versions / folder).glob("[0-9]_*.sql")):
        run_file(file)


def run_undo(folder: str, versions: Path = VERSIONS) -> None:
    run_file(versions / folder / "undo.sql")


def run_file(file: Path) -> None:
    """Run every statement of a file. Without "no_parameters", a % in the SQL would be taken for a placeholder."""
    connection = op.get_bind().execution_options(no_parameters=True)
    connection.exec_driver_sql(file.read_text(encoding="utf-8"))
