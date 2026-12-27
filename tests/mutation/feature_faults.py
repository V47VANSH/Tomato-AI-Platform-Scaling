"""Mistakes in what was built after the first console: access lists, limits, tools, knowledge, agents, prompts, refunds.

Each feature comes with the tests that must notice its mistakes. When you add a rule about access, money or approvals,
add here what it would look like broken.
"""

from dataclasses import dataclass

from sql_faults import Fault

SQL = "database/migrations/versions/"
RUNTIME = "../../../agent_runtime/src/agent_runtime/"

THE_RULE = SQL + "sql_0015/3_the_rule.sql"
OPENED_THINGS = SQL + "sql_0016/1_accounts.sql"
KNOWN_THINGS = SQL + "sql_0018/1_known_things.sql"
ACCESS_ROWS = SQL + "sql_0015/4_row_rules.sql"
ASKING = SQL + "sql_0035/2_row_rules.sql"
ACCOUNTS = SQL + "sql_0016/2_who_may.sql"
GUARDRAILS = SQL + "sql_0022/2_row_rules.sql"
COUNTING = SQL + "sql_0024/2_counting.sql"
TOOLS = SQL + "sql_0025/2_row_rules.sql"
WAITING_CALLS = SQL + "sql_0028/1_rules_and_waiting_calls.sql"
DOCUMENTS = SQL + "sql_0029/1_tables.sql"
DOCUMENT_ROWS = SQL + "sql_0029/2_row_rules.sql"
AGENT_ROWS = SQL + "sql_0031/3_row_rules.sql"
SAFER_KEYS = SQL + "sql_0033/1_safer_keys.sql"
CACHE = SQL + "sql_0034/2_row_rules.sql"
PROMPTS = SQL + "sql_0035/1_tables.sql"
EVALUATIONS = SQL + "sql_0036/2_row_rules.sql"
REFUND_TABLES = SQL + "sql_0037/1_tables.sql"
REFUND_ROWS = SQL + "sql_0037/2_who_may.sql"
REFUND_DESK = RUNTIME + "customers/desk.py"
REFUND_SUMS = RUNTIME + "customers/storage.py"
CHAT = RUNTIME + "customers/api.py"
PASSES = RUNTIME + "customers/passes.py"
ENGINE = RUNTIME + "agents/engine.py"
WORKER = RUNTIME + "agents/worker.py"
RUNS = RUNTIME + "agents/storage.py"
REPORTS_WITH_KEY = "api/platform_reports.py"
REPORTS_OF = "services/platform_reports.py"
KEY_ROWS = "repositories/keys.py"
SEARCHES = RUNTIME + "knowledge/storage.py"
COMPARISONS = "../../../eval_runner/src/eval_runner/storage.py"
SHARING = "services/access.py"
LIBRARY = "services/knowledge.py"
TOOL_SERVERS = "services/tool_servers.py"
AGENTS = "services/agents.py"
POLICIES = "services/guardrails.py"
LIMITS = "services/limits.py"
TOOL_RULES = "services/tool_rules.py"


@dataclass
class Feature:
    name: str
    tests: tuple[str, ...]  # in the folder of the database tests. test_row_rules.py always runs too
    faults: list[Fault]
    unit_tests: tuple[str, ...] = ()  # folders, from "platform"


