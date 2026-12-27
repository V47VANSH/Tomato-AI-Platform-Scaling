# Database design

**Version:** 5

Two Postgres 17 databases: `tomato` for everything the business depends on, and `tomato_telemetry` for traces
([why](decisions/0023-separate-telemetry-database-v1.md)). They are divided into eight schemas, and pgvector is used in the first. A schema has exactly one service that
changes its structure, so ownership is never in doubt.

| Schema | Holds | Written by | Read by |
|---|---|---|---|
| `control` | Users, roles, teams, keys, access lists, models, routes, guardrails, limits, tools, prompts, comparisons, agent definitions | control plane, eval runner (results of comparisons) | control plane, eval runner, agent runtime |
| `audit` | Who changed or approved what | control plane, only through one function that adds a row | control plane |
| `billing` | Usage ledger, hourly spend, what limits have used | ingester | control plane |
| `telemetry` (own database) | Traces and summaries | ingester | control plane |
| `cache` | Kept answers, and the meaning of their questions as numbers | gateway | gateway, control plane (counts only) |
| `knowledge` | Documents, their versions and passages | control plane; agent runtime for what it reads out of them | agent runtime, control plane |
| `agents` | Conversations with agents, runs and their steps | agent runtime; control plane for questions from the console | agent runtime, control plane |
| `demo` | Invented customers, orders and refunds | agent runtime; control plane for decisions about refunds | agent runtime, control plane |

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
- A customer in `demo` belongs to no team. A team sees the refunds of its own agents, and of orders and customers only those with such a refund ([ADR 0067](decisions/0067-refunds-for-customers-v1.md)).

**The database users**

| User | Used by | Can reach |
|---|---|---|
| `migrator` | Releases only | Owns the tables. No running service knows its password |
| `control_app` | Control plane, for a team's own pages | One team at a time. A signed-in person can also read their own memberships, to choose a team |
| `control_platform` | Control plane, after checking a Platform role | All teams' settings, spend, traces and audit entries. Can change teams, caps, memberships and shared settings. **Has no right to the tables with message text or documents** |
| `control_snapshot` | Control plane, to prepare the gateway's settings and to find an unknown key | All teams, read only, `control` only |
| `gateway` | Gateway | `cache` only, one team at a time |
| `ingester` | Ingester | `billing` and `telemetry`, all teams, because one batch holds many teams. It has no right to any table and only calls a few functions, such as the one that adds usage ([ADR 0038](decisions/0038-records-enter-through-functions-v1.md)). It accepts no calls from outside |
| `eval_runner` | Eval runner | Reads prompts and data sets of all teams, because it takes the next comparison whoever has started it. Writes results and the state of a comparison |
| `agent_runtime` | Agent runtime | `knowledge`, `agents` and `demo` of all teams, and reads how agents are set up. It cannot approve a document, a call or a refund, nor change an agent |

No service user owns a table, is an administrator or may skip row-level security.

**Work that covers many teams**

- **Taking a job:** the agent runtime and the eval runner take the next job of any team, so the row rules do not divide teams for them. Their code does, and what they may write is limited by their rights: neither
  can change a setting or approve anything. Models and tools they reach only through the gateways, with a pass for one team.
- **Creating and dropping partitions:** one function that does only that. Services have no rights on a partition directly, because the rules of the main table would not
  apply there.
- **Finding a person:** `find_person` tells a team the id for an email address, and nothing else.
- **Keeping an admin:** `check_an_admin_stays` refuses to leave a team without one, also when two admins remove each other at the same moment.
- Such functions, and the one for the audit log, belong to a user that nobody can log in as, with a fixed search path. Views run with the rights of the person asking.

