"""What teams of tests know about each other. The SQL is in the folder sql_0018."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0018"
down_revision = "0017"


def upgrade() -> None:
    run_all("sql_0018")


def downgrade() -> None:
    run_undo("sql_0018")
