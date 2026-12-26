"""Read everything a gateway needs, in the form of contracts/settings.v1.schema.json.

Each query returns the fields of the contract. What must not be used is left out here, so a gateway cannot use it by
mistake. Who may use what is worked out in access_for_gateways.py.
"""

from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.keys import PER_MINUTE_OF_A_PERSON
from control_plane.domain.prompts import SERVED_VERSIONS
from control_plane.repositories.access_for_gateways import add_access

READ_VERSION = "SELECT version FROM control.settings_version"

# What nobody has approved yet does not reach the gateways. Only the Platform team may try its own.
PROVIDERS = """
SELECT name, kind AS format, base_url, credential_env, credential_ciphertext AS credential_sealed,
  headers_ciphertext AS headers_sealed, data_level, is_test, is_custom
FROM control.providers
WHERE enabled AND (is_approved OR team_id = control.platform_team())
ORDER BY name
"""

# DISTINCT ON keeps the first row of each model, and that is its newest price. A model without a price is left out,
# because nobody could say what it costs.
USABLE_MODELS = """
SELECT DISTINCT ON (models.id)
  models.id, models.alias AS name, models.kind, providers.name AS provider, models.upstream_name,
  models.supports_tools, models.supports_json_schema, models.context_window,
  prices.id AS price_id,
  prices.input_micro_inr_per_mtok AS input_price, prices.output_micro_inr_per_mtok AS output_price,
  coalesce(prices.cache_read_micro_inr_per_mtok, prices.input_micro_inr_per_mtok) AS cache_read_price,
  coalesce(prices.cache_write_micro_inr_per_mtok, prices.input_micro_inr_per_mtok) AS cache_write_price,
  prices.call_micro_inr AS call_price,
  models.quality_score::float AS quality
FROM control.models
JOIN control.providers ON providers.id = models.provider_id
JOIN control.model_prices AS prices ON prices.model_id = models.id
WHERE models.enabled AND providers.enabled
  AND (models.is_approved AND providers.is_approved OR providers.team_id = control.platform_team())
ORDER BY models.id, prices.effective_from DESC
"""

# A team that has chosen no default route uses the shared route named "default".
# A team without a row for its guardrails gets the same as the defaults of that table: hide personal data, repair once.
TEAMS = """
SELECT teams.id, coalesce(teams.default_route_id, shared.id) AS default_route_id, teams.is_eval AS is_test,
  coalesce((
    SELECT jsonb_agg(
      jsonb_build_object(
        'period', budgets.period, 'limit_micro_inr', budgets.limit_micro_inr, 'limit_tokens', budgets.limit_tokens
      ) ORDER BY budgets.period
    )
    FROM control.budgets WHERE budgets.team_id = teams.id
  ), '[]') AS budgets,
  coalesce(policies.pii_mode, 'redact') AS pii_mode,
  coalesce(policies.blocked_topics, '[]') AS blocked_topics,
  coalesce(policies.schema_repair, true) AS schema_repair,
  teams.text_days > 0 AS keeps_texts,
  CASE WHEN control.cache_seconds(teams.id) > 0 THEN jsonb_build_object(
    'similarity', cache_policies.similarity_threshold, 'seconds', control.cache_seconds(teams.id)
  ) END AS cache
FROM control.teams
LEFT JOIN control.cache_policies ON cache_policies.team_id = teams.id
LEFT JOIN control.guardrail_policies AS policies ON policies.team_id = teams.id
LEFT JOIN control.routes AS shared ON shared.team_id IS NULL AND shared.name = 'default'
WHERE teams.status = 'active' AND coalesce(teams.default_route_id, shared.id) IS NOT NULL
ORDER BY teams.id
"""

