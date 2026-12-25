"""Servers with tools, for models that can do something. The SQL is in the folder sql_0025."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0025"
down_revision = "0024"


def upgrade() -> None:
    run_all("sql_0025")


def downgrade() -> None:
    run_undo("sql_0025")
