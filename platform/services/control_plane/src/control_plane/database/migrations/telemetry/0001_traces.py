"""Traces and the summary for the dashboard, in a database of their own. The SQL is in sql_0001 beside this file."""

from control_plane.database.sql_files import TELEMETRY_VERSIONS, run_all, run_undo

revision = "0001"
down_revision = None


def upgrade() -> None:
    run_all("sql_0001", TELEMETRY_VERSIONS)


def downgrade() -> None:
    run_undo("sql_0001", TELEMETRY_VERSIONS)
