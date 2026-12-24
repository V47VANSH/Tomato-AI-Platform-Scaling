"""Custom models, and who prepared and approved them. The SQL is in the folder sql_0011."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0011"
down_revision = "0010"


def upgrade() -> None:
    run_all("sql_0011")


def downgrade() -> None:
    run_undo("sql_0011")
