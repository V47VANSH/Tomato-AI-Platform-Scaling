"""Requests that somebody else has to approve. The SQL is in the folder sql_0010."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0010"
down_revision = "0009"


def upgrade() -> None:
    run_all("sql_0010")


def downgrade() -> None:
    run_undo("sql_0010")
