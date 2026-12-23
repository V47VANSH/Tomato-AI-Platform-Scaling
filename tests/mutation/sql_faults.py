"""Mistakes that somebody could make in the SQL that protects teams and the audit log.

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
]
