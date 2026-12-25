"""The default roles must say what docs/decisions/0015 says. This table is a second, separate copy of that decision."""

import pytest

from .throwaway_server import Database

VIEWER = {"usage.read", "tools.use", "knowledge.use", "report_keys.create"}
DEVELOPER = VIEWER | {
    "development_keys.create",
    "messages.read",
    "prompts.edit",
    "agents.edit",
    "knowledge.edit",
    "evals.run",
}
MANAGER = DEVELOPER | {
    "releases.publish",
    "releases.approve",
    "tool_calls.approve",
    "refunds.approve",
    "guardrails.edit",
    "cache.edit",
    "routes.edit",
    "budgets.edit",
    "accounts.prepare",
    "tools.prepare",
}
ADMIN = MANAGER | {
    *("members.manage", "application_keys.manage", "roles.manage", "access.manage", "accounts.manage"),
    "tools.manage",
}

PLATFORM_VIEWER = {"platform.settings.read", "platform.usage.read"}
PLATFORM_DEVELOPER = PLATFORM_VIEWER | {
    "platform.routes.prepare",
    "accounts.prepare",
    "tools.prepare",
}
PLATFORM_MANAGER = PLATFORM_DEVELOPER | {
    "platform.budget_caps.approve",
    "platform.tools.approve",
    "platform.endpoints.approve",
}
PLATFORM_ADMIN = PLATFORM_MANAGER | {
    "platform.providers.manage",
    "platform.prices.manage",
    "platform.teams.manage",
    "platform.budget_caps.manage",
    "platform.guardrails.manage",
    "platform.people.manage",
    "platform.team_admins.assign",
}


@pytest.mark.parametrize(
    ("role", "in_every_team", "added_in_the_platform_team"),
    [
        ("Viewer", VIEWER, PLATFORM_VIEWER),
        ("Developer", DEVELOPER, PLATFORM_DEVELOPER),
        ("Manager", MANAGER, PLATFORM_MANAGER),
        ("Admin", ADMIN, PLATFORM_ADMIN),
    ],
)
def test_permissions(
    database: Database, role: str, in_every_team: set[str], added_in_the_platform_team: set[str]
) -> None:
    assert read_permissions(database, role, of_platform_team=False) == in_every_team
    assert read_permissions(database, role, of_platform_team=True) == in_every_team | added_in_the_platform_team


def read_permissions(database: Database, role: str, *, of_platform_team: bool) -> set[str]:
    with database.transaction("control_snapshot") as snapshot:
        rows = snapshot.execute(
            """SELECT permission FROM control.role_permissions JOIN control.roles ON roles.id = role_id
               WHERE is_default AND name = %s AND (roles.team_id IS NOT NULL) = %s""",
            [role, of_platform_team],
        ).fetchall()
    return {row[0] for row in rows}
