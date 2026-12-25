"""Who used what, in each hour. The SQL is in sql_0006."""

from control_plane.database.sql_files import TELEMETRY_VERSIONS, run_all, run_undo

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    run_all("sql_0006", TELEMETRY_VERSIONS)


def downgrade() -> None:
    run_undo("sql_0006", TELEMETRY_VERSIONS)
