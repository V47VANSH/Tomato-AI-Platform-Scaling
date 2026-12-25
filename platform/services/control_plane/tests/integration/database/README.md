# Database tests

They need Docker. Each run starts its own empty Postgres in memory, and a Redis for the few tests that need one, of the versions in `compose.yaml`, and removes them at the end. Your local data is
not touched.

**What the database refuses by itself**

| File | Proves that |
|---|---|
| `test_team_isolation.py` | A team sees and changes only its own, even when our code forgets to filter |
| `test_rights.py` | A team keeps an admin, a revoked key stays revoked, and nobody changes the default roles |
| `test_default_roles.py` | The default roles say what [the decision](../../../../../../docs/decisions/0015-roles-and-permissions-v2.md) says |
| `test_audit_log.py` | The audit log can only grow, and every later change shows |
| `test_settings_version.py` | Every change to a setting gives a new version, and a team cannot pass its cap |
| `test_usage_ledger.py` | Every usage record counts exactly once, and nobody can change what is written |
| `test_traces.py` | A trace is added once, kept for a while, counted in ranges, and read only by whoever may |
| `test_migrations.py` | Migrations run forwards and backwards, and the users have no special powers |

**What holds for every address of the console**

| File | Proves that |
|---|---|
| `test_person_access.py` | The door lets the right people in, with the rights of their role, and what they changed is saved or refused |
| `test_who_may_do_what.py` | Every address opens for the roles in [who-may-do-what.md](who-may-do-what.md), and for nobody else |
| `test_every_change_is_recorded.py` | Every address that changes something leaves its line in the audit log |
| `test_every_address.py` | The Platform team sees of a team exactly what the team sees, and nothing of another one |

**The pages of the console**

| File | Proves that |
|---|---|
| `test_accounts.py` | The first admin gets in, new accounts choose their own password, and a disabled one opens nothing |
| `test_members_and_roles.py` | Nobody gives or takes more rights than they have |
| `test_console_keys.py` | A new key is shown once, and nobody makes a key that may do more than they may |
| `test_console_passes.py` | Only who may use models here gets a pass for the playground |
| `test_policies.py` | Budgets and guardrails reach the gateway as they were set |
| `test_guardrails.py` | Groups and policies: who may make them, for whom they count, and what other teams see of them |
| `test_limits.py` | Limits: who may draw them and for whom, what was used, and that an alert reaches the chat room once |
| `test_tool_servers.py`, `test_tool_sign_ins.py` | Tool servers: who adds, approves and sees them, and signing in there |
| `test_knowledge.py` | Documents from the upload to the answer of a search. Here the agent runtime works on the same database, with its own user |
| `test_tool_approvals.py`, `calls.py` | Calls of tools that wait: who sees them and decides, and that an approval counts once |
| `test_findings.py` | What the guardrails found is counted once, false alarms can be marked, and a check asks only who was approved |
| `test_console_routes.py` | A route that would not work is refused, and routes of others cannot be used |
| `test_platform_teams.py` | The Platform team runs teams, caps, shared roles and routes, and models |
| `test_change_requests.py`, `test_provider_accounts.py` | A bigger cap and a provider account need a second person, whoever the first one is, and what was approved stays |
| `test_audit_pages.py` | The log can be read page by page, and a changed or lost entry is found |
| `test_report_pages.py`, `test_report_speed.py` | The numbers are right, and with a month of data for 40 teams still quick |

**What the gateway is told, and the commands**

| File | Proves that |
|---|---|
| `test_snapshot.py` | A gateway is told exactly what it may use: no revoked key, no disabled team, nothing half finished |
| `test_announcing.py` | A change reaches Redis: the message, and a sealed copy in which a revoked key is missing |
| `test_catalog.py` | A new installation gets its models once, and what an admin changed stays |
| `test_operate.py` | An operator can create a team and a key and revoke it, and the audit log knows |
| `test_usage_report.py` | The report in the terminal says what is in both databases |
| `test_eval_hook.py` | The test hook creates what was asked for, and its limits hold, also when all come at once |
| `test_connection.py` | `/ready` says yes only when the service can log in and finds its tables |
| `test_commands.py` | The two real commands work, each in its own process, and never print a password |

Helpers: `throwaway_server.py` (the server), `teams.py` (teams to test with), `console.py` (the API, people, and the pretend login service) and `conftest.py` (what all tests share).

A test logs in as the real database user of a service, because an administrator is not bound by any of the rules.
