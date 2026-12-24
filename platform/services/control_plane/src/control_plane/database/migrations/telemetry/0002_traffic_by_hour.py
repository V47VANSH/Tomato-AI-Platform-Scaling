"""A second summary of the traces, by hour, for the pages about a week or a month. The SQL is in sql_0002."""

from control_plane.database.sql_files import TELEMETRY_VERSIONS, run_all, run_undo

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    run_all("sql_0002", TELEMETRY_VERSIONS)


def downgrade() -> None:
    run_undo("sql_0002", TELEMETRY_VERSIONS)
