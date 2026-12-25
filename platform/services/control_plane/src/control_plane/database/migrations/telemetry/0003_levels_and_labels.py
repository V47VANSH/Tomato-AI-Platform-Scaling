"""How sensitive a request was, and what its caller said about it. The SQL is in sql_0003."""

from control_plane.database.sql_files import TELEMETRY_VERSIONS, run_all, run_undo

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    run_all("sql_0003", TELEMETRY_VERSIONS)


def downgrade() -> None:
    run_undo("sql_0003", TELEMETRY_VERSIONS)
