"""How sensitive the answers of a tool server are. The SQL is in the folder sql_0030."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0030"
down_revision = "0029"


def upgrade() -> None:
    run_all("sql_0030")


def downgrade() -> None:
    run_undo("sql_0030")
