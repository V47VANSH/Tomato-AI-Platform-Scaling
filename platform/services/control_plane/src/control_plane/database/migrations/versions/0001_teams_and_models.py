"""Teams, roles, keys, models and routes, and the rules that keep teams apart.

The SQL is in the folder sql_0001. Its files run in the order of their numbers.
"""

from control_plane.database.sql_files import run_all, run_undo

revision = "0001"
down_revision = None


def upgrade() -> None:
    run_all("sql_0001")


def downgrade() -> None:
    run_undo("sql_0001")
