"""The price of tokens that a provider reads from its own cache. The SQL is in the folder sql_0017."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0017"
down_revision = "0016"


def upgrade() -> None:
    run_all("sql_0017")


def downgrade() -> None:
    run_undo("sql_0017")
