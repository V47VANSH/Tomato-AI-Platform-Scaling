"""Who may use what: one list for everything (docs/decisions/0041). The SQL is in the folder sql_0015."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0015"
down_revision = "0014"


def upgrade() -> None:
    run_all("sql_0015")


def downgrade() -> None:
    run_undo("sql_0015")
