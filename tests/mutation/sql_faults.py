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
CUSTOM_MODELS = "sql_0011/1_custom_models.sql"
POLICIES = "sql_0003/1_team_policies.sql"
VERSION = "sql_0003/2_settings_version.sql"
TOPICS = "sql_0005/1_topics_are_texts.sql"
USAGE = "sql_0006/1_usage.sql"
COUNTING = "sql_0024/2_counting.sql"
ADMINS = "sql_0007/1_the_last_admin.sql"
LOCKS = "sql_0007/2_second_locks.sql"
CAPS = "sql_0009/1_removing_a_budget.sql"
REQUESTS = "sql_0010/1_change_requests.sql"
ONE_KIND = "sql_0012/1_one_kind.sql"
DAYS = "../telemetry/sql_0001/2_days.sql"
TRACES = "../telemetry/sql_0001/3_adding.sql"
HOURS = "../telemetry/sql_0002/1_traffic_by_hour.sql"
TRACE_STEPS = "../telemetry/sql_0005/1_tool_calls.sql"
TRACE_RULES = "../telemetry/sql_0001/4_row_rules.sql"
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
    # Rights: the last admin, keys and default roles
    Fault(
        "two admins can remove each other at the same moment",
        ADMINS,
        "  PERFORM pg_advisory_xact_lock(hashtextextended('the admins of ' || p_team::text, 0));\n",
        "",
    ),
    Fault(
        "a disabled account still counts as an admin",
        ADMINS,
        "WHERE members.team_id = p_team AND users.disabled_at IS NULL AND",
        "WHERE members.team_id = p_team AND",
    ),
    Fault(
        "the shared admin role counts in the Platform team",
        ADMINS,
        "      AND team_id IS NOT DISTINCT FROM (CASE WHEN p_team = control.platform_team() THEN p_team END)\n",
        "",
    ),
    Fault("only leaving is watched", ADMINS, "AFTER DELETE OR UPDATE OF role_id ON", "AFTER DELETE ON"),
    Fault("only a new role is watched", ADMINS, "AFTER DELETE OR UPDATE OF role_id ON", "AFTER UPDATE OF role_id ON"),
    Fault(
        "a disabled team cannot let its admins go",
        ADMINS,
        "EXISTS (SELECT FROM control.teams WHERE id = p_team AND status = 'active') AND NOT EXISTS",
        "NOT EXISTS",
    ),
    Fault(
        "a team without an admin cannot change at all",
        ADMINS,
        "  IF control.is_admin_role(OLD.role_id, OLD.team_id) THEN\n",
        "  IF true THEN\n",
    ),
    Fault(
        "a revoked key can be made valid again",
        LOCKS,
        "  USING (revoked_at IS NULL) WITH CHECK (true);",
        "  USING (true);",
    ),
    Fault(
        "one more way to be allowed instead of a second lock",
        LOCKS,
        "CREATE POLICY only_in_your_own_name ON control.api_keys AS RESTRICTIVE",
        "CREATE POLICY only_in_your_own_name ON control.api_keys AS PERMISSIVE",
    ),
    Fault(
        "the platform changes the default roles",
        LOCKS,
        "USING (NOT is_default AND (team_id",
        "USING ((team_id",
    ),
    Fault(
        "the platform gives a default role more permissions",
        LOCKS,
        "AND NOT roles.is_default AND (roles.team_id",
        "AND (roles.team_id",
    ),
    Fault(
        "the platform slips a permission without a team into a team's role",
        LOCKS,
        "    WHERE roles.id = role_id AND roles.team_id IS NOT DISTINCT FROM role_permissions.team_id\n"
        "      AND NOT roles.is_default AND (roles.team_id IS NULL OR roles.team_id = control.platform_team())",
        "    WHERE roles.id = role_id AND NOT roles.is_default",
    ),
    Fault(
        "an account that was disabled can be added to a team",
        LOCKS,
        "WHERE email = lower(p_email) AND disabled_at IS NULL",
        "WHERE email = lower(p_email)",
    ),
    Fault(
        "an address in capital letters is not found",
        LOCKS,
        "email = lower(p_email)",
        "email = p_email",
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
    Fault("a model of a switched-off provider is sent", SNAPSHOT, "AND providers.enabled\n", "\n"),
    Fault("a switched-off provider is sent", SNAPSHOT, "WHERE enabled AND (is_approved OR", "WHERE (is_approved OR"),
    Fault("switched-off knowledge is sent", SNAPSHOT, "WHERE enabled\n", "\n"),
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
    # The ledger
    Fault("a record that comes twice stops the ingester", COUNTING, "    ON CONFLICT DO NOTHING\n", ""),
    Fault("a new record replaces the sum", COUNTING, "cost_micro_inr = known.cost_micro_inr + ", "cost_micro_inr = "),
    Fault("requests are not added up", COUNTING, "requests = known.requests + EXCLUDED.requests,\n", "requests = 1,\n"),
    Fault(
        "input counts as output",
        COUNTING,
        "count(*), sum(input_tokens), sum(output_tokens)",
        "count(*), sum(input_tokens), sum(input_tokens)",
    ),
    Fault(
        "the hours are those of London",
        COUNTING,
        "date_trunc('hour', occurred_at, 'Asia/Kolkata')",
        "date_trunc('hour', occurred_at)",
    ),
    Fault(
        "the months are those of London",
        USAGE,
        "date_trunc('month', p_at AT TIME ZONE 'Asia/Kolkata')",
        "date_trunc('month', p_at AT TIME ZONE 'UTC')",
    ),
    Fault("only this month is ready", USAGE, "generate_series(0, 2)", "generate_series(0, 0)"),
    Fault(
        "a record of a month without a part is lost",
        COUNTING,
        "  PERFORM billing.add_month(months.at)\n",
        "  PERFORM months.at\n",
    ),
    Fault(
        "a part of the ledger without row rules",
        USAGE,
        "  EXECUTE format('ALTER TABLE billing.%I ENABLE ROW LEVEL SECURITY', part);\n",
        "",
    ),
    Fault(
        "the last hour before the day counts too",
        USAGE,
        "sum(cost_micro_inr) FILTER (WHERE hour >= p_day)",
        "sum(cost_micro_inr) FILTER (WHERE hour >= p_day - interval '1 hour')",
    ),
    Fault(
        "the month begins too late",
        USAGE,
        "sum(cost_micro_inr) FILTER (WHERE hour >= p_month)",
        "sum(cost_micro_inr) FILTER (WHERE hour > p_month)",
    ),
    Fault(
        "only the input counts for a budget in tokens",
        USAGE,
        "    sum(input_tokens + output_tokens)::bigint\n",
        "    sum(input_tokens)::bigint\n",
    ),
    Fault("negative costs", USAGE, "CHECK (cost_micro_inr >= 0)", ""),
    Fault(
        "a team sees the ledger of all",
        USAGE,
        "ON billing.usage_ledger FOR SELECT TO control_app\n  USING (team_id = (SELECT control.current_team()))",
        "ON billing.usage_ledger FOR SELECT TO control_app\n  USING (true)",
    ),
    Fault(
        "a team sees the summary of all",
        USAGE,
        "ON billing.usage_hour FOR SELECT TO control_app\n  USING (team_id = (SELECT control.current_team()))",
        "ON billing.usage_hour FOR SELECT TO control_app\n  USING (true)",
    ),
    Fault(
        "a service can change the ledger",
        USAGE,
        "GRANT SELECT ON billing.usage_ledger, billing.usage_hour",
        "GRANT SELECT, UPDATE, DELETE ON billing.usage_ledger, billing.usage_hour",
    ),
    Fault("every service can add usage", USAGE, "REVOKE ALL ON ALL FUNCTIONS IN SCHEMA billing FROM PUBLIC;\n", ""),
    # Traces
    Fault(
        "a trace that comes twice stops the ingester",
        TRACE_STEPS,
        "    ON CONFLICT DO NOTHING\n    RETURNING *",
        "    RETURNING *",
    ),
    Fault(
        "a trace that comes twice in one delivery stops the ingester",
        TRACE_STEPS,
        "    ON CONFLICT DO NOTHING -- the same",
        "    -- the same",
    ),
    Fault("a caller's mistake counts as our error", TRACE_STEPS, " AND status_code NOT BETWEEN 400 AND 499", ""),
    Fault(
        "a broken stream is no error",
        TRACE_STEPS,
        "error_code IS NOT NULL AND status_code NOT BETWEEN 400 AND 499",
        "status_code >= 500",
    ),
    Fault(
        "only exact answers from the cache count", TRACE_STEPS, "IN ('exact_hit', 'semantic_hit')", "IN ('exact_hit')"
    ),
    Fault(
        "two other models are two requests",
        TRACE_STEPS,
        "count(*) FILTER (WHERE fallback_count > 0)",
        "sum(fallback_count)",
    ),
    Fault(
        "every time is one range too low",
        TRACE_STEPS,
        "telemetry.latency_limits()) + 1 AS place",
        "telemetry.latency_limits()) AS place",
    ),
    Fault(
        "the ranges are not added up",
        TRACE_STEPS,
        "latency_counts = telemetry.add_counts(known.latency_counts, EXCLUDED.latency_counts)\n  ), summary_by_hour",
        "latency_counts = EXCLUDED.latency_counts\n  ), summary_by_hour",
    ),
    Fault(
        "the ranges of an hour are not added up",
        TRACE_STEPS,
        "latency_counts = telemetry.add_counts(known.latency_counts, EXCLUDED.latency_counts)\n  ), summary_of_tools",
        "latency_counts = EXCLUDED.latency_counts\n  ), summary_of_tools",
    ),
    Fault(
        "errors are not added up",
        TRACE_STEPS,
        "ON CONFLICT (minute, team_id, route, served_model) DO UPDATE SET\n"
        "      requests = known.requests + EXCLUDED.requests,\n      errors = known.errors + ",
        "ON CONFLICT (minute, team_id, route, served_model) DO UPDATE SET\n"
        "      requests = known.requests + EXCLUDED.requests,\n      errors = ",
    ),
    Fault(
        "requests of an hour are not added up",
        TRACE_STEPS,
        "ON CONFLICT (hour, team_id, route, served_model) DO UPDATE SET\n      requests = known.requests + ",
        "ON CONFLICT (hour, team_id, route, served_model) DO UPDATE SET\n      requests = ",
    ),
    Fault(
        "an hour begins at the full hour of UTC",
        TRACE_STEPS,
        "SELECT date_trunc('hour', minute, 'Asia/Kolkata') AS hour, team_id, route, served_model,",
        "SELECT date_trunc('hour', minute, 'UTC') AS hour, team_id, route, served_model,",
    ),
    Fault(
        "the traces from before are not in the hours",
        HOURS,
        "FROM telemetry.traffic_minute\nGROUP BY 1, 2, 3, 4;",
        "FROM telemetry.traffic_minute\nWHERE false GROUP BY 1, 2, 3, 4;",
    ),
    Fault("minutes are forgotten after a day", HOURS, "interval '7 days'", "interval '1 day'"),
    Fault(
        "a team reads the numbers of all",
        HOURS,
        "FOR SELECT TO control_app USING (team_id = (SELECT telemetry.current_team()));",
        "FOR SELECT TO control_app USING (true);",
    ),
    Fault(
        "a percentile is the end of its range",
        TRACES,
        "lower_end + (upper_end - lower_end) * (wanted - (until_here - number)) / number",
        "upper_end",
    ),
    Fault(
        "old texts are saved again",
        TRACE_STEPS,
        "    WHERE (incoming.started_at AT TIME ZONE 'UTC')::date + 1"
        " > ((now() - telemetry.keep_bodies()) AT TIME ZONE 'UTC')::date\n",
        "",
    ),
    Fault(
        "a trace that nobody keeps is saved",
        TRACE_STEPS,
        "> ((now() - telemetry.keep_traces()) AT TIME ZONE 'UTC')::date)",
        "> '2000-01-01'::date)",
    ),
    Fault("a trace without a date disappears", TRACE_STEPS, "'UTC')::date) IS NOT FALSE", "'UTC')::date)"),
    Fault("only today is ready", DAYS, "generate_series(0, 7) AS ahead;", "generate_series(0, 0) AS ahead;"),
    Fault(
        "a day is read from the name of any table",
        DAYS,
        "    WHERE inhparent = to_regclass('telemetry.' || p_table)\n",
        "    WHERE inhparent = to_regclass('telemetry.' || p_table)"
        " AND to_date(right(child.relname, 10), 'YYYY_MM_DD') IS NOT NULL\n",
    ),
    Fault("a day is dropped while a part of it is wanted", DAYS, "'YYYY_MM_DD') + 1 <= ", "'YYYY_MM_DD') <= "),
    Fault(
        "texts are kept as long as traces",
        DAYS,
        "telemetry.drop_old_days('trace_bodies', telemetry.keep_bodies())",
        "telemetry.drop_old_days('trace_bodies', telemetry.keep_traces())",
    ),
    Fault(
        "a part of the traces without row rules",
        DAYS,
        "  EXECUTE format('ALTER TABLE telemetry.%I ENABLE ROW LEVEL SECURITY', part);\n",
        "",
    ),
    Fault(
        "the platform reads the text of questions",
        TRACE_RULES,
        "GRANT SELECT ON telemetry.traces, telemetry.trace_attempts, telemetry.traffic_minute TO control_platform;",
        "GRANT SELECT ON telemetry.traces, telemetry.trace_attempts, telemetry.trace_bodies, telemetry.traffic_minute"
        " TO control_platform;",
    ),
    Fault(
        "a team reads the text of all",
        TRACE_RULES,
        "ON telemetry.trace_bodies FOR SELECT TO control_app USING (team_id = (SELECT telemetry.current_team()))",
        "ON telemetry.trace_bodies FOR SELECT TO control_app USING (true)",
    ),
    Fault(
        "every service can add traces",
        TRACE_RULES,
        "REVOKE ALL ON ALL FUNCTIONS IN SCHEMA telemetry FROM PUBLIC;\n",
        "",
    ),
    Fault(
        "a team removes its cap together with its budget",
        CAPS,
        "USING (ceiling_micro_inr IS NULL);",
        "USING (true);",
    ),
    # Requests that need a second person
    Fault(
        "somebody approves their own wish",
        REQUESTS,
        "CHECK (decided_by <> requested_by)",
        "CHECK (decided_by <> requested_by OR true)",
    ),
    Fault(
        "a team may write into the columns of the decision",
        REQUESTS,
        "UPDATE (status, decided_at)",
        "UPDATE",
    ),
    Fault(
        "a colleague withdraws somebody's wish",
        REQUESTS,
        " AND requested_by = (SELECT control.current_person())\n    AND status",
        "\n    AND status",
    ),
    Fault(
        "a decision is signed with another name",
        REQUESTS,
        "WITH CHECK (decided_by = (SELECT control.current_person()));",
        "WITH CHECK (true);",
    ),
    Fault(
        "a decision can be changed later",
        REQUESTS,
        "FOR UPDATE TO control_platform\n  USING (status = 'waiting')",
        "FOR UPDATE TO control_platform\n  USING (true)",
    ),
    Fault(
        "a request says nothing about what it is",
        ONE_KIND,
        "(proposal ->> 'kind') IS NOT DISTINCT FROM kind",
        "proposal ->> 'kind' = kind",
    ),
    Fault(
        "a request says one thing and means another",
        ONE_KIND,
        "(proposal ->> 'kind') IS NOT DISTINCT FROM kind",
        "proposal ->> 'kind' IS NOT NULL",
    ),
    Fault(
        "a team reads the requests of others",
        REQUESTS,
        "FOR SELECT TO control_app\n  USING (team_id = (SELECT control.current_team()));",
        "FOR SELECT TO control_app\n  USING (true);",
    ),
    Fault(
        "somebody asks in the name of a colleague",
        CUSTOM_MODELS,
        "team_id = (SELECT control.current_team())\n  AND requested_by = (SELECT control.current_person())\n);",
        "team_id = (SELECT control.current_team())\n);",
    ),
    # Custom models
    Fault(
        "somebody approves the model they prepared",
        CUSTOM_MODELS,
        "CHECK (approved_by <> prepared_by)",
        "CHECK (approved_by <> prepared_by OR true)",
    ),
    Fault(
        "a custom model is open to all teams at once",
        CUSTOM_MODELS,
        "GENERATED ALWAYS AS (NOT is_custom OR approved_by IS NOT NULL)",
        "GENERATED ALWAYS AS (true)",
    ),
    Fault(
        "nobody knows who prepared a custom model",
        CUSTOM_MODELS,
        "CHECK (is_custom = (prepared_by IS NOT NULL))",
        "CHECK (true)",
    ),
    Fault(
        "a built-in provider has somebody who approved it",
        CUSTOM_MODELS,
        "CHECK (is_custom OR approved_by IS NULL)",
        "CHECK (true)",
    ),
    Fault(
        "a team sees the model that is being prepared",
        CUSTOM_MODELS,
        "ELSE (SELECT control.current_team()) = control.platform_team() END",
        "ELSE (SELECT control.current_team()) IS NOT NULL END",
    ),
    Fault(
        "a team asks for an endpoint",
        CUSTOM_MODELS,
        "kind = 'budget_cap' AND team_id = (SELECT control.current_team())",
        "team_id = (SELECT control.current_team())",
    ),
    Fault(
        "the platform asks for a cap",
        CUSTOM_MODELS,
        "kind = 'endpoint' AND team_id = control.platform_team()",
        "team_id = control.platform_team()",
    ),
    Fault(
        "the platform asks in the name of a team",
        CUSTOM_MODELS,
        "kind = 'endpoint' AND team_id = control.platform_team()",
        "kind = 'endpoint'",
    ),
    Fault(
        "somebody of the platform asks in the name of a colleague",
        CUSTOM_MODELS,
        "team_id = control.platform_team() AND requested_by = (SELECT control.current_person())",
        "team_id = control.platform_team()",
    ),
    Fault(
        "somebody of the platform withdraws a colleague's request",
        CUSTOM_MODELS,
        "kind = 'endpoint' AND requested_by = (SELECT control.current_person()) AND status = 'withdrawn'",
        "kind = 'endpoint' AND status = 'withdrawn'",
    ),
    Fault(
        "the platform withdraws the request of a team",
        CUSTOM_MODELS,
        "kind = 'endpoint' AND requested_by = (SELECT control.current_person()) AND status = 'withdrawn'",
        "requested_by = (SELECT control.current_person()) AND status = 'withdrawn'",
    ),
]
