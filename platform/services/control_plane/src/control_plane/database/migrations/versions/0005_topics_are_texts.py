"""Every blocked topic must be a text. The SQL is in the folder sql_0005."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    run_all("sql_0005")


def downgrade() -> None:
    run_undo("sql_0005")