**What this does not stop:** a service that has itself been taken over could set another team, and the agent runtime reads the documents of all. The separate users limit how far that reaches.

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
| `teams` | `id`, `slug` unique, `name`, `default_route_id`, `status`, `is_platform`, `is_eval`, `release_needs_approval`, `text_days`, `created_at` | Exactly one row has `is_platform`. `is_eval` marks teams made by the test hook, so they can be filtered out of reports. `text_days`: how long the texts in traces are kept, 0 to 7 |
| `users` | `id`, `email` unique, `display_name`, `must_change_password`, `sessions_end_before`, `kept_session`, `disabled_at`, `created_at` | `id` is the Supabase user id. No password is stored here. `must_change_password`: an admin gave out a temporary one, and the account can do nothing else until it is changed. A new password ends all sessions that began before it, except the one in which it was chosen |
| `ended_sessions` | `session_id`, `user_id`, `ends_at` | Who signed out. A row goes when its token would have ended anyway |
| `roles` | `id`, `team_id` null for every team, `name`, `is_default`, `created_by`, `created_at` | Viewer, Developer, Manager and Admin are created by the first migration. Name unique per team |
| `role_permissions` | `role_id`, `permission` | Permission names are defined in code. Those starting with `platform.` are refused outside the Platform team |
| `team_members` | `team_id`, `user_id`, `role_id`, `created_at` | Primary key is team and user, so one role per person per team. No row means no access |
| `applications` | `id`, `team_id`, `name`, `description`, `owner_user_id`, `is_limited`, `data_level`, `keeps_texts`, `text_readers`, `networks`, `disabled_at`, `created_by`, `created_at` | Name unique per team. Somebody answers for it. `is_limited`: it gets only what its team chose for it by name. `networks`: from where its keys work. Disabled: none of its keys works |
| `api_keys` | `id`, `team_id`, `role_id`, `application_id`, `owner_user_id`, `name`, `prefix`, `key_hash` unique, `uses` text[] (`models`, `tools`, `agents`, `customer_passes`, `reports`), `rpm_limit`, `owner_kind` (`application`, `person`, `agent`, `service`), `application`, `environment` (`development`, `staging`, `production`), `expires_at`, `replaced_by`, `revoked_at`, `created_at` | Only the hash is stored. A person's key has no `role_id`: it follows that person's current role, and must have an expiry. `uses` limits where a key works, whatever the role allows; `reports` cannot be combined with another use. `prefix` lets people recognise a key. A revoked key can never be changed again, and the end of a key can only come nearer |
| `budgets` | `id`, `team_id`, `period` (`day`, `month`, `total`), `limit_micro_inr`, `limit_tokens`, `ceiling_micro_inr`, `created_at` | At least one limit is set. The ceiling is the team's cap: set by a platform admin, raised only through an approved change request. Unique per team and period |
| `key_rules` | `application_days`, `own_days`, `needs_owner` | One row for the company: how long new keys may live, and whether an application needs somebody who answers for it |
| `guardrail_policies` | `team_id` PK, `pii_mode` (`redact`, `block`), `blocked_topics` jsonb, `schema_repair` | The first checks of a team. PII protection has no "off". Everything newer is in [guardrails and limits](#control-guardrails-and-limits) |
| `cache_policies` | `team_id` PK, `enabled`, `similarity_threshold`, `ttl_seconds` | Off by default, except for teams made by the test hook. Threshold limited to 0.80 to 1.00 |

## `control`: access

Who may use what, for every kind of thing in the same three tables ([ADR 0041](decisions/0041-one-way-to-give-access-v2.md)).

```mermaid
erDiagram
  teams ||--o{ things : owns
  things ||--o{ things : "is the box of"
  things ||--o{ grants : "is given by"
  things ||--o{ kept_things : "is kept in a team by"
```

| Table | Columns | Notes |
|---|---|---|
| `things` | `id`, `kind`, `name`, `name_for_others`, `team_id`, `box_id`, `is_on`, `is_approved`, `is_test`, `is_listed` | One row for each provider account, model, route, group of checks, tool server, tool, knowledge base, agent, skill and prompt, with the same id. Triggers on their tables write it, so it cannot be forgotten. `box_id`: the account of a model, or the server of a tool. Not approved: only its own team can use it, whatever the grants say. `is_listed`: others may see that it exists, and ask for it |
| `grants` | `id`, `thing_id`, `given_in_team_id`, `may` (`use`, `manage`, `approve`), `to_kind` (`everyone`, `team`, `role`, `person`, `application`, `agent`), `to_team_id`, `to_id`, `given_by`, `ends_at`, `created_at` | A grant from the owner's team opens a thing. A grant from any other team only chooses, among its own people, who gets a thing that this team keeps for some |
| `kept_things` | `team_id`, `thing_id` | In this team the thing is only for those whom the team has chosen. Without a row, everyone in the team has what the team has |

`usable_things(team, role, person, application, agent)` returns what this caller may use, and until when. It is the only place with the rule. `opened_things(team)` says what the team as a whole has got; a
route can only hold models from that list. `known_things(team)` says what a team may see the name of.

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
| `providers` | `id`, `team_id`, `name` unique, `vendor`, `kind`, `base_url`, `credential_env`, `credential_ciphertext`, `header_names`, `headers_ciphertext`, `data_level`, `is_custom`, `is_test`, `enabled`, `prepared_by`, `approved_by`, `is_approved` | A provider account. `name` is what the chaos header accepts. A credential comes from the environment or is encrypted here, never both. A `CHECK` refuses the same person for `prepared_by` and `approved_by`. `data_level`: how sensitive data may be that goes there |
| `models` | `id`, `provider_id`, `alias` unique, `kind`, `upstream_name`, `supports_tools`, `supports_json_schema`, `context_window`, `quality_score`, `enabled`, `prepared_by`, `approved_by`, `is_approved` | `alias` is what callers send. `kind`: chat, embeddings, reranking, moderation, or another web service |
| `model_prices` | `id`, `model_id`, `input_micro_inr_per_mtok`, `output_micro_inr_per_mtok`, `cache_read_micro_inr_per_mtok`, `cache_write_micro_inr_per_mtok`, `call_micro_inr`, `usd_inr_rate`, `source_url`, `effective_from` | Never updated. A new price is a new row, so old costs stay explainable. `call_micro_inr`: for web services that cost the same for each call |
| `routes` | `id`, `team_id` null for shared, `name`, `strategy`, `is_personal`, `keeps_model_s`, `slow_after_ms`, `shadow_model_id`, `shadow_percent` | Name unique per team. Personal routes are never cached. `keeps_model_s`: how long a conversation stays with its model |
| `route_targets` | `route_id`, `team_id`, `model_id`, `position`, `weight`, `rules` jsonb | Position is the tie-breaker and fallback order. `rules`: for whom, when and how often this model is chosen ([ADR 0046](decisions/0046-rules-of-routes-v1.md)) |

Free-tier models are priced at their published paid price. At ₹0 no budget could ever be reached and the spend report
would be empty.

## `control`: guardrails and limits

| Table | Columns | Notes |
|---|---|---|
| `guardrail_groups` | `id`, `team_id`, `name`, `description`, `checks` jsonb, `created_at` | Several checks under one name. A thing, so it can be given to others |
| `policies` | `id`, `team_id`, `name`, `group_id`, `covers` (`own`, `all`, `chosen`), `chosen_teams`, `places`, `is_on`, `only_watches`, `only_for` jsonb, `exceptions` jsonb, `message`, `created_at` | When a group runs, and for whom. Only the Platform team can cover others. `only_watches`: it writes down what it would have done ([ADR 0050](decisions/0050-guardrail-groups-and-policies-v1.md)) |
| `false_alarms` | `id`, `team_id`, `request_id`, `policy_id`, `marked_by`, `created_at` | Somebody has said that a finding was wrong |
| `limits` | `id`, `team_id`, `name`, `covers`, `chosen_teams`, `for_each`, `period`, `limit_micro_inr`, `limit_tokens`, `limit_requests`, `only_warns`, `only_for` jsonb, `exceptions` jsonb, `created_at` | Beside the budget of a team: for each person, application, model, provider account or label ([ADR 0052](decisions/0052-limits-and-alerts-v1.md), [0073](decisions/0073-limits-for-provider-accounts-v1.md)) |
| `alerts` | `id`, `team_id`, `for_team`, `limit_id`, `name`, `period`, `subject`, `counter`, `what`, `percent`, `used`, `allowed`, `created_at` | A limit that is nearly used up. One for each step and period |
| `alert_channels`, `alert_deliveries` | The address, encrypted, and what still has to be sent | A message that could not be sent is tried again |

## `control`: prompts and comparisons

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
| `prompts` | `id`, `team_id`, `name` unique, `description`, `created_at` | Callers write the name into their code, so it never changes |
| `prompt_versions` | `id`, `prompt_id`, `team_id`, `number`, `messages` jsonb, `variables` jsonb, `model`, `temperature`, `max_tokens`, `answer_schema` jsonb, `note`, `created_by`, `created_at` | Never updated. Number is unique per prompt |
| `prompt_labels` | `prompt_id`, `team_id`, `label`, `version_id`, `changed_by`, `changed_at` | A release changes this one row. For `production` a trigger wants an approval of exactly this version, in the same transaction, unless the team has switched that off ([ADR 0065](decisions/0065-saved-prompts-v1.md)) |
| `datasets` | `id`, `team_id`, `name`, `description`, `created_by`, `created_at` | |
| `dataset_items` | `id`, `dataset_id`, `team_id`, `variables` jsonb, `message`, `expected`, `scorer`, `created_at` | A question whose good answer is known. Scorer: the same text, the same fields, or a model that judges |
| `eval_runs` | `id`, `team_id`, `dataset_id`, `judge_model`, `status`, `problem`, `requested_by`, `alive_at`, `created_at`, `finished_at` | Also the queue: a worker takes a row with `FOR UPDATE SKIP LOCKED`. `alive_at`: a run that has been silent for two minutes goes to another worker |
| `eval_variants` | `id`, `run_id`, `team_id`, `prompt_version_id`, `model` | One column of the comparison |
| `eval_results` | `id`, `variant_id`, `item_id`, `team_id`, `answer`, `score`, `reason`, `error`, `latency_ms`, `cost_micro_inr`, `judge_cost_micro_inr`, `request_id`, `created_at` | Unique per variant and item, so a restarted run does not repeat work |

## `control`: tools and administration

| Table | Columns | Notes |
|---|---|---|
| `tool_servers` | `id`, `team_id`, `name` unique, `description`, `kind` (an MCP server, a web service, or a mix of tools of others), `url`, `sign_in`, `credential_ciphertext`, `header_names`, `headers_ciphertext`, `client_ciphertext`, `data_level`, `result_level`, `enabled`, `prepared_by`, `approved_by`, `is_approved`, `looked_at`, `problem`, `created_at` | `result_level`: how sensitive its answers are. The conversation keeps that level ([ADR 0058](decisions/0058-the-level-stays-with-the-conversation-v1.md)) |
| `tools` | `id`, `server_id`, `name`, `description`, `own_description`, `input_schema` jsonb, `call` jsonb, `says_effect`, `effect` (`read`, `write`, `destroy`, `unknown`), `needs_approval`, `enabled`, `is_gone`, `prepared_by`, `approved_by`, `is_approved` | Refreshed from the server. A new or changed tool is off until somebody has looked at it. A trigger refuses that a team approves its own |
| `virtual_tools` | `server_id`, `tool_id`, `name` | Which tools a mix has, under which name |
| `tool_rules` | `id`, `team_id`, `name`, `covers`, `chosen_teams`, `outcome` (`ask`, `refuse`), `tools`, `effects`, `arguments` jsonb, `only_for` jsonb, `exceptions` jsonb, `created_at` | Which calls need a person, or are refused |
| `tool_calls` | `id`, `team_id`, `fingerprint`, `tool_id`, `tool`, `effect`, `arguments`, `why`, `person_id`, `application`, `request_id`, `status` (`waiting`, `approved`, `refused`, `used`), `created_at`, `ends_at`, `decided_by`, `decided_at`, `reason` | A call that waits for a person. The approval counts once, for exactly these values, for a day. A `CHECK` refuses `decided_by` equal to `person_id` ([ADR 0056](decisions/0056-approval-of-calls-v1.md)) |
| `tool_sign_ins`, `tool_sign_ins_begun` | The account of one person at one server, encrypted; and a sign-in that is not finished | Only for servers at which everybody works with their own account ([ADR 0055](decisions/0055-sign-in-per-person-v1.md)) |
| `change_requests` | `id`, `team_id`, `decided_in_team_id`, `kind` (`budget_cap`, `endpoint`, `access`, `tool`, `release`), `subject`, `proposal` jsonb, `note`, `requested_by`, `status`, `decided_by`, `decided_at`, `reason`, `created_at` | A `CHECK` refuses `decided_by` equal to `requested_by`. Only one can wait for the same `subject`. The kind inside the proposal is the kind beside it. `decided_in_team_id`: the Platform team; for access whoever owns the thing; for a release the team itself |
| `opinions` | `team_id`, `request_id`, `person_id`, `is_good`, `reason`, `application`, `route`, `model`, `created_at` | Whether somebody found an answer good. The reason comes from a short list, so it holds no personal data |
| `refund_rules` | `team_id` PK, `most_for_an_order_micro_inr`, `most_for_a_customer_micro_inr`, `most_for_an_agent_micro_inr`, `ceiling_micro_inr`, `days`, `changed_at` | What the agents of a team may refund. Only the Platform team writes it. Without a row, no agent of the team serves customers |
| `settings_version` | `only_row`, `version`, `changed_by` | A single row. Every change to any setting gives it a new random version, so the gateway can tell whether it is current ([ADR 0031](decisions/0031-one-settings-version-v1.md)) |

## `audit`

| Table | Columns | Notes |
|---|---|---|
| `audit_log` | `id`, `team_id` null for platform-wide actions, `written_by`, `actor_kind`, `actor_id`, `on_behalf_of`, `request_id`, `action`, `entity`, `entity_id`, `before` jsonb, `after` jsonb, `outcome`, `source_ip`, `previous_hash`, `row_hash`, `created_at` | One chain of hashes per team, and one for platform-wide actions. Secrets and personal data are removed first |
| `allowed_actions` | `service`, `kind` | Which kinds of action each database user may record, such as `key` for `key.created` |

No service can write to these tables directly. They call one function, `append`, inside the transaction that makes the change. The function
fills in the time, the hashes and `written_by`, which is the database user that called, so a service cannot sign as another. It also refuses
actions that are not on that service's list, and a team other than the one the transaction has set ([ADR 0026](decisions/0026-logging-and-tracking-v1.md)).

## `control`: agent definitions

An agent has the same id as its application, so keys, limits and access lists need nothing new ([ADR 0059](decisions/0059-agents-are-applications-v1.md)).

| Table | Columns | Notes |
|---|---|---|
| `agents` | `id`, `team_id`, `name` unique, `title`, `runs_elsewhere`, `role_id`, `live_version_id`, `created_at` | The name is in the agent's address |
| `agent_versions` | `id`, `agent_id`, `team_id`, `number`, `instructions`, `model`, `things` uuid[], `remembers`, `serves_customers`, `most_steps`, `most_seconds`, `most_tokens`, `note`, `created_by`, `created_at` | Never updated. Going back means making an older version live. `things`: the tools, knowledge bases, skills and other agents that somebody has ticked. The access lists still count at every call |
| `agent_schedules` | `id`, `agent_id`, `team_id`, `name`, `question`, `days`, `at_time`, `enabled`, `next_at`, `created_by`, `created_at` | When it works by itself |
| `skills` | `id`, `team_id`, `name` unique, `description`, `content`, `enabled`, `changed_by`, `changed_at` | A text that an agent opens only when it needs it |

## `knowledge`

| Table | Columns | Notes |
|---|---|---|
| `bases` | `id`, `team_id`, `name` unique, `description`, `is_combined`, `data_level`, `enabled`, `created_by`, `created_at` | `is_combined`: it has no documents of its own, only chosen ones |
| `documents` | `id`, `base_id`, `team_id`, `name`, `enabled`, `responsible_id`, `created_at` | Somebody is responsible for each |
| `versions` | `id`, `document_id`, `team_id`, `number`, `file_name`, `kind`, `content`, `valid_from`, `valid_until`, `uploaded_by`, `uploaded_at`, `state`, `begun_at`, `problem`, `text`, `findings` jsonb, `answers` jsonb, `decision`, `decided_by`, `decided_at`, `reason` | Also the queue of the reader. A `CHECK` refuses that whoever uploaded it approves it. Only the newest approved version that has begun is found ([ADR 0057](decisions/0057-knowledge-for-the-company-v1.md)) |
| `passages` | `id`, `version_id`, `position`, `heading`, `text`, `model`, `meaning vector(384)`, `words` tsvector | Found by meaning and by words |
| `chosen_documents` | `base_id`, `document_id` | What a combined base has |
| `questions` | `id`, `base_id`, `team_id`, `question`, `document_id` | Questions that each new version is tried with, and the document that should answer |
| `searches` | `id`, `base_id`, `asked_by_team`, `application`, `question`, `found`, `took_ms`, `searched_at` | Without personal data, kept 90 days. Shows what nobody finds |

## `agents`

| Table | Columns | Notes |
|---|---|---|
| `sessions` | `id`, `agent_id`, `team_id`, `asked_by_team`, `person_id`, `customer_id`, `application`, `title`, `messages`, `created_at`, `last_at` | A conversation. `messages` is encrypted, and only the person who asked can go on with it. Kept 90 days after the last question |
| `runs` | `id`, `session_id`, `agent_id`, `team_id`, `version_id`, `began` (`chat`, `trial`, `api`, `timetable`, `helper`, `customer`), `parent_run_id`, `question`, `question_shown`, `status`, `waits_for_call`, `waits_for_run`, `answer`, `answer_shown`, `problem`, `steps`, `tokens`, `worked_ms`, `alive_at`, `created_at`, `finished_at` | One question, and the queue of the worker. `question` and `answer` are encrypted; the two `_shown` are without personal data, for colleagues who may read messages. A run whose process is silent for two minutes fails and is not repeated |
| `steps` | `id`, `run_id`, `team_id`, `kind`, `name`, `arguments`, `result`, `is_error`, `request_id`, `took_ms`, `created_at` | What it did, without personal data. `request_id` leads to the trace |
| `memories` | `id`, `agent_id`, `person_id`, `text`, `created_at` | What an agent noted about one person, seen by that person alone. Never about customers |

## `billing`

| Table | Columns | Notes |
|---|---|---|
| `usage_ledger` | `request_id`, `team_id`, `api_key_id`, `model_id`, `price_id`, `input_tokens`, `cache_read_tokens`, `cache_write_tokens`, `output_tokens`, `cost_micro_inr`, `is_estimated`, `occurred_at` | The accounting truth. Partitioned by month. The key is `request_id` with `occurred_at`, which the event fixes, so a repeated delivery is harmless |
| `usage_hour` | `hour`, `team_id`, `model_id`, `requests`, token counts, `cost_micro_inr` | Summary for spend reports |
| `limit_use` | `counter`, `limit_id`, `subject`, `ends_at`, `micro_inr`, `tokens`, `requests` | What each limit has used, so that it can be counted again when Redis has lost its data |

## `telemetry` (separate database)

| Table | Columns | Notes |
|---|---|---|
| `traces` | `request_id`, `session_id`, `parent_request_id`, `team_id`, `api_key_id`, `actor_kind`, `actor_id`, `on_behalf_of`, `agent_id`, `application`, `environment`, `kind` (`live`, `shadow`, `eval`), `route`, `strategy`, `requested_model`, `served_provider`, `served_model`, `prompt_version_id`, `status_code`, `error_code`, `is_stream`, `cache_result`, `fallback_count`, `guardrail_actions` jsonb, token counts, `cost_micro_inr`, `overhead_ms`, `first_token_ms`, `total_ms`, `data_level`, `labels` jsonb, `started_at` | Partitioned by day, kept 90 days. Indexes: `(team_id, started_at)`, `(session_id)`, `(request_id)` |
| `trace_bodies` | `request_id`, `team_id`, `request_redacted` jsonb, `response_redacted` jsonb, `started_at` | Partitioned by day, kept 7 days, or fewer if the team wants that. A text that was cut says so itself, with `is_cut` in its JSON |
| `traffic_minute` | `minute`, `team_id`, `route`, `served_model`, `requests`, `errors`, `cache_hits`, `fallbacks`, `latency_counts` bigint[] | Summary of the last hour, kept 7 days |
| `traffic_hour` | the same, with `hour` in the time of India | Summary for a day, a week or a month. It stays |
| `trace_attempts` | `request_id`, `started_at`, `attempt_no`, `team_id`, `provider`, `model`, `outcome`, `status_code`, `breaker_state`, `is_chaos`, `latency_ms` | Every provider tried, which is how a fallback is shown |
| `findings_hour` | `hour`, `team_id`, `policy_id`, `kind`, `place`, `action`, `requests` | How often each guardrail found something |
| `tool_calls_hour` | `hour`, `team_id`, `server`, `tool`, `calls`, `refused`, `failed`, `together_ms` | The calls of tools |
| `use_hour` | `hour`, `team_id`, `is_tool`, `route`, `thing`, `application`, `agent_id`, `person_id`, `requests`, `refused`, `failed`, token counts, `cost_micro_inr`, `together_ms`, `last_at` | Who uses what, and since when nobody does |

Usage and traces are separate because they need different guarantees. A trace may be dropped under extreme load. A usage
record may not, so it is written to Redis in the same script that settles the budget.

The dashboard reads the summaries. Traffic comes from `traffic_minute`, money always from the ledger or `usage_hour`. See
[ADR 0021](decisions/0021-telemetry-at-scale-v1.md).

## `cache`

| Table | Columns | Notes |
|---|---|---|
| `entries` | `team_id`, `place`, `question`, `words`, `meaning vector(384)`, `answer`, `model`, `input_tokens`, `output_tokens`, `created_at` | `place` is a hash of everything in a request that must be the same, down to the numbers in the question. Requests with personal data are never kept. The oldest go first when a place has too many |

There is deliberately no approximate vector index. The team and the place must match exactly first, which leaves a small set, and comparing all of it is quick and never misses. An approximate index applies the
filter late and can lose matches. What is alike goes to a second small model, which decides whether both questions ask the same ([ADR 0064](decisions/0064-a-judge-for-the-cache-v1.md)).

## `demo`

It stands for what Tomato's own app would have. Everything in it is invented.

| Table | Columns | Notes |
|---|---|---|
| `customers` | `id`, `name`, `visitor`, `created_at` | Each visitor of the chat gets a customer of their own. `visitor` is a hash, only to count. Kept 90 days |
| `orders` | `id`, `customer_id`, `number` unique, `restaurant`, `status`, `ordered_at`, `delivered_at` | |
| `refunds` | `id`, `team_id`, `agent_id`, `session_id`, `customer_id`, `order_id`, `amount_micro_inr`, `problem`, `words`, `status` (`paid`, `waiting`, `refused`), `why`, `decided_by`, `decided_at`, `note`, `created_at` | `decided_by` null: the rules decided. A trigger refuses to pay more than the limit for one order without a person |
| `order_items` | `id`, `order_id`, `name`, `quantity`, `price_micro_inr`, `refund_id` | One refund in its life, so an agent that repeats itself cannot refund twice |

## Redis keys

`{team}` in braces keeps all of a team's keys on one shard if Redis is ever split.

| Key | Type | Purpose | Lifetime |
|---|---|---|---|
| `tomato:rl:{team}:<key_id>` | sorted set | Requests in the last 60 s | 61 s |
| `tomato:bud:{team}:<period>` | hash | Spent and reserved ₹ and tokens. The period is a day, a month or `total` | Period plus 1 day; `total` stays |
| `tomato:bud:test-teams:<day>` | hash | What all teams made by the test hook spend together | Day plus 1 day |
| `tomato:lim:<a hash>` | hash | What one limit has used, for one person, application, model or provider account | Period plus an hour for minutes and hours, otherwise plus a day |
| `tomato:alerts` | stream | Limits that are nearly used up, on their way to the control plane | Removed after they are stored |
| `tomato:conversation:<a hash>` | string | Which model answered last, so that a conversation stays with it | As long as the route says |
| `tomato:level:<a hash>` | string | How sensitive a conversation is, after a sensitive tool has answered | 30 days |
| `tomato:resv:{team}` | sorted set | The team's open reservations, by the time they end | None |
| `tomato:resv:{team}:<request_id>` | hash | One open reservation | Swept after 5 min if the gateway crashed |
| `tomato:resv:{team}:<request_id>:settled` | string | This request is settled, so a second time changes nothing | 1 hour |
| `tomato:limits:ready` | string | The counters are right. It is missing after Redis has lost its data ([ADR 0039](decisions/0039-what-happens-after-lost-records-v1.md)) | Stays |
| `tomato:limits:check` | string | A gateway writes it to see whether Redis is back | 1 min |
| `tomato:stream:usage` | stream | Usage to the ingester, never dropped | Removed after it is stored |
| `tomato:stream:traces` | stream | Traces to the ingester, on the queue Redis | At most 5,000; the oldest are dropped first and counted |
| `tomato:stream:refused` | stream | Records that a database will never accept. Somebody has to look at them | The last 10,000 |
| `tomato:settings` | string | Latest settings, encrypted as a whole | Until replaced |
| `tomato:settings:changed`, `tomato:model:broken` | channel | Tell every gateway to refresh, or to avoid a failing model | None |

A Redis script can only touch one shard, so splitting Redis would also mean one `tomato:stream:usage` and one `tomato:limits:ready` per shard. With
the single Redis we run, one of each is enough.

If Redis loses its data, the ingester fills the counters from `usage_ledger` before Redis counts again. Until then each gateway counts alone, within small limits.
