"""Limits for persons, models and the company, and alerts before one is reached. The SQL is in the folder sql_0024."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0024"
down_revision = "0023"


def upgrade() -> None:
    run_all("sql_0024")


def downgrade() -> None:
    run_undo("sql_0024")
