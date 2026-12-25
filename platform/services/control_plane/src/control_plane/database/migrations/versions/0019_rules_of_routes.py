"""What a route says about its models. The SQL is in the folder sql_0019."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0019"
down_revision = "0018"


def upgrade() -> None:
    run_all("sql_0019")


def downgrade() -> None:
    run_undo("sql_0019")
