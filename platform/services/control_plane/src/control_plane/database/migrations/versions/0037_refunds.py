"""Customers, their orders and refunds, and who decides about them. The SQL is in the folder sql_0037."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0037"
down_revision = "0036"


def upgrade() -> None:
    run_all("sql_0037")


def downgrade() -> None:
    run_undo("sql_0037")
