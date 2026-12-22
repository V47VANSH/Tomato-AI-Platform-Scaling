"""The audit log, and the one function that can add to it. The SQL is in the folder sql_0002."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    run_all("sql_0002")


def downgrade() -> None:
    run_undo("sql_0002")
