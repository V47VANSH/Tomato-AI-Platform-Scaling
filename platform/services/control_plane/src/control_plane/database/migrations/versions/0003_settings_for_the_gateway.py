"""One version for all settings, and the budget and guardrail policy of a team. The SQL is in the folder sql_0003."""

from control_plane.database.sql_files import run_all, run_undo

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    run_all("sql_0003")


def downgrade() -> None:
    run_undo("sql_0003")
