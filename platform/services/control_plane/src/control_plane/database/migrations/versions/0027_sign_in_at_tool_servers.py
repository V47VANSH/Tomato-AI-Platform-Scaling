"""At some tool servers everybody signs in with their own account. The SQL is in the folder sql_0027."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0027"
down_revision = "0026"


def upgrade() -> None:
    run_all("sql_0027")


def downgrade() -> None:
    run_undo("sql_0027")
