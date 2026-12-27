# control_plane

Owns all settings: teams, people, keys, models, routes. It gives the gateways their settings, and the console its data.

## Files, in reading order

| File | Job |
|---|---|
| `src/control_plane/__main__.py` | Reads the settings and starts both apps |
| `src/control_plane/apps.py` | The public app and the internal one |
| `src/control_plane/settings.py` | What can be chosen at the start |
| `src/control_plane/api/service_access.py` | Which of our services is calling, and may it use this address? |
| `src/control_plane/api/settings_for_gateways.py` | `GET /internal/settings`: "is there something newer than what I have?" |
| `src/control_plane/services/gateway_settings.py` | Prepares the snapshot once after each change, however many gateways ask |
| `src/control_plane/repositories/snapshot.py` | **The SQL that decides what a gateway knows**, and what is left out |
| `src/control_plane/services/announcer.py` | **Tells the gateways within a second that settings have changed** |
| `src/control_plane/repositories/settings_in_redis.py`, `domain/sealing.py` | The copy in Redis, encrypted so that nobody can read or change it |
| `src/control_plane/catalog/real.toml` | **The providers, models, prices and routes of a new installation**, each price with its source. `test.toml` holds the pretend ones |
| `src/control_plane/domain/catalog.py`, `services/catalog.py`, `repositories/catalog.py` | Read these files, turn dollars into rupees, and add what does not exist yet |
| `src/control_plane/domain/keys.py`, `services/keys.py`, `services/teams.py`, `repositories/teams.py` | How a key is made; creating teams, giving and revoking keys |
| `src/control_plane/domain/permissions.py`, `domain/access.py`, `domain/problems.py` | **May this person do this in this team?** The names of all permissions, the one place that decides, and the reasons for a refusal |
| `src/control_plane/api/person_access.py`, `repositories/people.py` | **The door of the console's API.** Every address names here what it needs. Opens the transaction in which the database knows who is asking |
| `src/control_plane/services/login.py`, `domain/login_token.py` | Who is asking? Reads the login token, and keeps the public keys that check it |
| `src/control_plane/clients/login_service.py` | What we ask Supabase Auth: its keys, new accounts, new passwords |
| `src/control_plane/services/accounts.py`, `domain/people.py`, `api/me.py`, `api/accounts.py` | The first admin, accounts with a temporary password, disabled ones |
| `src/control_plane/services/visit.py` | One request of a signed-in person: who, with which rights, in which transaction, and into which audit log |
| `src/control_plane/api/team_access.py`, `api/teams.py`, `api/members.py`, `api/keys.py`, `api/policies.py`, `api/routes.py` | **The addresses of one team**, each with its rule. The work is in `services/` under the same names, the SQL in `repositories/` |
| `src/control_plane/domain/route_rules.py` | What a route may say about one of its models. The same shape is the form, what is stored, and what the gateways get |
| `src/control_plane/api/limits.py`, `services/limits.py`, `repositories/limits.py`, `domain/limits.py` | Limits for persons, applications, models and teams ([decision](../../../docs/decisions/0052-limits-and-alerts-v1.md)) |
| `src/control_plane/api/tool_rules.py`, `services/tool_rules.py`, `repositories/tool_rules.py`, `domain/tool_rules.py` | Calls of tools that wait for a person ([decision](../../../docs/decisions/0056-approval-of-calls-v1.md)) |
| `src/control_plane/api/knowledge.py`, `services/knowledge.py`, `repositories/knowledge.py`, `domain/knowledge.py` | Documents and their versions ([decision](../../../docs/decisions/0057-knowledge-for-the-company-v1.md)). The [agent runtime](../agent_runtime/README.md) reads them and searches |
| `src/control_plane/api/agents.py`, `services/agents.py`, `repositories/agents.py`, `api/skills.py`, `services/skills.py`, `repositories/skills.py` | **Agents**: who they are, their versions and timetables, and skills ([decision](../../../docs/decisions/0059-agents-are-applications-v1.md)). The [agent runtime](../agent_runtime/README.md) runs them |
| `src/control_plane/services/agent_runs.py`, `repositories/agent_runs.py` | Conversations with agents: ask, read, stop |
| `src/control_plane/api/refunds.py`, `services/refunds.py`, `repositories/refunds.py`, `domain/refunds.py` | Refunds that wait for a person, and the limits of a team ([decision](../../../docs/decisions/0067-refunds-for-customers-v1.md)) |
| `src/control_plane/support_chat/` | Prepares the team, the refund policy and the agent of the support chat. `instructions.md` is what the agent is told |
| `src/control_plane/api/prompts.py`, `services/prompts.py`, `repositories/prompts.py`, `domain/prompts.py` | Saved prompts, their versions and labels, and what goes into production ([decision](../../../docs/decisions/0065-saved-prompts-v1.md)) |
| `src/control_plane/api/evaluations.py`, `services/evaluations.py`, `repositories/evaluations.py`, `domain/evaluations.py` | Data sets and comparisons ([decision](../../../docs/decisions/0066-evaluations-v1.md)). The [eval runner](../eval_runner/README.md) asks the questions |
| `src/control_plane/services/alerts.py`, `repositories/alerts.py`, `repositories/alerts_in_redis.py`, `clients/channels.py` | **Alerts**: takes them out of Redis, writes them down, and sends them to the channels of the team |
| `src/control_plane/domain/passes.py`, `api/passes.py` | **A pass**: with it somebody in the console asks the gateway for five minutes, without an API key |
| `src/control_plane/api/change_requests.py`, `services/change_requests.py` | **What nobody may do alone.** Somebody asks for a bigger cap, a provider account or access, and somebody else decides |
| `src/control_plane/api/provider_accounts.py`, `services/provider_accounts.py`, `repositories/provider_accounts.py`, `domain/provider_accounts.py` | **Provider accounts**: an address, a key and models. Add one, ask a second person to approve it, look after it |
| `src/control_plane/catalog/known.toml`, `domain/known_providers.py` | The providers that the console knows, with addresses, models and prices to start from |
| `src/control_plane/domain/addresses.py`, `clients/names.py` | Where the server of an account may be. The gateway has the same rule in `internal/providers/addresses.go` |
| `src/control_plane/api/audit_log.py`, `repositories/audit_log.py`, `services/audit_watch.py` | Read the audit log, check its chain, and write its newest hash into the service log each hour |
| `src/control_plane/api/reports.py`, `services/reports.py`, `domain/reports.py`, `repositories/reports.py` | **The Overview page**: requests, waiting times, errors and money for an hour, a day, a week or a month |
| `src/control_plane/api/numbers.py`, `services/numbers.py`, `domain/numbers.py`, `repositories/numbers.py` | Who uses what and what it costs, tables to download, and access that nobody uses |
| `src/control_plane/api/key_rules.py`, `services/key_rules.py`, `repositories/key_rules.py` | What the company asks of new keys |
| `src/control_plane/domain/networks.py` | Reads networks as people write them |
| `src/control_plane/settings_file/` | All settings of a team as one file: `document.py` what stands in it, `parts.py` one class for each kind of setting, `service.py` check and apply |
| `src/control_plane/api/health.py`, `services/health.py` | How the other parts of the platform are, for the Platform team |
| `src/control_plane/api/kept.py`, `services/kept.py`, `repositories/kept.py` | How long texts are kept, who may read them, and deleting them earlier |
| `src/control_plane/api/opinions.py`, `repositories/opinions.py` | Whether people found an answer good |
| `src/control_plane/repositories/traces.py` | The list of requests with its filters, one request with every attempt, and its text |
| `src/control_plane/api/platform_teams.py`, `api/platform_shared.py` | The addresses of the Platform team: all teams and their caps, roles and routes for all teams |
| `src/control_plane/api/problems.py` | Turns a refusal into an answer with a sentence for people and a word for programs |
| `src/control_plane/domain/eval_team.py`, `services/eval_teams.py`, `repositories/eval_teams.py`, `api/eval_hook.py` | The evaluators' test hook: a team without a login, and the limits that fence it in |
| `src/control_plane/domain/usage_report.py`, `services/usage_report.py`, `repositories/usage_report.py` | Who used, spent and waited how much. Money from the ledger, times and errors from the traces |
| `src/control_plane/operate.py` | Teams, keys and the report from the terminal, until the console can do it |
| `src/control_plane/repositories/audit.py` | Adds to the audit log, in the same transaction as the change |
| [`src/control_plane/database/`](src/control_plane/database/README.md) | The tables, the rules that keep teams apart, and the database users |

