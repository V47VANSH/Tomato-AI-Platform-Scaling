"""A team can remove its own budget, unless there is a cap. The SQL is in the folder sql_0009."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0009"
down_revision = "0008"


def upgrade() -> None:
    run_all("sql_0009")


def downgrade() -> None:
    run_undo("sql_0009")
