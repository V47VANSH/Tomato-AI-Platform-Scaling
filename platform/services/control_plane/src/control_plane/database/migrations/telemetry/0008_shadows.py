"""Copies for a shadow are not traffic. The SQL is in sql_0008."""

from control_plane.database.sql_files import TELEMETRY_VERSIONS, run_all, run_undo

revision = "0008"
down_revision = "0007"


def upgrade() -> None:
    run_all("sql_0008", TELEMETRY_VERSIONS)


def downgrade() -> None:
    run_undo("sql_0008", TELEMETRY_VERSIONS)
