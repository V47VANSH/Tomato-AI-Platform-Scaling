"""Calls of tools can wait until a person has decided about them. The SQL is in the folder sql_0028."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0028"
down_revision = "0027"


def upgrade() -> None:
    run_all("sql_0028")


def downgrade() -> None:
    run_undo("sql_0028")
