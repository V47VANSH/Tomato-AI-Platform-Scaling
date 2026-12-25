"""Agents: what they are, and what they have done. The SQL is in the folder sql_0031."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0031"
down_revision = "0030"


def upgrade() -> None:
    run_all("sql_0031")


def downgrade() -> None:
    run_undo("sql_0031")
