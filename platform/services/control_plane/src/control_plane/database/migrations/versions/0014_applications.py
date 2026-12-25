"""An application is a thing of its own, and no longer only a word on its keys. The SQL is in the folder sql_0014."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0014"
down_revision = "0013"


def upgrade() -> None:
    run_all("sql_0014")


def downgrade() -> None:
    run_undo("sql_0014")
