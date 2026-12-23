"""Find the uses of the test hook quickly. The SQL is in the folder sql_0004."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    run_all("sql_0004")


def downgrade() -> None:
    run_undo("sql_0004")
