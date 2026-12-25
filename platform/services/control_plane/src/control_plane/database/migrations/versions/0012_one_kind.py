"""What a request is about stands in two places, and both must say the same. The SQL is in the folder sql_0012."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0012"
down_revision = "0011"


def upgrade() -> None:
    run_all("sql_0012")


def downgrade() -> None:
    run_undo("sql_0012")
