"""Knowledge: documents that agents and people can search. The SQL is in the folder sql_0029."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0029"
down_revision = "0028"


def upgrade() -> None:
    run_all("sql_0029")


def downgrade() -> None:
    run_undo("sql_0029")
