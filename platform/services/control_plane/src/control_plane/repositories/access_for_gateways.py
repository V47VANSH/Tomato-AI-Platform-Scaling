"""What each caller may use, for the settings of the gateways. The rule itself is control.usable_things in the database.

Thousands of keys and people share a few answers, because most of them have the access of their team and nothing more.
So we ask once for each different caller, and callers with the same answer share one list.
"""

import json
from dataclasses import astuple, dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection


@dataclass(frozen=True)
class Caller:
    team: UUID
    role: UUID | None = None
    person: UUID | None = None
    application: UUID | None = None


# The roles, people and applications that some rule names. All others in the same team are alike.
NAMED = """
SELECT to_team_id AS team_id, to_id AS id FROM control.grants WHERE to_id IS NOT NULL
UNION SELECT team_id, id FROM control.applications WHERE is_limited
"""

# Teams that own nothing, were given nothing by name and keep nothing for a few are alike too. So one of them stands for
# all. Test teams are another sort, because only they see what pretends.
STANDS_FOR = """
SELECT id, CASE WHEN is_special THEN id ELSE first_value(id) OVER (PARTITION BY is_special, is_eval ORDER BY id) END
FROM (
  SELECT id, is_eval, id IN (
    SELECT team_id FROM control.things WHERE kind <> 'guardrail'
    UNION SELECT to_team_id FROM control.grants WHERE to_team_id IS NOT NULL
    UNION SELECT team_id FROM control.kept_things
    UNION SELECT team_id FROM control.applications WHERE is_limited
  ) AS is_special
  FROM control.teams
) AS sorted_teams
"""

# What everybody has, and for good. The lists of the callers say only what is different for them. A knowledge base
# is a tool there, with the name that it has at the gateway.
EVERYONE = """
SELECT CASE things.kind WHEN 'knowledge_base' THEN 'tool' ELSE things.kind END AS kind, things.id,
  CASE things.kind WHEN 'knowledge_base' THEN things.name || '/search' ELSE things.name_for_others END AS name
FROM control.usable_things(NULL) AS usable
JOIN control.things ON things.id = usable.thing_id
WHERE usable.ends_at IS NULL AND things.kind IN ('model', 'route', 'tool', 'tool_server', 'knowledge_base', 'prompt')
ORDER BY name
"""

# All other names that the caller's team knows, and whether this caller may use what they stand for. If two things have
# the same name, a model wins over a route, and what belongs to the team over what belongs to others. Names of tools are
# a list of their own, and so are those of prompts.
ACCESS = """
WITH usual AS MATERIALIZED (SELECT thing_id FROM control.usable_things(NULL) WHERE ends_at IS NULL)
SELECT callers.place - 1 AS place, (
  SELECT coalesce(jsonb_agg(to_jsonb(known) ORDER BY name), '[]')::text
  FROM (
    SELECT DISTINCT ON (names.list, name)
      CASE things.kind WHEN 'knowledge_base' THEN 'tool' ELSE things.kind END AS kind, things.id, names.name,
      usable.thing_id IS NOT NULL AS is_allowed, usable.ends_at
    FROM control.known_things(callers.team) AS known (id)
    JOIN control.things ON things.id = known.id
      AND things.kind IN ('model', 'route', 'tool', 'tool_server', 'knowledge_base', 'prompt')
    CROSS JOIN LATERAL (
      SELECT CASE
        WHEN things.kind IN ('tool', 'tool_server', 'knowledge_base') THEN 'tools'
        WHEN things.kind = 'prompt' THEN 'prompts'
        ELSE 'models'
      END, CASE
        WHEN things.kind = 'knowledge_base' THEN things.name || '/search'
        WHEN things.team_id = callers.team THEN things.name
        ELSE name_for_others
      END
    ) AS names (list, name)
    LEFT JOIN control.usable_things(callers.team, callers.role, callers.person, callers.application) AS usable
      ON usable.thing_id = things.id
    LEFT JOIN usual ON usual.thing_id = things.id
    WHERE usual.thing_id IS NULL OR usable.thing_id IS NULL OR usable.ends_at IS NOT NULL
    ORDER BY names.list, name, things.kind = 'model' DESC,
      things.team_id = callers.team DESC
  ) AS known
) AS things
FROM unnest(
  cast(:teams AS uuid[]), cast(:roles AS uuid[]), cast(:people AS uuid[]), cast(:applications AS uuid[])
) WITH ORDINALITY AS callers (team, role, person, application, place)
"""


async def add_access(connection: AsyncConnection, snapshot: dict[str, Any]) -> None:
    """Add the lists, and tell each key, member and agent which of them is theirs."""
    named = {(row.team_id, row.id) for row in await connection.execute(text(NAMED))}
    stands_for = {row[0]: row[1] for row in await connection.execute(text(STANDS_FOR))}

    def simplify(row: dict[str, Any], person: UUID | None, application: UUID | None) -> Caller:
        """Leave out what makes no difference."""
        team = row["team_id"]
        facts = [fact if (team, fact) in named else None for fact in (row["role_id"], person, application)]
        return Caller(stands_for[team], *facts)

    callers: list[tuple[dict[str, Any], Caller]] = []
    for key in snapshot["keys"]:
        person = key["actor_id"] if key["owner_kind"] == "person" else None
        callers.append((key, simplify(key, person, key.pop("application_id"))))
    callers += [(member, simplify(member, member["person_id"], None)) for member in snapshot["members"]]
    callers += [(agent, simplify(agent, None, agent["id"])) for agent in snapshot["agents"]]

    answers = await ask(connection, list({caller for _, caller in callers}))
    numbers = {answer: number for number, answer in enumerate(sorted(set(answers.values())), start=1)}
    for row, caller in callers:
        row["access"] = numbers[answers[caller]]

    # Nobody can have what is not in the settings, such as a model without a price. Of a tool server that is no virtual
    # one, callers have the tools and not the server.
    there = {str(row["id"]) for name in ("models", "routes", "virtual_servers", "prompts") for row in snapshot[name]}
    there |= {tool["id"] for server in snapshot["tool_servers"] for tool in server["tools"]}
    everyone = (await connection.execute(text(EVERYONE))).mappings()
    snapshot["everyone"] = [dict(thing) for thing in everyone if str(thing["id"]) in there]
    snapshot["access"] = [
        {"id": number, "things": [thing for thing in json.loads(answer) if thing["id"] in there]}
        for answer, number in numbers.items()
    ]


async def ask(connection: AsyncConnection, callers: list[Caller]) -> dict[Caller, str]:
    """For each caller the list as JSON text, which can be compared quickly."""
    columns = [list(column) for column in zip(*map(astuple, callers), strict=True)] or [[], [], [], []]
    values = dict(zip(("teams", "roles", "people", "applications"), columns, strict=True))
    return {callers[row.place]: row.things for row in await connection.execute(text(ACCESS), values)}
