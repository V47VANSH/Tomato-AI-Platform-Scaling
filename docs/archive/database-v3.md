# Database design

**Version:** 3

Two Postgres 17 databases: `tomato` for everything the business depends on, and `tomato_telemetry` for traces
([why](../decisions/0023-separate-telemetry-database-v1.md)). They are divided into eight schemas, and pgvector is used in the first. A schema has exactly one service that
changes its structure, so ownership is never in doubt.

| Schema | Holds | Written by | Read by |
|---|---|---|---|
| `control` | Users, roles, teams, keys, models, routes, prompts, evals, MCP registry, agent definitions | control plane, eval runner (its own runs) | control plane, eval runner |
| `audit` | Who changed or approved what | control plane, agent runtime; both only through one function that adds a row | control plane |
| `billing` | Usage ledger, hourly spend, invoice checks | ingester; control plane for invoices | control plane |
| `telemetry` (own database) | Traces, summaries, feedback | ingester | control plane |
| `cache` | Cached answers and their vectors | gateway | gateway, control plane (counts only) |
| `knowledge` | Documents, passages and their vectors | agent runtime | agent runtime, control plane |
| `agents` | Agent runs and their steps | agent runtime | agent runtime, control plane |
| `demo` | Invented customers, orders and refunds | agent runtime | agent runtime |

The gateway never reads `control`. It receives settings as a snapshot from the control plane, so tables can change without
touching the hot path. All migrations live in the control plane and run with Alembic, as one ordered history per database.

## Conventions

