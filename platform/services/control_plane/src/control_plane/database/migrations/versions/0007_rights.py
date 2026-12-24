"""The last admin of a team, and other rules about rights. The SQL is in the folder sql_0007."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0007"
down_revision = "0006"


def upgrade() -> None:
    run_all("sql_0007")


def downgrade() -> None:
    run_undo("sql_0007")
