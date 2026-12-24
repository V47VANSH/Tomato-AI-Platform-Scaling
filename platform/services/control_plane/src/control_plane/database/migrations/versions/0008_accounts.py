"""An account with a temporary password that has to be changed. The SQL is in the folder sql_0008."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0008"
down_revision = "0007"


def upgrade() -> None:
    run_all("sql_0008")


def downgrade() -> None:
    run_undo("sql_0008")
