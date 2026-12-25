"""A cache that gives an answer to the next one who asks the same in other words. SQL: sql_0034."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0034"
down_revision = "0033"


def upgrade() -> None:
    run_all("sql_0034")


def downgrade() -> None:
    run_undo("sql_0034")
