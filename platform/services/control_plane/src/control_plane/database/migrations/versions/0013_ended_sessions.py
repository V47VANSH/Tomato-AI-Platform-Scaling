"""Signing out counts at once, also for a stolen copy of the session. The SQL is in the folder sql_0013."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0013"
down_revision = "0012"


def upgrade() -> None:
    run_all("sql_0013")


def downgrade() -> None:
    run_undo("sql_0013")
