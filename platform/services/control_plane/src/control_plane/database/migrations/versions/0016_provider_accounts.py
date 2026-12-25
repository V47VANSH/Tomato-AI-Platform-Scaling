"""Accounts at providers, which any team can add (docs/decisions/0042). The SQL is in the folder sql_0016."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0016"
down_revision = "0015"


def upgrade() -> None:
    run_all("sql_0016")


def downgrade() -> None:
    run_undo("sql_0016")
