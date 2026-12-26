"""Which models are slow, so that people see it before they choose one. The SQL is in the folder sql_0038."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0038"
down_revision = "0037"


def upgrade() -> None:
    run_all("sql_0038")


def downgrade() -> None:
    run_undo("sql_0038")