# A route contains only what its own team has got at this moment. Whoever may use the route needs no access to it.
# The Platform team can try what nobody has approved yet, but not in a route for all teams. Models that only pretend are
# for nobody but teams of a test, so the Platform team has not got them. All the same, it has prepared routes with them.
ROUTES = f"""
WITH usable_teams AS ({TEAMS}), usable AS ({USABLE_MODELS}), got AS (
  SELECT owners.id AS team_id, opened.*
  FROM (SELECT DISTINCT coalesce(team_id, control.platform_team()) AS id FROM control.routes) AS owners
  CROSS JOIN LATERAL control.opened_things(owners.id) AS opened
)
SELECT routes.id, routes.team_id, routes.name, routes.strategy, routes.keeps_model_s, routes.slow_after_ms,
  routes.is_personal, coalesce(
  jsonb_agg(
    jsonb_build_object(
      'model', usable.name, 'weight', targets.weight, 'ends_at', got.ends_at, 'rules', targets.rules
    ) ORDER BY targets.position
  ) FILTER (WHERE usable.id IS NOT NULL AND CASE
    WHEN routes.team_id IS NOT NULL THEN got.thing_id IS NOT NULL
    ELSE things.is_approved AND (got.thing_id IS NOT NULL OR things.is_test)
  END),
  '[]'
) AS targets, (
  SELECT jsonb_build_object('model', usable.name, 'percent', routes.shadow_percent, 'ends_at', got.ends_at)
  FROM usable JOIN got ON got.thing_id = usable.id AND got.team_id = routes.team_id
  WHERE usable.id = routes.shadow_model_id AND routes.shadow_percent > 0
) AS shadow
FROM control.routes
LEFT JOIN control.route_targets AS targets ON targets.route_id = routes.id
LEFT JOIN usable ON usable.id = targets.model_id
LEFT JOIN control.things ON things.id = targets.model_id
LEFT JOIN got ON got.thing_id = targets.model_id AND got.team_id = coalesce(routes.team_id, control.platform_team())
WHERE routes.team_id IS NULL OR routes.team_id IN (SELECT id FROM usable_teams)
GROUP BY routes.id
ORDER BY routes.id
"""  # noqa: S608  both parts are written in this file

ROLES = """
SELECT roles.id, array_remove(array_agg(permission ORDER BY permission), NULL) AS permissions
FROM control.roles
LEFT JOIN control.role_permissions ON role_permissions.role_id = roles.id
GROUP BY roles.id
ORDER BY roles.id
"""

# A person's key has the role which that person has in the team now. No longer a member, or disabled: no key. The same
# for an application that is switched off. application_id is only for add_access, which takes it out again.
KEYS = f"""
WITH usable_teams AS ({TEAMS})
SELECT keys.id, keys.key_hash AS hash, keys.team_id, coalesce(keys.role_id, members.role_id) AS role_id,
  keys.owner_kind, CASE WHEN keys.owner_kind = 'person' THEN keys.owner_user_id ELSE keys.id END AS actor_id,
  keys.application, keys.environment, keys.uses, keys.rpm_limit, keys.expires_at, applications.data_level,
  coalesce(applications.keeps_texts, true) AS keeps_texts,
  coalesce(applications.networks::text[], '{{}}') AS networks, keys.application_id
FROM control.api_keys AS keys
JOIN usable_teams ON usable_teams.id = keys.team_id
LEFT JOIN control.users AS owners ON owners.id = keys.owner_user_id
LEFT JOIN control.team_members AS members ON members.team_id = keys.team_id AND members.user_id = keys.owner_user_id
LEFT JOIN control.applications ON applications.id = keys.application_id
WHERE keys.revoked_at IS NULL
  AND applications.disabled_at IS NULL
  AND (keys.expires_at IS NULL OR keys.expires_at > now())
  AND owners.disabled_at IS NULL
  AND coalesce(keys.role_id, members.role_id) IS NOT NULL
ORDER BY keys.id
"""  # noqa: S608  both parts are written in this file

# Who may ask with a pass from the console, and with which role now.
MEMBERS = f"""
WITH usable_teams AS ({TEAMS})
SELECT members.team_id, members.user_id AS person_id, members.role_id, {PER_MINUTE_OF_A_PERSON} AS rpm_limit
FROM control.team_members AS members
JOIN usable_teams ON usable_teams.id = members.team_id
JOIN control.users AS people ON people.id = members.user_id
WHERE people.disabled_at IS NULL
ORDER BY members.team_id, members.user_id
"""  # noqa: S608  both parts are written in our own files

# The agents that we run ourselves. One that nobody has made live yet is here too: its makers try it out.
AGENTS = f"""
WITH usable_teams AS ({TEAMS})
SELECT agents.id, agents.team_id, agents.role_id, agents.name, applications.data_level,
  applications.keeps_texts
FROM control.agents
JOIN usable_teams ON usable_teams.id = agents.team_id
JOIN control.applications ON applications.id = agents.id
WHERE applications.disabled_at IS NULL AND NOT agents.runs_elsewhere
ORDER BY agents.name
"""  # noqa: S608  both parts are written in this file

