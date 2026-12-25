"""Accounts at web services that are no models. The SQL is in the folder sql_0021."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0021"
down_revision = "0020"


def upgrade() -> None:
    run_all("sql_0021")


def downgrade() -> None:
    run_undo("sql_0021")