- Every row that belongs to a team is protected by the database itself. See [keeping teams apart](#keeping-teams-apart).
- Migrations are safe while old and new versions run together: add first, switch, remove in a later release.
- Encrypted columns store which key encrypted them, so keys can be changed without downtime.
- Primary keys are UUIDv7: unique without coordination and ordered by time. Join tables use the pair of ids.
- Times are `timestamptz` in UTC. The console shows them in India time.
- Money is `bigint` micro-rupees, named `*_micro_inr`. No floating-point money anywhere.
- Fixed choices are `text` with a `CHECK`, which is easier to change than a Postgres enum.
- Records with history are disabled or superseded, not deleted.

## Keeping teams apart

The application filters by team. The database checks again with row-level security, so a forgotten filter returns nothing.

**The rule**

- Every table that belongs to a team has `team_id`, and row-level security is on. Child tables such as `prompt_versions` repeat `team_id`, even where the lists
  below leave it out. Their foreign key includes it, so a child cannot point to another team's parent.
- A service sets the team at the start of each transaction, and only for that transaction, so a reused connection never keeps the last team.
- The team comes from the checked key, pass or membership, never from what the caller wrote.
- **If no team is set, no row matches.** Reading returns nothing and writing fails.
- Rows shared by all teams, such as default roles and shared routes, have no team. Every team can read them; only the Platform team's code can change them.
- `users` has no team either. A person can be read by themselves and by the teams they belong to.
- `demo` is not divided by team. It is divided by customer ([ADR 0018](../decisions/0018-agents-and-approvals-v1.md)).

**The database users**

| User | Used by | Can reach |
|---|---|---|
| `migrator` | Releases only | Owns the tables. No running service knows its password |
| `control_app` | Control plane, for a team's own pages | One team at a time. A signed-in person can also read their own memberships, to choose a team |
| `control_platform` | Control plane, after checking a Platform role | All teams' settings, spend, traces and audit entries. Can change teams, caps, memberships and shared settings. **Has no right to the tables with message text or documents** |
| `control_snapshot` | Control plane, to prepare the gateway's settings and to find an unknown key | All teams, read only, `control` only |
| `gateway` | Gateway | `cache` only, one team at a time |
| `ingester` | Ingester | `billing` and `telemetry`, all teams, because one batch holds many teams. It has no right to any table and only calls a few functions, such as the one that adds usage ([ADR 0038](../decisions/0038-records-enter-through-functions-v1.md)). It accepts no calls from outside |
| `eval_runner` | Eval runner | Prompts, data sets and its own runs, one team at a time |
| `agent_runtime` | Agent runtime | `knowledge`, `agents` and `demo`. The first two one team at a time |

No service user owns a table, is an administrator or may skip row-level security.

**Work that covers many teams**

- **Taking a job:** a small database function hands a worker the next job's id and team, and nothing else. The worker then sets that team.
- **Creating and dropping partitions:** one function that does only that. Services have no rights on a partition directly, because the rules of the main table would not
  apply there.
- **Finding a person:** `find_person` tells a team the id for an email address, and nothing else.
- **Keeping an admin:** `check_an_admin_stays` refuses to leave a team without one, also when two admins remove each other at the same moment.
- Such functions, and the one for the audit log, belong to a user that nobody can log in as, with a fixed search path. Views run with the rights of the person asking.

**What this does not stop:** a service that has itself been taken over could set another team. The separate users limit how far that reaches.

## `control`: teams and access

```mermaid
erDiagram
  users ||--o{ team_members : "has one role in"
  roles ||--o{ team_members : gives
  roles ||--o{ api_keys : gives
  roles ||--o{ role_permissions : contains
  teams ||--o{ team_members : has
  teams ||--o{ applications : has
  applications ||--o{ api_keys : "has, one for each environment"
  teams ||--o{ budgets : has
  teams ||--|| guardrail_policies : has
  teams ||--|| cache_policies : has
  teams }o--|| routes : "default route"
```

| Table | Columns | Notes |
|---|---|---|
| `teams` | `id`, `slug` unique, `name`, `default_route_id`, `status`, `is_platform`, `is_eval`, `release_needs_approval`, `created_at` | Exactly one row has `is_platform`. `is_eval` marks teams made by the test hook, so they can be filtered out of reports |
| `users` | `id`, `email` unique, `display_name`, `must_change_password`, `sessions_end_before`, `kept_session`, `disabled_at`, `created_at` | `id` is the Supabase user id. No password is stored here. `must_change_password`: an admin gave out a temporary one, and the account can do nothing else until it is changed. A new password ends all sessions that began before it, except the one in which it was chosen |
| `ended_sessions` | `session_id`, `user_id`, `ends_at` | Who signed out. A row goes when its token would have ended anyway |
| `roles` | `id`, `team_id` null for every team, `name`, `is_default`, `created_by`, `created_at` | Viewer, Developer, Manager and Admin are created by the first migration. Name unique per team |
| `role_permissions` | `role_id`, `permission` | Permission names are defined in code. Those starting with `platform.` are refused outside the Platform team |
| `team_members` | `team_id`, `user_id`, `role_id`, `created_at` | Primary key is team and user, so one role per person per team. No row means no access |
| `applications` | `id`, `team_id`, `name`, `description`, `owner_user_id`, `is_limited`, `disabled_at`, `created_by`, `created_at` | Name unique per team. Somebody answers for it. `is_limited`: it gets only what its team chose for it by name. Disabled: none of its keys works |
| `api_keys` | `id`, `team_id`, `role_id`, `application_id`, `owner_user_id`, `name`, `prefix`, `key_hash` unique, `uses` text[] (`models`, `tools`, `agents`, `customer_passes`, `reports`), `rpm_limit`, `owner_kind` (`application`, `person`, `agent`, `service`), `application`, `environment` (`development`, `staging`, `production`), `expires_at`, `revoked_at`, `created_at` | Only the hash is stored. A person's key has no `role_id`: it follows that person's current role, and must have an expiry. `uses` limits where a key works, whatever the role allows; `reports` cannot be combined with another use. `prefix` lets people recognise a key. A revoked key can never be changed again |
| `budgets` | `id`, `team_id`, `period` (`day`, `month`, `total`), `limit_micro_inr`, `limit_tokens`, `ceiling_micro_inr`, `created_at` | At least one limit is set. The ceiling is the team's cap: set by a platform admin, raised only through an approved change request. Unique per team and period |
| `guardrail_policies` | `team_id` PK, `pii_mode` (`redact`, `block`), `blocked_topics` jsonb, `schema_repair` | PII protection has no "off" |
| `cache_policies` | `team_id` PK, `enabled`, `similarity_threshold`, `ttl_seconds` | Off by default, except for teams made by the test hook. Threshold limited to 0.80 to 1.00 |

## `control`: access

Who may use what, for every kind of thing in the same three tables ([ADR 0041](../decisions/0041-one-way-to-give-access-v2.md)).

```mermaid
erDiagram
  teams ||--o{ things : owns
  things ||--o{ things : "is the box of"
  things ||--o{ grants : "is given by"
  things ||--o{ kept_things : "is kept in a team by"
```

| Table | Columns | Notes |
|---|---|---|
| `things` | `id`, `kind`, `team_id`, `box_id`, `is_approved`, `is_test`, `is_listed` | One row for each provider account, model, route and whatever follows, with the same id. Triggers on their tables write it, so it cannot be forgotten. `box_id`: the account of a model. Not approved: only its own team can use it, whatever the grants say. `is_listed`: others may see that it exists, and ask for it |
| `grants` | `id`, `thing_id`, `given_in_team_id`, `may` (`use`, `manage`, `approve`), `to_kind` (`everyone`, `team`, `role`, `person`, `application`, `agent`), `to_team_id`, `to_id`, `given_by`, `ends_at`, `created_at` | A grant from the owner's team opens a thing. A grant from any other team only chooses, among its own people, who gets a thing that this team keeps for some |
| `kept_things` | `team_id`, `thing_id` | In this team the thing is only for those whom the team has chosen. Without a row, everyone in the team has what the team has |

`usable_things(team, role, person, application, agent)` returns what this caller may use, and until when. It is the only place with the rule. `things_of_team(team)` says what the team as a whole has got; a
route can only hold models from that list.

## `control`: models and routes

```mermaid
erDiagram
  providers ||--o{ models : offers
  models ||--o{ model_prices : "priced over time"
  routes ||--o{ route_targets : contains
  models ||--o{ route_targets : "used in"
```

| Table | Columns | Notes |
|---|---|---|
| `providers` | `id`, `name` unique, `kind`, `base_url`, `credential_env`, `credential_ciphertext`, `is_custom`, `is_test`, `enabled`, `prepared_by`, `approved_by`, `is_approved` | `name` is what the chaos header accepts. A credential comes from the environment or is encrypted here, never both. A `CHECK` refuses the same person for `prepared_by` and `approved_by` |
| `models` | `id`, `provider_id`, `alias` unique, `upstream_name`, `supports_tools`, `supports_json_schema`, `context_window`, `quality_score`, `enabled` | `alias` is what callers send |
| `model_prices` | `id`, `model_id`, `input_micro_inr_per_mtok`, `output_micro_inr_per_mtok`, `usd_inr_rate`, `source_url`, `effective_from` | Never updated. A new price is a new row, so old costs stay explainable |
| `routes` | `id`, `team_id` null for shared, `name`, `strategy`, `is_personal`, `shadow_model_id`, `shadow_percent` | Name unique per team. Personal routes are never cached |
| `route_targets` | `route_id`, `model_id`, `position`, `weight` | Position is the tie-breaker and fallback order |

Free-tier models are priced at their published paid price. At ₹0 no budget could ever be reached and the spend report
would be empty.

## `control`: prompts and evals

```mermaid
erDiagram
  prompts ||--o{ prompt_versions : has
  prompts ||--o{ prompt_labels : has
  prompt_versions ||--o{ prompt_labels : "pointed to by"
  datasets ||--o{ dataset_items : contains
  datasets ||--o{ eval_runs : "used by"
  eval_runs ||--o{ eval_variants : compares
  eval_variants ||--o{ eval_results : produces
  dataset_items ||--o{ eval_results : "scored in"
  prompt_versions ||--o{ eval_variants : tested
```

| Table | Columns | Notes |
|---|---|---|
| `prompts` | `id`, `team_id`, `name`, `description` | |
| `prompt_versions` | `id`, `prompt_id`, `version`, `messages` jsonb, `variables` jsonb, `params` jsonb, `output_schema` jsonb, `created_at` | Never updated. Version is unique per prompt |
| `prompt_labels` | `prompt_id`, `label`, `version_id`, `updated_at` | Promotion updates this one row. History is in `audit_log` |
| `datasets` | `id`, `team_id`, `name` | |
| `dataset_items` | `id`, `dataset_id`, `variables` jsonb, `expected` jsonb, `scorer` (`exact`, `json_fields`, `judge`) | |
| `eval_runs` | `id`, `dataset_id`, `status`, `requested_by`, `lease_until`, `created_at`, `finished_at` | Also the job queue: a worker takes a row with `FOR UPDATE SKIP LOCKED`; an expired lease means it crashed |
| `eval_variants` | `id`, `run_id`, `prompt_version_id`, `model_id` | One cell of the comparison |
| `eval_results` | `id`, `variant_id`, `item_id`, `output`, `score`, `latency_ms`, `cost_micro_inr`, `request_id`, `error` | Unique per variant and item, so a restarted run does not repeat work |

## `control`: MCP and administration

| Table | Columns | Notes |
|---|---|---|
| `mcp_servers` | `id`, `slug` unique, `name`, `kind` (`remote`, `openapi`, `virtual`), `url`, `openapi_document` jsonb, `auth_kind`, `credential_ciphertext`, `enabled`, `last_seen_at` | A virtual server has no URL |
| `mcp_tools` | `id`, `server_id`, `name`, `description`, `description_override`, `input_schema` jsonb, `access` (`read`, `write`, `destructive`, `unknown`), `definition_hash`, `enabled` | Refreshed from the server. New or changed tools are disabled until reviewed |
| `virtual_mcp_tools` | `virtual_server_id`, `tool_id`, `exposed_name` | The chosen tools |
| `change_requests` | `id`, `team_id`, `decided_in_team_id`, `kind` (`budget_cap`, `endpoint`, `access`, `tool`, `release`), `subject`, `proposal` jsonb, `note`, `requested_by`, `status`, `decided_by`, `decided_at`, `reason`, `created_at` | A `CHECK` refuses `decided_by` equal to `requested_by`, except for releases in teams that turned approval off. Only one can wait for the same `subject`. The kind inside the proposal is the kind beside it. `decided_in_team_id`: the Platform team, or for access whoever owns the thing. `tool` and `release` come with tools and prompts |
| `value_assumptions` | `team_id`, `human_cost_per_case_micro_inr`, `source`, `effective_from`, `entered_by` | The human figure behind "value" reports, with where it came from |
| `settings_version` | `only_row`, `version`, `changed_by` | A single row. Every change to any setting gives it a new random version, so the gateway can tell whether it is current ([ADR 0031](../decisions/0031-one-settings-version-v1.md)) |

## `audit`

| Table | Columns | Notes |
|---|---|---|
| `audit_log` | `id`, `team_id` null for platform-wide actions, `written_by`, `actor_kind`, `actor_id`, `on_behalf_of`, `request_id`, `action`, `entity`, `entity_id`, `before` jsonb, `after` jsonb, `outcome`, `source_ip`, `previous_hash`, `row_hash`, `created_at` | One chain of hashes per team, and one for platform-wide actions. Secrets and personal data are removed first |
| `allowed_actions` | `service`, `kind` | Which kinds of action each database user may record, such as `key` for `key.created` |

No service can write to these tables directly. They call one function, `append`, inside the transaction that makes the change. The function
fills in the time, the hashes and `written_by`, which is the database user that called, so a service cannot sign as another. It also refuses
actions that are not on that service's list, and a team other than the one the transaction has set ([ADR 0026](../decisions/0026-logging-and-tracking-v1.md)).

## `control`: agent definitions

| Table | Columns | Notes |
|---|---|---|
| `agents` | `id`, `team_id`, `slug`, `name`, `live_version_id`, `api_key_id`, `key_ciphertext`, `enabled` | Slug unique per team. The slug is in the agent's API address |
| `agent_versions` | `id`, `agent_id`, `version`, `prompt_version_id`, `model_or_route`, `params` jsonb, `max_steps`, `max_seconds`, `max_cost_micro_inr`, `created_by`, `created_at` | Never updated. Going back means making an older version live |
| `agent_tools` | `agent_version_id`, `tool_id`, `approval` (`never`, `always`) | The agent must also have access to the tool |
| `agent_knowledge_bases` | `agent_version_id`, `knowledge_base_id` | The same |

## `knowledge`

| Table | Columns | Notes |
|---|---|---|
| `knowledge_bases` | `id`, `team_id`, `name`, `description`, `created_at` | |
| `documents` | `id`, `knowledge_base_id`, `team_id`, `title`, `content`, `content_hash`, `status`, `error`, `lease_until`, `uploaded_by`, `created_at` | Also the indexing queue. The same content cannot be added twice to one knowledge base |
| `passages` | `id`, `document_id`, `knowledge_base_id`, `team_id`, `position`, `heading`, `text`, `embedding vector(384)`, `embedding_model`, `search_text` tsvector | `team_id` is repeated here so that every search filters on it directly |

## `agents`

| Table | Columns | Notes |
|---|---|---|
| `runs` | `id`, `agent_version_id`, `team_id`, `user_id`, `customer_id`, `session_id`, `status`, `cost_micro_inr`, `started_at`, `finished_at` | One conversation turn |
| `steps` | `run_id`, `step_no`, `kind` (`model`, `tool`, `knowledge`), `request_id`, `tool_name`, `arguments_redacted`, `result_redacted`, `latency_ms`, `error` | `request_id` links a model step to its gateway trace |
| `case_outcomes` | `session_id` PK, `team_id`, `agent_id`, `outcome` (`resolved`, `handed_over`, `abandoned`), `reopened_at`, `satisfaction`, `audit_result`, `closed_at` | "Resolved" is final only after 7 days without a repeat contact |
| `approvals` | `id`, `run_id`, `step_no`, `tool_name`, `arguments_hash`, `arguments_redacted`, `status`, `expires_at`, `requested_by`, `decided_by`, `decided_at` | Valid for one call with the same arguments. `requested_by` is the employee using the agent, who cannot decide; it is null when a customer asked |

## `billing`

| Table | Columns | Notes |
|---|---|---|
| `usage_ledger` | `request_id`, `team_id`, `api_key_id`, `model_id`, `price_id`, `input_tokens`, `output_tokens`, `cost_micro_inr`, `is_estimated`, `occurred_at` | The accounting truth. Partitioned by month. The key is `request_id` with `occurred_at`, which the event fixes, so a repeated delivery is harmless |
| `usage_hour` | `hour`, `team_id`, `model_id`, `requests`, token counts, `cost_micro_inr` | Summary for spend reports |
| `provider_invoices` | `id`, `provider_id`, `month`, `invoiced_micro_inr`, `ledger_micro_inr`, `checked_at` | Monthly comparison with what the provider charged |

## `telemetry` (separate database)

| Table | Columns | Notes |
|---|---|---|
| `traces` | `request_id`, `session_id`, `parent_request_id`, `team_id`, `api_key_id`, `actor_kind`, `actor_id`, `on_behalf_of`, `agent_id`, `application`, `environment`, `kind` (`live`, `shadow`, `eval`), `route`, `strategy`, `requested_model`, `served_provider`, `served_model`, `prompt_version_id`, `status_code`, `error_code`, `is_stream`, `cache_result`, `fallback_count`, `guardrail_actions` jsonb, token counts, `cost_micro_inr`, `overhead_ms`, `first_token_ms`, `total_ms`, `started_at` | Partitioned by day, kept 90 days. Indexes: `(team_id, started_at)`, `(session_id)`, `(request_id)` |
| `trace_bodies` | `request_id`, `team_id`, `request_redacted` jsonb, `response_redacted` jsonb, `started_at` | Partitioned by day, kept 7 days. A text that was cut says so itself, with `is_cut` in its JSON |
| `traffic_minute` | `minute`, `team_id`, `route`, `served_model`, `requests`, `errors`, `cache_hits`, `fallbacks`, `latency_counts` bigint[] | Summary of the last hour, kept 7 days |
| `traffic_hour` | the same, with `hour` in the time of India | Summary for a day, a week or a month. It stays |
| `trace_attempts` | `request_id`, `started_at`, `attempt_no`, `team_id`, `provider`, `model`, `outcome`, `status_code`, `breaker_state`, `is_chaos`, `latency_ms` | Every provider tried, which is how a fallback is shown |
| `feedback` | `request_id` PK, `score`, `comment`, `created_at` | Online quality for A/B tests |

Usage and traces are separate because they need different guarantees. A trace may be dropped under extreme load. A usage
record may not, so it is written to Redis in the same script that settles the budget.

The dashboard reads the summaries. Traffic comes from `traffic_minute`, money always from the ledger or `usage_hour`. See
[ADR 0021](../decisions/0021-telemetry-at-scale-v1.md).

## `cache`

| Table | Columns | Notes |
|---|---|---|
| `entries` | `id`, `team_id`, `fingerprint`, `question_hash`, `question_redacted`, `embedding vector(384)`, `guard_tokens` text[], `response` jsonb, `served_model`, `expires_at`, `last_hit_at`, `created_at` | Index: `(team_id, fingerprint, expires_at)`. At most 5,000 live entries per team and fingerprint; a job removes expired ones |

There is deliberately no approximate vector index. The team and fingerprint must match exactly first, which leaves a small
set, and comparing all of it is quick and never misses. An approximate index applies the filter late and can lose matches.

## `demo`

| Table | Columns |
|---|---|
| `customers` | `id`, `name`, `phone`, `email`, `refunds_last_90_days` |
| `orders` | `id`, `customer_id`, `restaurant`, `status`, `total_micro_inr`, `ordered_at`, `delivered_at` |
| `order_items` | `id`, `order_id`, `name`, `quantity`, `price_micro_inr` |
| `refunds` | `id`, `order_id`, `amount_micro_inr`, `reason`, `status` (`paid`, `waiting_approval`, `refused`), `decided_by`, `decided_at`, `idempotency_key` unique, `created_at` |

The unique `idempotency_key` means an agent that repeats itself cannot refund twice.

## Redis keys

`{team}` in braces keeps all of a team's keys on one shard if Redis is ever split.

| Key | Type | Purpose | Lifetime |
|---|---|---|---|
| `tomato:rl:{team}:<key_id>` | sorted set | Requests in the last 60 s | 61 s |
| `tomato:bud:{team}:<period>` | hash | Spent and reserved ₹ and tokens. The period is a day, a month or `total` | Period plus 1 day; `total` stays |
| `tomato:bud:test-teams:<day>` | hash | What all teams made by the test hook spend together | Day plus 1 day |
| `tomato:resv:{team}` | sorted set | The team's open reservations, by the time they end | None |
| `tomato:resv:{team}:<request_id>` | hash | One open reservation | Swept after 5 min if the gateway crashed |
| `tomato:resv:{team}:<request_id>:settled` | string | This request is settled, so a second time changes nothing | 1 hour |
| `tomato:limits:ready` | string | The counters are right. It is missing after Redis has lost its data ([ADR 0039](../decisions/0039-what-happens-after-lost-records-v1.md)) | Stays |
| `tomato:limits:check` | string | A gateway writes it to see whether Redis is back | 1 min |
| `tomato:stream:usage` | stream | Usage to the ingester, never dropped | Removed after it is stored |
| `tomato:stream:traces` | stream | Traces to the ingester, on the queue Redis | At most 5,000; the oldest are dropped first and counted |
| `tomato:stream:refused` | stream | Records that a database will never accept. Somebody has to look at them | The last 10,000 |
| `tomato:settings` | string | Latest settings, encrypted as a whole | Until replaced |
| `tomato:settings:changed`, `tomato:model:broken` | channel | Tell every gateway to refresh, or to avoid a failing model | None |

A Redis script can only touch one shard, so splitting Redis would also mean one `tomato:stream:usage` and one `tomato:limits:ready` per shard. With
the single Redis we run, one of each is enough.

If Redis loses its data, the ingester fills the counters from `usage_ledger` before Redis counts again. Until then each gateway counts alone, within small limits.
