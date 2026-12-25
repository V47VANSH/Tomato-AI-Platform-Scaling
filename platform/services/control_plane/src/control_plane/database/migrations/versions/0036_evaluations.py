"""Data sets, and comparisons of prompts and models on them. The SQL is in the folder sql_0036."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0036"
down_revision = "0035"


def upgrade() -> None:
    run_all("sql_0036")


def downgrade() -> None:
    run_undo("sql_0036")
