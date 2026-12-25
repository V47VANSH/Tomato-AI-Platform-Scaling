"""How long texts are kept, who may read them, and what people thought of an answer. The SQL is in sql_0032."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0032"
down_revision = "0031"


def upgrade() -> None:
    run_all("sql_0032")


def downgrade() -> None:
    run_undo("sql_0032")