# Only what somebody uses. A company rule also counts for teams that come later.
GUARDRAIL_GROUPS = """
SELECT id, name, checks FROM control.guardrail_groups AS groups
WHERE EXISTS (SELECT FROM control.policies WHERE is_on AND group_id = groups.id)
ORDER BY id
"""

POLICIES = f"""
WITH usable_teams AS ({TEAMS})
SELECT * FROM (
  SELECT id, name, group_id, covers <> 'own' AS is_companys, covers = 'all' AS is_for_all,
    ARRAY(
      SELECT usable_teams.id FROM usable_teams
      WHERE (covers = 'own' AND usable_teams.id = policies.team_id)
        OR (covers = 'chosen' AND usable_teams.id = ANY (chosen_teams))
      ORDER BY 1
    ) AS team_ids,
    places, only_watches, only_for, exceptions AS except, message
  FROM control.policies WHERE is_on
) AS found
WHERE is_for_all OR team_ids <> '{{}}'
ORDER BY id
"""  # noqa: S608  both parts are written in this file

# In the same way, limits.
LIMITS = f"""
WITH usable_teams AS ({TEAMS})
SELECT * FROM (
  SELECT id, name, covers <> 'own' AS is_companys, covers = 'all' AS is_for_all,
    ARRAY(
      SELECT usable_teams.id FROM usable_teams
      WHERE (covers = 'own' AND usable_teams.id = limits.team_id)
        OR (covers = 'chosen' AND usable_teams.id = ANY (chosen_teams))
      ORDER BY 1
    ) AS team_ids,
    for_each, period, limit_micro_inr, limit_tokens, limit_requests, only_warns, only_for, exceptions AS except
  FROM control.limits
) AS found
WHERE is_for_all OR team_ids <> '{{}}'
ORDER BY id
"""  # noqa: S608  both parts are written in this file

# And rules about single calls of tools.
TOOL_RULES = f"""
WITH usable_teams AS ({TEAMS})
SELECT * FROM (
  SELECT id, name, covers = 'all' AS is_for_all,
    ARRAY(
      SELECT usable_teams.id FROM usable_teams
      WHERE (covers = 'own' AND usable_teams.id = tool_rules.team_id)
        OR (covers = 'chosen' AND usable_teams.id = ANY (chosen_teams))
      ORDER BY 1
    ) AS team_ids,
    outcome, tools, effects, arguments, only_for, exceptions AS except
  FROM control.tool_rules
) AS found
WHERE is_for_all OR team_ids <> '{{}}'
ORDER BY id
"""  # noqa: S608  both parts are written in this file

# Tools follow the models: only what is on, is still there and was approved.
TOOL_SERVERS = """
SELECT servers.id, servers.name, servers.description, servers.url, servers.credential_ciphertext AS credential_sealed,
  servers.headers_ciphertext AS headers_sealed, servers.sign_in, servers.data_level,
  false AS is_knowledge, servers.result_level,
  jsonb_agg(
    jsonb_build_object(
      'id', tools.id, 'name', tools.name, 'description', coalesce(tools.own_description, tools.description),
      'input_schema', tools.input_schema, 'call', tools.call, 'effect', tools.effect,
      'needs_approval', tools.needs_approval
    ) ORDER BY tools.name
  ) AS tools
FROM control.tool_servers AS servers
JOIN control.tools ON tools.server_id = servers.id
WHERE servers.enabled AND tools.enabled AND NOT tools.is_gone
  AND (servers.is_approved AND tools.is_approved OR servers.team_id = control.platform_team())
GROUP BY servers.id
ORDER BY servers.name
"""

