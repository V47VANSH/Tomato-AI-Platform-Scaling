"""Limits for a whole provider account. The SQL is in the folder sql_0039."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0039"
down_revision = "0038"


def upgrade() -> None:
    run_all("sql_0039")


def downgrade() -> None:
    run_undo("sql_0039")
