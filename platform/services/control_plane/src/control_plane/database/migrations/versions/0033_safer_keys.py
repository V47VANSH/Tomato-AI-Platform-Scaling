"""Keys that work only from some networks, that can be renewed, and that follow rules of the company. SQL: sql_0033."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0033"
down_revision = "0032"


def upgrade() -> None:
    run_all("sql_0033")


def downgrade() -> None:
    run_undo("sql_0033")
