"""A team can have its texts deleted earlier. The SQL is in sql_0007."""

from control_plane.database.sql_files import TELEMETRY_VERSIONS, run_all, run_undo

revision = "0007"
down_revision = "0006"


def upgrade() -> None:
    run_all("sql_0007", TELEMETRY_VERSIONS)


def downgrade() -> None:
    run_undo("sql_0007", TELEMETRY_VERSIONS)