The code is in layers: `api` (HTTP) → `services` (one piece of work each) → `domain` (rules without any database). `repositories` holds the SQL. Each layer calls only to the right, as the
[architecture](../../../docs/architecture-v7.md#python-and-console-structure) describes.

## Two ports

| Port | For | Addresses |
|---|---|---|
| 8000 | The console | `/health`, and everything under `/api`, each address with its own rule |
| 8001 | Our own services and monitoring. **Never published** ([why](../../../docs/decisions/0028-test-hooks-v1.md)) | `/health`, `/ready`, `/metrics`, `/internal/settings` and `/internal/eval/team` (only the gateway) |

`/health` says that the process runs. `/ready` says that it can do its work: each of its three database users can log in and finds
the tables.

## A team and its key

```
docker compose exec control-plane python -m control_plane.operate create-team support "Customer support"
docker compose exec control-plane python -m control_plane.operate create-key support --application support-chat
docker compose exec control-plane python -m control_plane.operate revoke-key support tmt_Zk3v
docker compose exec control-plane python -m control_plane.operate report --from 2026-12-01
docker compose exec control-plane python -m control_plane.operate prepare-support
```

A key is printed once and stored only as a hash. A revoked key never works again. The last command prepares the support chat; it can run again and changes only what is different.

## Settings

| Variable | Default |
|---|---|
| `CONTROL_PLANE_HOST` | `127.0.0.1`, which only this computer can reach |
| `CONTROL_PLANE_PORT`, `CONTROL_PLANE_INTERNAL_PORT` | `8000`, `8001` |
| `CONTROL_PLANE_LOG_LEVEL` | `INFO` |
| `CONTROL_PLANE_DATABASE_HOST`, `_PORT`, `_NAME` | The database of `compose.yaml`: `127.0.0.1`, `5433`, `tomato` |
| `CONTROL_PLANE_TELEMETRY_DATABASE_HOST`, `_PORT`, `_NAME` | The database with the traces: `127.0.0.1`, `5433`, `tomato_telemetry`. If it is away, only reports are missing |
| `CONTROL_APP_DB_PASSWORD`, `CONTROL_PLATFORM_DB_PASSWORD`, `CONTROL_SNAPSHOT_DB_PASSWORD` | None. They must be set |
| `TOMATO_GATEWAY_TOKEN` | None. It must be set, and the gateway needs the same one |
| `TOMATO_ENCRYPTION_KEY` | None. It must be set, 32 bytes in base64, and the gateway needs the same one. Two with a comma: the first encrypts |
| `TOMATO_PASS_SIGNING_KEY` | Empty: no playground. 32 bytes in base64. Two with a comma: the first signs. Gateways get only the public halves |
| `TOMATO_ALLOW_PRIVATE_URLS` | `0`. With `1`, custom models may be on this computer and in its network. Development only |
| `REDIS_LIMITS_URL` | The Redis of `compose.yaml`: `redis://127.0.0.1:6380/0` |
| `SUPABASE_URL`, `SUPABASE_SECRET_KEY` | Empty: nobody can sign in, and everything else works. The secret key can manage every account, so only this service has it |
| `TOMATO_SUPPORT_KEY` | Empty: no support chat. The key with which its page asks the agent runtime |
| `TOMATO_FIRST_ADMIN_EMAIL` | Empty. Whoever signs in with this address becomes the first admin, while there is none |
| `TOMATO_VISITOR_EMAILS` | Empty. The accounts behind the two buttons for visitors, with a comma between them. Nobody can change their password from the console |
| `TOMATO_EVAL_HOOKS`, `TOMATO_EVAL_ROUTE` | `0`: no test hook. The shared route of its teams: `default`. The gateway needs the same two |
| `CONTROL_PLANE_EVAL_TEAMS_PER_MINUTE`, `_PER_DAY`, `_PER_DAY_IN_TOTAL` | `60` and `300` from one address, `1000` in total |
| `CONTROL_PLANE_EVAL_DEFAULT_RPM`, `CONTROL_PLANE_EVAL_DEFAULT_BUDGET_INR` | `600`, `100`: what a test team gets if its creator asked for nothing |
