"""The usage ledger and its hourly summary. The SQL is in the folder sql_0006."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    run_all("sql_0006")


def downgrade() -> None:
    run_undo("sql_0006")
