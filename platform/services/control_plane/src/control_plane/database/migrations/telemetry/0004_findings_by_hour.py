"""What the guardrails found, by hour. The SQL is in sql_0004."""

from control_plane.database.sql_files import TELEMETRY_VERSIONS, run_all, run_undo

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    run_all("sql_0004", TELEMETRY_VERSIONS)


def downgrade() -> None:
    run_undo("sql_0004", TELEMETRY_VERSIONS)
