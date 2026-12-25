"""How sensitive the requests of an application are. The SQL is in the folder sql_0020."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0020"
down_revision = "0019"


def upgrade() -> None:
    run_all("sql_0020")


def downgrade() -> None:
    run_undo("sql_0020")
