"""An ordinary web service can be used as tools, from its OpenAPI document. The SQL is in the folder sql_0026."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0026"
down_revision = "0025"


def upgrade() -> None:
    run_all("sql_0026")


def downgrade() -> None:
    run_undo("sql_0026")
