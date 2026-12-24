"""Mistakes that somebody could make in the SQL that protects teams, the audit log and the gateway's settings.

No tool invents mistakes in SQL, so these are written by hand. Each is one that a tired developer could really make.
When you add a rule to a migration, add here what it would look like broken.
"""

from dataclasses import dataclass


@dataclass
class Fault:
    """In this file, "right" becomes "wrong". A test must then fail."""

    name: str
    file: str
    right: str
    wrong: str


TEAMS = "sql_0001/1_teams.sql"
RULES = "sql_0001/4_row_rules.sql"
AUDIT = "sql_0002/1_audit_log.sql"
POLICIES = "sql_0003/1_team_policies.sql"
VERSION = "sql_0003/2_settings_version.sql"
TOPICS = "sql_0005/1_topics_are_texts.sql"
SNAPSHOT = "../../../repositories/snapshot.py"
HOOK = "../../../repositories/eval_teams.py"

FAULTS = [
    # Keeping teams apart
    Fault(
        "a table without row rules",
        RULES,
        "ALTER TABLE control.providers ENABLE ROW LEVEL SECURITY;\n",
        "",
    ),
    Fault(
        "a team may give a key another team's role",
        RULES,
        "    team_id = (SELECT control.current_team())\n"
        "    AND (role_id IS NULL OR control.role_fits_team(role_id, team_id))",
        "    team_id = (SELECT control.current_team())",
    ),
    Fault(
        "a team may give a member another team's role",
        RULES,
        "WITH CHECK (team_id = (SELECT control.current_team()) AND control.role_fits_team(role_id, team_id));",
        "WITH CHECK (team_id = (SELECT control.current_team()));",
    ),
    Fault(
        "shared roles are visible before a team is chosen",
        RULES,
        "CREATE POLICY app_reads_shared ON control.roles FOR SELECT TO control_app\n"
        "  USING (team_id IS NULL AND (SELECT control.current_team()) IS NOT NULL);",
        "CREATE POLICY app_reads_shared ON control.roles FOR SELECT TO control_app\n  USING (team_id IS NULL);",
    ),
    Fault(
        "a person's own teams stay visible after choosing one",
        RULES,
        "USING ((SELECT control.current_team()) IS NULL AND user_id = (SELECT control.current_person()));",
        "USING (user_id = (SELECT control.current_person()));",
    ),
    Fault(
        "a team can create a default role",
        RULES,
        "CREATE POLICY app_changes_custom_roles ON control.roles TO control_app\n"
        "  USING (team_id = (SELECT control.current_team()) AND NOT is_default);",
        "CREATE POLICY app_changes_custom_roles ON control.roles TO control_app\n"
        "  USING (team_id = (SELECT control.current_team()));",
    ),
    Fault(
        "a team can read a provider's credential",
        RULES,
        "GRANT SELECT (id, name, kind, is_custom, is_test, enabled) ON control.providers TO control_app;",
        "GRANT SELECT ON control.providers TO control_app;",
    ),
    Fault(
        "functions stay open to everyone",
        RULES,
        "REVOKE ALL ON ALL FUNCTIONS IN SCHEMA control FROM PUBLIC;\n",
        "",
    ),
    Fault(
        "a platform permission in a shared role",
        TEAMS,
        "OR (team_id IS NOT NULL AND team_id = control.platform_team())",
        "OR team_id = control.platform_team()",
    ),
    Fault(
        "an undo that forgets something",
        "sql_0002/undo.sql",
        "REVOKE USAGE ON SCHEMA audit FROM control_app, control_platform, agent_runtime;\n",
        "",
    ),
    # The audit log
    Fault(
        "no lock between two writers",
        AUDIT,
        "  PERFORM pg_advisory_xact_lock(hashtextextended('audit chain ' || coalesce(p_team::text, 'platform'), 0));\n",
        "  PERFORM pg_sleep(0.002);\n",
    ),
    Fault(
        "an entry that belongs to nobody",
        AUDIT,
        "(p_team IS NULL OR p_team IS DISTINCT FROM control.current_team())",
        "p_team IS DISTINCT FROM control.current_team()",
    ),
    Fault(
        "any kind of action is accepted",
        AUDIT,
        "allowed.service = session_user AND allowed.kind = split_part(p_action, '.', 1)",
        "allowed.service = session_user",
    ),
    Fault(
        "a hash that depends on the time zone",
        AUDIT,
        "entry.created_at AT TIME ZONE 'UTC'",
        "entry.created_at",
    ),
    Fault(
        "a hash without the outcome",
        AUDIT,
        "entry.outcome,\n    host(entry.source_ip)",
        "host(entry.source_ip)",
    ),
    Fault(
        "a team can read every audit entry",
        AUDIT,
        "CREATE POLICY app_own_team ON audit.audit_log FOR SELECT TO control_app\n"
        "  USING (team_id = (SELECT control.current_team()));",
        "CREATE POLICY app_own_team ON audit.audit_log FOR SELECT TO control_app\n  USING (true);",
    ),
    # Budgets, and noticing changes
    Fault(
        "a team can raise its own cap",
        POLICIES,
        "UPDATE (limit_micro_inr, limit_tokens)\n  ON control.budgets TO control_app",
        "UPDATE\n  ON control.budgets TO control_app",
    ),
    Fault(
        "a list inside the list counts as a blocked topic",
        TOPICS,
        "strict $[*]",
        "$[*]",
    ),
    Fault(
        "a gateway sees the budgets of all teams as one team's",
        SNAPSHOT,
        "FROM control.budgets WHERE budgets.team_id = teams.id",
        "FROM control.budgets",
    ),
    Fault(
        "a team without a policy is not protected",
        SNAPSHOT,
        "coalesce(policies.pii_mode, 'redact') AS pii_mode",
        "policies.pii_mode",
    ),
    Fault(
        "a limit in rupees can be removed under a cap",
        POLICIES,
        "ceiling_micro_inr IS NULL OR (limit_micro_inr IS NOT NULL AND limit_micro_inr <= ceiling_micro_inr)",
        "limit_micro_inr <= ceiling_micro_inr",
    ),
    Fault(
        "a table of settings that nobody watches",
        VERSION,
        "'users', 'teams',",
        "'teams',",
    ),
    Fault(
        "deleting is not noticed",
        VERSION,
        "AFTER INSERT OR UPDATE OR DELETE ON",
        "AFTER INSERT OR UPDATE ON",
    ),
    Fault(
        "only the first change ever is noticed",
        VERSION,
        "WHERE changed_by IS DISTINCT FROM pg_current_xact_id()",
        "WHERE changed_by IS NULL",
    ),
    Fault(
        "the service that reads the version can write it",
        VERSION,
        "GRANT SELECT ON control.settings_version TO control_snapshot;",
        "GRANT SELECT, UPDATE ON control.settings_version TO control_snapshot;",
    ),
    # What a gateway is told
    Fault("a revoked key is sent", SNAPSHOT, "WHERE keys.revoked_at IS NULL\n  AND", "WHERE"),
    Fault("an expired key is sent", SNAPSHOT, "keys.expires_at IS NULL OR keys.expires_at > now()", "true"),
    Fault("the key of a disabled person is sent", SNAPSHOT, "  AND owners.disabled_at IS NULL\n", ""),
    Fault(
        "a key without a role is sent",
        SNAPSHOT,
        "  AND coalesce(keys.role_id, members.role_id) IS NOT NULL\n",
        "",
    ),
    Fault("a disabled team is sent", SNAPSHOT, "WHERE teams.status = 'active' AND", "WHERE"),
    Fault(
        "a team without any route is sent", SNAPSHOT, " AND coalesce(teams.default_route_id, shared.id) IS NOT NULL", ""
    ),
    Fault(
        "a team's own default route is ignored",
        SNAPSHOT,
        "coalesce(teams.default_route_id, shared.id) AS",
        "shared.id AS",
    ),
    Fault(
        "the routes of a disabled team are sent",
        SNAPSHOT,
        "WHERE routes.team_id IS NULL OR routes.team_id IN (SELECT id FROM usable_teams)\n",
        "",
    ),
    Fault("the oldest price counts", SNAPSHOT, "prices.effective_from DESC", "prices.effective_from"),
    Fault("a switched-off model is sent", SNAPSHOT, "WHERE models.enabled AND", "WHERE"),
    Fault("a model of a switched-off provider is sent", SNAPSHOT, "AND providers.enabled AND", "AND"),
    Fault("a switched-off provider is sent", SNAPSHOT, "WHERE enabled AND", "WHERE"),
    Fault("the order of a route is lost", SNAPSHOT, "ORDER BY targets.position", "ORDER BY targets.position DESC"),
    # The test hook, which works without a login
    Fault("the limit counts every address", HOOK, "source_ip <<= network(:network) AND created_at", "created_at"),
    Fault("a limit for a minute that lasts a day", HOOK, "interval '1 minute'", "interval '1 day'"),
    Fault("yesterday's teams still count", HOOK, " AND created_at > now() - interval '1 day'", ""),
    Fault(
        "two callers can both be the last one allowed",
        HOOK,
        "pg_advisory_xact_lock(hashtextextended('test hook', 0))",
        "1",
    ),
    Fault("real teams are disabled when they are old", HOOK, "WHERE is_eval AND", "WHERE"),
    Fault("test teams stay for ever", HOOK, "created_at < now() - make_interval(days => :days)", ":days < 0"),
]
