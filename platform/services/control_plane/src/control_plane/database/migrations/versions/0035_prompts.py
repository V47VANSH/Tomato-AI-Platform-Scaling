"""Saved prompts with versions and labels. SQL: sql_0035."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0035"
down_revision = "0034"


def upgrade() -> None:
    run_all("sql_0035")


def downgrade() -> None:
    run_undo("sql_0035")
