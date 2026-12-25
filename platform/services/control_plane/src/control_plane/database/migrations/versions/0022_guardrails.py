"""Groups of checks, and policies that say when they run. The SQL is in the folder sql_0022."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0022"
down_revision = "0021"


def upgrade() -> None:
    run_all("sql_0022")


def downgrade() -> None:
    run_undo("sql_0022")