# For a gateway, each knowledge base is a server with one tool, which has the same id. The questions stay in our own
# house, so they may be of any level. A combined base is as sensitive as the most sensitive one in it.
KNOWLEDGE_BASES = """
SELECT id, name, description, '' AS url, NULL AS credential_sealed, NULL AS headers_sealed, 'key' AS sign_in,
  'restricted' AS data_level, true AS is_knowledge,
  (
    SELECT level
    FROM unnest(ARRAY['restricted', 'confidential', 'internal', 'public']) WITH ORDINALITY AS levels (level, place)
    WHERE level = bases.data_level OR level IN (
      SELECT home.data_level FROM knowledge.chosen_documents AS chosen
      JOIN knowledge.documents ON documents.id = chosen.document_id
      JOIN knowledge.bases AS home ON home.id = documents.base_id
      WHERE chosen.base_id = bases.id
    )
    ORDER BY place LIMIT 1
  ) AS result_level,
  jsonb_build_array(jsonb_build_object(
    'id', id, 'name', 'search', 'description', 'Search in these documents: ' || description,
    'input_schema', jsonb_build_object(
      'type', 'object', 'required', jsonb_build_array('question'),
      'properties', jsonb_build_object('question', jsonb_build_object(
        'type', 'string', 'description', 'A whole question, in the words of the person who asks'
      ))
    ),
    'call', NULL, 'effect', 'read', 'needs_approval', false
  )) AS tools
FROM knowledge.bases AS bases WHERE enabled
ORDER BY name
"""

# As a route: only what its own team has got at this moment. Whoever may use it needs no access to the tools.
VIRTUAL_SERVERS = """
SELECT servers.id, servers.name, servers.description, coalesce(
  jsonb_agg(
    jsonb_build_object('name', chosen.name, 'tool_id', chosen.tool_id, 'ends_at', got.ends_at) ORDER BY chosen.name
  ) FILTER (WHERE got.thing_id IS NOT NULL),
  '[]'
) AS tools
FROM control.tool_servers AS servers
LEFT JOIN control.virtual_tools AS chosen ON chosen.server_id = servers.id
LEFT JOIN LATERAL control.opened_things(servers.team_id) AS got ON got.thing_id = chosen.tool_id
WHERE servers.kind = 'virtual' AND servers.enabled
GROUP BY servers.id
ORDER BY servers.name
"""

# The newest versions of each prompt, and besides them every one with a label. An older one is only history.
PROMPTS = f"""
SELECT prompts.id, prompts.name,
  (
    SELECT coalesce(jsonb_object_agg(labels.label, versions.number), '{{}}')
    FROM control.prompt_labels AS labels JOIN control.prompt_versions AS versions ON versions.id = labels.version_id
    WHERE labels.prompt_id = prompts.id
  ) AS labels,
  (
    SELECT coalesce(
      jsonb_agg(
        jsonb_build_object(
          'id', id, 'number', number, 'messages', messages, 'variables', variables, 'model', model,
          'temperature', temperature, 'max_tokens', max_tokens, 'answer_schema', answer_schema
        ) ORDER BY number
      ),
      '[]'
    )
    FROM (SELECT *, max(number) OVER () AS newest FROM control.prompt_versions WHERE prompt_id = prompts.id) AS versions
    WHERE number > newest - {SERVED_VERSIONS}
      OR id IN (SELECT version_id FROM control.prompt_labels WHERE prompt_id = prompts.id)
  ) AS versions
FROM control.prompts
JOIN control.teams ON teams.id = prompts.team_id AND teams.status = 'active'
ORDER BY prompts.name
"""  # noqa: S608  the number is written in our own files

LISTS = {
    "providers": PROVIDERS,
    "models": USABLE_MODELS,
    "routes": ROUTES,
    "tool_servers": TOOL_SERVERS,
    "virtual_servers": VIRTUAL_SERVERS,
    "roles": ROLES,
    "teams": TEAMS,
    "guardrail_groups": GUARDRAIL_GROUPS,
    "policies": POLICIES,
    "limits": LIMITS,
    "tool_rules": TOOL_RULES,
    "keys": KEYS,
    "members": MEMBERS,
    "agents": AGENTS,
    "prompts": PROMPTS,
}


async def read_version(connection: AsyncConnection) -> UUID:
    version: UUID = (await connection.execute(text(READ_VERSION))).scalar_one()
    return version


async def read_snapshot(connection: AsyncConnection) -> dict[str, Any]:
    """Read the version and all lists. They fit together only if the transaction shows one single moment."""
    snapshot: dict[str, Any] = {"v": 1, "version": await read_version(connection)}
    for name, query in LISTS.items():
        rows = await connection.execute(text(query))
        snapshot[name] = [dict(row) for row in rows.mappings()]
    bases = await connection.execute(text(KNOWLEDGE_BASES))
    snapshot["tool_servers"] += [dict(row) for row in bases.mappings()]
    await add_access(connection, snapshot)
    return snapshot
