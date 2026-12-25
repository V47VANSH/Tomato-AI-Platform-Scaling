"""Calls of tools, and how many there were in each hour. The SQL is in sql_0005."""

from control_plane.database.sql_files import TELEMETRY_VERSIONS, run_all, run_undo

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    run_all("sql_0005", TELEMETRY_VERSIONS)


def downgrade() -> None:
    run_undo("sql_0005", TELEMETRY_VERSIONS)
