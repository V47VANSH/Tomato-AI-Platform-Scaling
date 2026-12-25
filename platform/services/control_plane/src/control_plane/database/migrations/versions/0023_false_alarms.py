"""Marks for policies that were wrong about a request. The SQL is in the folder sql_0023."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0023"
down_revision = "0022"


def upgrade() -> None:
    run_all("sql_0023")


def downgrade() -> None:
    run_undo("sql_0023")