FEATURES = [
    Feature(
        "access lists",
        ("access", "applications", "team_isolation", "rights"),
        [
            Fault(
                "another team gets more than the use of a thing",
                SHARING,
                'if wish.may != "use":',
                "if False:",
            ),
            Fault(
                "access to a whole box is taken back at one of its things",
                SHARING,
                "if grant.is_for_box:",
                "if False:",
            ),
            Fault(
                "somebody who has left the team gets what they asked for",
                SHARING,
                'if name is None:\n        raise Conflict("Whoever',
                'if False:\n        raise Conflict("Whoever',
            ),
            Fault(
                "a team knows what was given to another one",
                KNOWN_THINGS,
                "      AND (grants.to_kind = 'everyone' OR grants.to_team_id = p_team)\n",
                "",
            ),
            Fault(
                "what waits for approval is shown to others",
                KNOWN_THINGS,
                "AND is_listed AND is_approved AND NOT is_test",
                "AND is_listed AND NOT is_test",
            ),
            Fault(
                "a page of one team may ask about another",
                OPENED_THINGS,
                "IF session_user = 'control_app' AND p_team IS DISTINCT",
                "IF false AND p_team IS DISTINCT",
            ),
            Fault(
                "somebody gives away what belongs to another team",
                OPENED_THINGS,
                "      AND things.team_id = grants.given_in_team_id\n    WHERE things.is_approved AND grants.may",
                "    WHERE things.is_approved AND grants.may",
            ),
            Fault(
                "whoever may manage a thing may also use it",
                THE_RULE,
                "grants.to_team_id = p_team AND grants.may = 'use'\n",
                "grants.to_team_id = p_team\n",
            ),
            Fault(
                "a thing works for others before it is approved",
                OPENED_THINGS,
                "WHERE things.is_approved AND grants.may = 'use' AND",
                "WHERE grants.may = 'use' AND",
            ),
            Fault(
                "access never ends",
                OPENED_THINGS,
                "grants.may = 'use' AND (grants.ends_at IS NULL OR grants.ends_at > now())\n      AND (grants.to_kind",
                "grants.may = 'use'\n      AND (grants.to_kind",
            ),
            Fault(
                "what one person got works for their whole team",
                OPENED_THINGS,
                "grants.to_kind = 'team' OR grants.to_id = CASE",
                "true OR grants.to_id = CASE",
            ),
            Fault(
                "a thing that is switched off still works",
                OPENED_THINGS,
                "WHERE found.is_on\n    AND",
                "WHERE true\n    AND",
            ),
            Fault(
                "what a team keeps for chosen people works for all of it",
                THE_RULE,
                "WHERE kept_until IS NOT NULL AND limited_until IS NOT NULL",
                "WHERE limited_until IS NOT NULL",
            ),
            Fault(
                "a limited application gets everything of its team",
                THE_RULE,
                "WHERE kept_until IS NOT NULL AND limited_until IS NOT NULL",
                "WHERE kept_until IS NOT NULL",
            ),
            Fault(
                "a box that is kept leaves its content open",
                THE_RULE,
                "CASE WHEN coalesce(itself.thing_id, whole.thing_id) IS NULL THEN",
                "CASE WHEN itself.thing_id IS NULL THEN",
            ),
            Fault(
                "access can be given to a person who is not in that team",
                ACCESS_ROWS,
                "  AND control.is_in_team(to_kind, to_team_id, to_id)\n",
                "",
            ),
            Fault(
                "a team takes back what another has given",
                ACCESS_ROWS,
                "CREATE POLICY app_takes_back ON control.grants FOR DELETE TO control_app\n"
                "  USING (given_in_team_id = (SELECT control.current_team()));",
                "CREATE POLICY app_takes_back ON control.grants FOR DELETE TO control_app\n  USING (true);",
            ),
            Fault(
                "a team sees the things of all others",
                ACCESS_ROWS,
                "  USING (id IN (SELECT control.known_things((SELECT control.current_team()))));\n"
                "CREATE POLICY app_shows_its_own",
                "  USING (true);\nCREATE POLICY app_shows_its_own",
            ),
            Fault(
                "a team sees the accounts of all others",
                ACCESS_ROWS,
                "ON control.providers\n  USING (id IN (SELECT control.known_things((SELECT control.current_team()))));",
                "ON control.providers\n  USING (true);",
            ),
            Fault(
                "a team sees the models of all others",
                ACCESS_ROWS,
                "ON control.models\n  USING (id IN (SELECT control.known_things((SELECT control.current_team()))));",
                "ON control.models\n  USING (true);",
            ),
            Fault(
                "a team sees the prices of all others",
                ACCESS_ROWS,
                "ON control.model_prices\n  USING (model_id IN (SELECT control.known_things("
                "(SELECT control.current_team()))));",
                "ON control.model_prices\n  USING (true);",
            ),
            Fault(
                "a team sees the routes of all others",
                ACCESS_ROWS,
                "ON control.routes\n  USING (id IN (SELECT control.known_things((SELECT control.current_team()))));",
                "ON control.routes\n  USING (true);",
            ),
            Fault(
                "a team sees which models are behind a route of the platform that it does not know",
                ACCESS_ROWS,
                "USING (team_id IS NULL AND route_id IN",
                "USING (team_id IS NULL OR route_id IN",
            ),
        ],
    ),
    Feature(
        "provider accounts",
        ("provider_accounts", "change_requests"),
        [
            Fault(
                "a team makes its approved model free, and its budget never ends",
                ACCOUNTS,
                "AND NOT models.is_approved\n",
                "\n",
            ),
            Fault(
                "a team changes the account of another",
                ACCOUNTS,
                "CREATE POLICY app_changes_its_own ON control.providers FOR UPDATE TO control_app\n"
                "  USING (team_id = (SELECT control.current_team()));",
                "CREATE POLICY app_changes_its_own ON control.providers FOR UPDATE TO control_app\n  USING (true);",
            ),
        ],
    ),
    Feature(
        "guardrails and limits",
        ("guardrails", "limits", "usage_ledger"),
        [
            Fault(
                "a policy for chosen teams names none",
                POLICIES,
                'if (wish.covers == "chosen") != bool(wish.chosen_teams):',
                "if False:",
            ),
            Fault(
                "a limit for chosen teams names none",
                LIMITS,
                'if (wish.covers == "chosen") != bool(wish.chosen_teams):',
                "if False:",
            ),
            Fault(
                "a limit names an account that does not exist",
                LIMITS,
                "if unknown := named - await rows.find_accounts(visit.connection, named):",
                "if unknown := set():",
            ),
            Fault(
                "a rule for tools of chosen teams names none",
                TOOL_RULES,
                'if (wish.covers == "chosen") != bool(wish.chosen_teams):',
                "if False:",
            ),
            Fault(
                "a policy uses the checks of a team that never gave them",
                GUARDRAILS,
                "\n  AND group_id IN (SELECT thing_id FROM control.opened_things((SELECT control.current_team())))",
                "",
            ),
            Fault(
                "a team switches off the policy of another",
                GUARDRAILS,
                "CREATE POLICY app_changes ON control.policies FOR UPDATE TO control_app\n"
                "  USING (team_id = (SELECT control.current_team()));",
                "CREATE POLICY app_changes ON control.policies FOR UPDATE TO control_app\n  USING (true);",
            ),
            Fault(
                "a request that is reported twice counts twice",
                COUNTING,
                "SELECT DISTINCT new_rows.request_id",
                "SELECT new_rows.request_id",
            ),
            Fault(
                "our own checks count as requests of the team",
                COUNTING,
                "CASE WHEN (record ->> 'is_check')::boolean THEN 0 ELSE 1 END",
                "1",
            ),
            Fault(
                "a used limit forgets the money",
                COUNTING,
                "      micro_inr = known.micro_inr + EXCLUDED.micro_inr,\n",
                "      micro_inr = EXCLUDED.micro_inr,\n",
            ),
        ],
    ),
    Feature(
        "tools",
        ("tool_servers", "tool_approvals", "rights"),
        [
            Fault(
                "a new address gets the old key",
                TOOL_SERVERS,
                "keeps_key = secrets.credential is None and old.has_credential",
                "keeps_key = False",
            ),
            Fault(
                "a new address gets the old headers",
                TOOL_SERVERS,
                "keeps_headers = secrets.headers is None and bool(old.header_names)",
                "keeps_headers = False",
            ),
            Fault(
                "a new address gets the old secret for signing in",
                TOOL_SERVERS,
                "keeps_client = secrets.client is None and old.has_client",
                "keeps_client = False",
            ),
            Fault(
                "an approved server becomes another one",
                TOOL_SERVERS,
                "if old.is_approved:\n            raise",
                "if False:\n            raise",
            ),
            Fault(
                "a server changes while somebody decides about it",
                TOOL_SERVERS,
                "if server.is_waiting:",
                "if False:",
            ),
            Fault(
                "something else is approved than was asked for",
                TOOL_SERVERS,
                "if describe_for_approval(wish.server_id, server, tools) != wish:",
                "if False:",
            ),
            Fault(
                "a team approves its own tool",
                TOOLS,
                "IF session_user = 'control_app' AND NEW.approved_by IS NOT NULL",
                "IF false AND NEW.approved_by IS NOT NULL",
            ),
            Fault(
                "a team reads the keys of another team's server",
                TOOLS,
                "WHERE id = p_server AND team_id = control.current_team()",
                "WHERE id = p_server",
            ),
            Fault(
                "a virtual server holds tools that the team never got",
                TOOLS,
                "\n  AND tool_id IN (SELECT thing_id FROM control.opened_things((SELECT control.current_team())))",
                "",
            ),
            Fault(
                "somebody decides about a call that ended yesterday",
                WAITING_CALLS,
                "AND status = 'waiting' AND ends_at > now()",
                "AND status = 'waiting'",
            ),
            Fault(
                "a call can be decided twice",
                WAITING_CALLS,
                "AND status = 'waiting' AND ends_at > now()",
                "AND ends_at > now()",
            ),
            Fault(
                "somebody approves their own call, as far as the row rules go",
                WAITING_CALLS,
                "\n    AND person_id IS DISTINCT FROM (SELECT control.current_person())",
                "",
            ),
            Fault(
                "a decision is written in the name of somebody else",
                WAITING_CALLS,
                "WITH CHECK (status IN ('approved', 'refused') AND decided_by = (SELECT control.current_person()))",
                "WITH CHECK (status IN ('approved', 'refused'))",
            ),
        ],
    ),
    Feature(
        "knowledge",
        ("knowledge",),
        [
            Fault(
                "whoever writes a document approves it too",
                DOCUMENTS,
                "CHECK (decision <> 'approved' OR decided_by <> uploaded_by)",
                "CHECK (true)",
            ),
            Fault(
                "a document counts that was never approved",
                DOCUMENTS,
                "WHERE decision = 'approved' AND (valid_from",
                "WHERE (valid_from",
            ),
            Fault(
                "a document counts before its day",
                DOCUMENTS,
                "(valid_from IS NULL OR valid_from <= (now() AT TIME ZONE 'Asia/Kolkata')::date)",
                "true",
            ),
            Fault(
                "a team decides about the documents of another",
                DOCUMENT_ROWS,
                "USING (team_id = (SELECT control.current_team()) AND decision = 'waiting')",
                "USING (decision = 'waiting')",
            ),
            Fault(
                "somebody of another team is responsible for a document",
                LIBRARY,
                "if person_id is not None and not await",
                "if False and not await",
            ),
            Fault(
                "a version is approved that nobody could read",
                LIBRARY,
                'if is_approved and version.state != "ready":',
                "if False:",
            ),
            Fault(
                "a document ends before it begins",
                LIBRARY,
                "version.valid_from > version.valid_until",
                "version.valid_from is None",
            ),
            Fault(
                "the same file is a new version",
                LIBRARY,
                "if await rows.is_the_same(visit.connection, document_id, version.content):",
                "if False:",
            ),
            Fault(
                "a question is saved about a document of another base",
                LIBRARY,
                "if document_id not in {",
                "if document_id in {} and {",
            ),
            Fault(
                "a team puts documents of another into its own base",
                LIBRARY,
                "if not ours.issuperset(wish.documents):",
                "if False:",
            ),
        ],
    ),
    Feature(
        "agents",
        ("agents",),
        [
            Fault(
                "an agent uses more tokens than it may",
                ENGINE,
                "if work.tokens >= run.most_tokens:",
                "if False:",
            ),
            Fault(
                "an agent goes on after somebody stopped it",
                ENGINE,
                "if not await self._save(run, work, step):",
                "await self._save(run, work, step)\n        if False:",
            ),
            Fault(
                "an agent gets a stronger role later",
                AGENTS,
                "if wish.role_id != role_id:",
                "if False:",
            ),
            Fault(
                "somebody of another team answers for an agent",
                AGENTS,
                "if wish.owner_id != application.owner_id:",
                "if False:",
            ),
            Fault(
                "somebody reads the notes that an agent made about another person",
                AGENT_ROWS,
                "  person_id = (SELECT control.current_person())\n  OR (person_id IS NULL AND agent_id IN",
                "  person_id IS NOT NULL\n  OR (person_id IS NULL AND agent_id IN",
            ),
            Fault(
                "somebody goes on with the conversation of another person",
                AGENT_ROWS,
                "      AND sessions.person_id = (SELECT control.current_person())\n",
                "",
            ),
            Fault(
                "a stopped run can be started again from the console",
                AGENT_ROWS,
                "WITH CHECK (status = 'stopped')",
                "WITH CHECK (true)",
            ),
        ],
    ),
    Feature(
        "what is deleted, and what a crash leaves",
        ("forgetting", "agents"),
        [
            Fault(
                "conversations stay for ever",
                RUNS,
                "WHERE last_at < now() - interval '{KEEP_DAYS} days'",
                "WHERE last_at < now() - interval '{KEEP_DAYS} years'",
            ),
            Fault(
                "customers and their orders stay for ever",
                REFUND_SUMS,
                "make_interval(days => :keep_days)",
                "make_interval(years => :keep_days)",
            ),
            Fault("searches stay for ever", SEARCHES, "interval '90 days'", "interval '90 years'"),
            Fault(
                "comparisons stay for ever",
                COMPARISONS,
                "make_interval(days => :keep_days)",
                "make_interval(years => :keep_days)",
            ),
            Fault("a run of a crashed program never ends", RUNS, "interval '2 minutes'", "interval '2 years'"),
            Fault(
                "a run ends while somebody works on it",
                RUNS,
                "WHERE status = 'running' AND alive_at < now() - interval '2 minutes'",
                "WHERE status = 'running'",
            ),
            Fault(
                "helpers work on for an agent that has failed",
                RUNS,
                "parents.status IN ('stopped', 'failed')",
                "parents.status IN ('stopped')",
            ),
            Fault("a stopped agent waits for its model", WORKER, "if not goes_on:", "if False:"),
            Fault("a call of a tool is made twice after a restart", ENGINE, "if not work.is_calling:", "if True:"),
        ],
    ),
    Feature(
        "safer keys",
        ("safer_keys", "console_keys"),
        [
            Fault(
                "a key can live longer than it was allowed to",
                SAFER_KEYS,
                "IF NEW.expires_at IS NULL OR NEW.expires_at > OLD.expires_at THEN",
                "IF NEW.expires_at IS NULL THEN",
            ),
        ],
    ),
    Feature(
        "the cache",
        ("cache",),
        [
            Fault(
                "one team gets the answers of another",
                CACHE,
                "CREATE POLICY one_team ON cache.entries TO gateway USING (team_id = (SELECT control.current_team()));",
                "CREATE POLICY one_team ON cache.entries TO gateway USING (true);",
            ),
            Fault(
                "answers stay longer than the team keeps texts",
                CACHE,
                "least(ttl_seconds, text_days * 86400)",
                "ttl_seconds",
            ),
            Fault(
                "a cache that was switched off keeps its answers",
                CACHE,
                "WHERE team_id = p_team AND enabled AND status = 'active'",
                "WHERE team_id = p_team AND status = 'active'",
            ),
        ],
    ),
    Feature(
        "prompts",
        ("prompts", "change_requests"),
        [
            Fault(
                "a release needs nobody else",
                PROMPTS,
                "IF NEW.label = 'production' AND",
                "IF false AND",
            ),
            Fault(
                "an old approval releases another version",
                PROMPTS,
                "\n      AND proposal ->> 'version_id' = NEW.version_id::text",
                "",
            ),
            Fault(
                "an approval of last week counts for ever",
                PROMPTS,
                "AND status = 'approved' AND decided_at = now()",
                "AND status = 'approved'",
            ),
            Fault(
                "a request is decided in the name of somebody else",
                ASKING,
                "    AND decided_by = (SELECT control.current_person()) AND status IN ('approved', 'refused')",
                "    AND status IN ('approved', 'refused')",
            ),
        ],
    ),
    Feature(
        "comparisons",
        ("evaluations",),
        [
            Fault(
                "a comparison uses the prompt of another team",
                EVALUATIONS,
                "\n  AND prompt_version_id IN (SELECT id FROM control.prompt_versions"
                " WHERE team_id = (SELECT control.current_team()))",
                "",
            ),
            Fault(
                "a comparison asks the questions of another team",
                EVALUATIONS,
                "AND requested_by = (SELECT control.current_person())\n"
                "  AND dataset_id IN (SELECT id FROM control.datasets WHERE team_id = (SELECT control.current_team()))",
                "AND requested_by = (SELECT control.current_person())",
            ),
        ],
    ),
    Feature(
        "refunds",
        ("refunds",),
        [
            Fault(
                "the database pays a large refund without a person",
                REFUND_TABLES,
                "IF NEW.status = 'paid' AND NEW.decided_by IS NULL AND",
                "IF false AND",
            ),
            Fault(
                "the database pays more than anybody may approve",
                REFUND_TABLES,
                "IF rules.team_id IS NULL OR NEW.amount_micro_inr > rules.ceiling_micro_inr THEN",
                "IF rules.team_id IS NULL THEN",
            ),
            Fault(
                "a team sees the refunds of another",
                REFUND_ROWS,
                "CREATE POLICY app_sees_its_own ON demo.refunds FOR SELECT TO control_app\n"
                "  USING (team_id = (SELECT control.current_team()));",
                "CREATE POLICY app_sees_its_own ON demo.refunds FOR SELECT TO control_app\n  USING (true);",
            ),
            Fault(
                "a refund is decided in the name of somebody else",
                REFUND_ROWS,
                "WITH CHECK (status IN ('paid', 'refused') AND decided_by = (SELECT control.current_person()))",
                "WITH CHECK (status IN ('paid', 'refused'))",
            ),
            Fault(
                "a key for other things opens the chat of customers",
                REFUND_ROWS,
                "AND p_use = ANY (keys.uses) AND keys.revoked_at IS NULL",
                "AND keys.revoked_at IS NULL",
            ),
            Fault(
                "a revoked key still opens the chat",
                REFUND_ROWS,
                "AND p_use = ANY (keys.uses) AND keys.revoked_at IS NULL",
                "AND p_use = ANY (keys.uses)",
            ),
            Fault(
                "the key of a disabled application still opens the chat",
                REFUND_ROWS,
                "AND applications.disabled_at IS NULL AND owners.disabled_at IS NULL",
                "AND owners.disabled_at IS NULL",
            ),
            Fault(
                "an item is refunded again",
                REFUND_DESK,
                "if any(item.refund for item in items):",
                "if False:",
            ),
            Fault(
                "two refunds at once do not see each other",
                REFUND_DESK,
                "            await storage.wait_for_turn(connection, visitor.agent_id)\n"
                "            await storage.wait_for_turn(connection, visitor.customer_id)"
                "  # they may talk to another agent too\n",
                "",
            ),
            Fault(
                "what waits for a person does not count for the limit",
                REFUND_SUMS,
                "FROM demo.refunds WHERE status <> 'refused' AND",
                "FROM demo.refunds WHERE status = 'paid' AND",
            ),
            Fault(
                "the refunds of a customer do not add up",
                REFUND_SUMS,
                "    WHERE customer_id = :customer_id AND created_at > now() - interval '24 hours'\n"
                "  ), 0)::bigint AS customer_micro_inr",
                "    WHERE false\n  ), 0)::bigint AS customer_micro_inr",
            ),
            Fault(
                "phone numbers of customers are shown to the team",
                REFUND_DESK,
                'words = self._redactor.clean_text(tidy(str(arguments.get("words", ""))))[:LONGEST_WORDS]',
                'words = tidy(str(arguments.get("words", "")))[:LONGEST_WORDS]',
            ),
            Fault(
                "the pass of a customer never ends",
                PASSES,
                'if datetime.fromtimestamp(content["ends_at"], UTC) <= now:',
                "if False:",
            ),
            Fault(
                "one address visits for ever",
                CHAT,
                "if of_visitor >= MOST_VISITS or of_all >= MOST_VISITS_OF_ALL:",
                "if of_all >= MOST_VISITS_OF_ALL:",
            ),
            Fault(
                "all addresses together visit for ever",
                CHAT,
                "if of_visitor >= MOST_VISITS or of_all >= MOST_VISITS_OF_ALL:",
                "if of_visitor >= MOST_VISITS:",
            ),
            Fault(
                "a customer asks for ever",
                CHAT,
                "if await agents.count_questions(connection, customer_id) >= MOST_QUESTIONS:",
                "if False:",
            ),
            Fault(
                "the chat stays open when the team may not refund any more",
                CHAT,
                "if team_id is None or customer is None:",
                "if customer is None:",
            ),
        ],
        unit_tests=("services/agent_runtime/tests/unit",),
    ),
    Feature(
        name="numbers for assistants",
        tests=("platform_reports",),
        faults=[
            Fault(
                "a revoked report key still shows numbers",
                KEY_ROWS,
                "'reports' = ANY (uses) AND revoked_at IS NULL AND expires_at > now()",
                "'reports' = ANY (uses) AND expires_at > now()",
            ),
            Fault(
                "a report key shows numbers after its end",
                KEY_ROWS,
                "'reports' = ANY (uses) AND revoked_at IS NULL AND expires_at > now()",
                "'reports' = ANY (uses) AND revoked_at IS NULL",
            ),
            Fault(
                "any key of a person shows numbers",
                KEY_ROWS,
                "WHERE key_hash = :hash AND 'reports' = ANY (uses)",
                "WHERE key_hash = :hash AND owner_user_id IS NOT NULL",
            ),
            Fault(
                "a report key goes on when its owner lost the right to make one",
                REPORTS_WITH_KEY,
                "        access.check(Permission.REPORT_KEYS_CREATE)\n",
                "",
            ),
            Fault(
                "a report key goes on when its owner may not see the numbers any more",
                REPORTS_WITH_KEY,
                "        access.check(Permission.PLATFORM_USAGE_READ if is_platform else Permission.USAGE_READ)\n",
                "",
            ),
            Fault(
                "every service may read reports",
                REPORTS_WITH_KEY,
                'access.only("gateway")',
                'access.only("gateway", "agent_runtime")',
            ),
            Fault(
                "a report about one team shows all",
                REPORTS_OF,
                "    if not name:\n",
                "    if name or not name:\n",
            ),
            Fault(
                "yesterday counts today too",
                "repositories/reports.py",
                "{{time}} < :end AND usage.team_id",
                "{{time}} < :end + interval '1 day' AND usage.team_id",
            ),
            Fault(
                "somebody else gets the name of our own tool server",
                "repositories/tool_servers.py",
                "if name == OUR_OWN_SERVER:",
                "if False:",
            ),
        ],
    ),
    Feature(
        name="shadows and shares",
        tests=("route_reports", "console_routes", "access"),
        faults=[
            Fault(
                "copies count as traffic",
                "database/migrations/telemetry/sql_0008/1_shadows.sql",
                "FROM new_rows WHERE kind NOT IN ('tool', 'shadow')",
                "FROM new_rows WHERE kind <> 'tool'",
            ),
            Fault(
                "copies count as findings of guardrails",
                "database/migrations/telemetry/sql_0008/1_shadows.sql",
                "    WHERE new_rows.kind <> 'shadow'\n",
                "",
            ),
            Fault(
                "copies count as use of a model",
                "database/migrations/telemetry/sql_0008/1_shadows.sql",
                "FROM new_traces WHERE kind <> 'shadow'",
                "FROM new_traces",
            ),
            Fault(
                "copies are in the list of requests",
                "repositories/traces.py",
                " AND kind <> 'shadow'",
                "",
            ),
            Fault(
                "a route for all teams makes copies at their cost",
                "services/routes.py",
                '    if owner is None:\n        raise Invalid("Copies',
                '    if False:\n        raise Invalid("Copies',
            ),
            Fault(
                "a model gets copies of what it answers itself",
                "services/routes.py",
                "if model.id in {target.model_id for target in wish.targets}:",
                "if False:",
            ),
            Fault(
                "a model that the team has lost gets copies",
                "repositories/snapshot.py",
                "FROM usable JOIN got ON",
                "FROM usable LEFT JOIN got ON",
            ),
            Fault(
                "the report shows copies of other teams",
                "repositories/route_reports.py",
                "WHERE copies.team_id = :team_id AND copies",
                "WHERE copies",
            ),
            Fault(
                "the report shows requests of other teams",
                "repositories/route_reports.py",
                "WHERE traces.team_id = :team_id AND traces",
                "WHERE traces",
            ),
            Fault(
                "a model that failed is not in the report",
                "repositories/route_reports.py",
                "  AND firsts.attempt_no = 1 AND",
                "  AND",
            ),
            Fault(
                "the report counts requests that name their model",
                "repositories/route_reports.py",
                " AND traces.strategy <> 'direct'",
                "",
            ),
        ],
    ),
]
