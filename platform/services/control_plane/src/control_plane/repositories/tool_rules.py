"""Rules about calls of tools, and the calls that wait for a person."""

import json
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.checks import Covers, PolicyCondition, to_store
from control_plane.domain.tool_rules import ArgumentCondition, AskedCall, CallAnswer, CallStatus, Outcome
from control_plane.domain.tools import Effect


class CompanyToolRule(BaseModel):
    """What a team is told about a rule of the company."""

    id: UUID
    name: str
    outcome: Outcome
    tools: list[str]  # none: all
    effects: list[Effect]  # none: whatever it does
    arguments: list[ArgumentCondition]  # all of them must hold


class ToolRule(CompanyToolRule):
    covers: Covers
    chosen_teams: list[UUID]
    only_for: list[PolicyCondition]
    exceptions: list[PolicyCondition]


@dataclass(frozen=True)
class NewToolRule:
    name: str
    covers: Covers
    chosen_teams: list[UUID]
    outcome: Outcome
    tools: list[str]
    effects: list[Effect]
    arguments: list[ArgumentCondition]
    only_for: list[PolicyCondition]
    exceptions: list[PolicyCondition]


class WaitingCall(BaseModel):
    """A call that needed a person. "used": it was approved, and it has happened."""

    id: UUID
    tool: str
    effect: Effect
    arguments: str  # as JSON, with a sign in place of each piece of personal data
    why: str  # the name of the rule. Empty: the tool is marked so
    asked_by: str | None  # None: an application did
    is_mine: bool  # whoever is asking wanted this call, so somebody else decides
    application: str
    request_id: str
    status: CallStatus
    created_at: datetime
    ends_at: datetime
    decided_by: str | None
    decided_at: datetime | None
    reason: str


LIST_RULES = """
SELECT id, name, covers, chosen_teams, outcome, tools, effects, arguments, only_for, exceptions
FROM control.tool_rules WHERE team_id = :team_id ORDER BY name
"""
LIST_COMPANY_RULES = "SELECT * FROM control.company_tool_rules(:team_id)"
ADD_RULE = """
INSERT INTO control.tool_rules (
  team_id, name, covers, chosen_teams, outcome, tools, effects, arguments, only_for, exceptions
) VALUES (
  :team_id, :name, :covers, :chosen_teams, :outcome, :tools, :effects, :arguments, :only_for, :exceptions
) RETURNING id
"""
CHANGE_RULE = """
UPDATE control.tool_rules SET name = :name, covers = :covers, chosen_teams = :chosen_teams, outcome = :outcome,
  tools = :tools, effects = :effects, arguments = :arguments, only_for = :only_for, exceptions = :exceptions
WHERE id = :id AND team_id = :team_id
"""
REMOVE_RULE = "DELETE FROM control.tool_rules WHERE id = :id AND team_id = :team_id"

# sees_all: whoever decides. The others see what they wanted themselves.
LIST_CALLS = """
SELECT id, tool, effect, arguments, why, control.name_of('person', person_id) AS asked_by,
  person_id IS NOT DISTINCT FROM :person_id AS is_mine, application, request_id, status, created_at,
  ends_at, control.name_of('person', decided_by) AS decided_by, decided_at, reason
FROM control.tool_calls
WHERE team_id = :team_id AND (:sees_all OR person_id = :person_id)
  AND (status <> 'waiting' OR ends_at > now())
ORDER BY status = 'waiting' DESC, created_at DESC
LIMIT 100
"""
LOCK_CALL = """
SELECT tool, person_id, status = 'waiting' AND ends_at > now() AS is_waiting
FROM control.tool_calls WHERE id = :id AND team_id = :team_id
"""
# Whoever refuses is heard for an hour. After that the same call can be asked for again.
DECIDE = """
UPDATE control.tool_calls SET status = :status, reason = :reason, decided_by = :person_id, decided_at = now(),
  ends_at = now() + CASE WHEN :status = 'approved' THEN interval '1 day' ELSE interval '1 hour' END
WHERE id = :id AND team_id = :team_id AND status = 'waiting' AND ends_at > now()
RETURNING id
"""

# An approval counts once: whoever takes it changes it in the same moment.
TAKE_APPROVAL = """
UPDATE control.tool_calls SET status = 'used'
WHERE id = (
  SELECT id FROM control.tool_calls
  WHERE team_id = :team_id AND fingerprint = :fingerprint AND status = 'approved' AND ends_at > now()
  ORDER BY decided_at LIMIT 1 FOR UPDATE SKIP LOCKED
) RETURNING id
"""
FIND_CALL = """
SELECT id, status, reason FROM control.tool_calls
WHERE team_id = :team_id AND fingerprint = :fingerprint AND status IN ('waiting', 'refused') AND ends_at > now()
ORDER BY status = 'waiting' DESC, created_at DESC LIMIT 1
"""
FORGET_UNDECIDED = """
DELETE FROM control.tool_calls
WHERE team_id = :team_id AND fingerprint = :fingerprint AND status = 'waiting' AND ends_at <= now()
"""
ADD_CALL = """
INSERT INTO control.tool_calls (
  team_id, fingerprint, tool_id, tool, effect, arguments, why, person_id, application, request_id
) VALUES (
  :team_id, :fingerprint, :tool_id, :tool, :effect, :arguments, :why, :person_id, :application, :request_id
) ON CONFLICT (team_id, fingerprint) WHERE status = 'waiting' DO NOTHING
"""


async def list_rules(connection: AsyncConnection, team_id: UUID) -> list[ToolRule]:
    rows = await connection.execute(text(LIST_RULES), {"team_id": team_id})
    return [ToolRule(**row) for row in rows.mappings()]


async def list_company_rules(connection: AsyncConnection, team_id: UUID) -> list[CompanyToolRule]:
    rows = await connection.execute(text(LIST_COMPANY_RULES), {"team_id": team_id})
    return [CompanyToolRule(**row) for row in rows.mappings()]


async def add_rule(connection: AsyncConnection, team_id: UUID, rule: NewToolRule) -> UUID:
    rule_id: UUID = (await connection.execute(text(ADD_RULE), values_of(team_id, rule))).scalar_one()
    return rule_id


async def change_rule(connection: AsyncConnection, team_id: UUID, rule_id: UUID, rule: NewToolRule) -> None:
    await connection.execute(text(CHANGE_RULE), {"id": rule_id, **values_of(team_id, rule)})


async def remove_rule(connection: AsyncConnection, team_id: UUID, rule_id: UUID) -> None:
    await connection.execute(text(REMOVE_RULE), {"id": rule_id, "team_id": team_id})


def values_of(team_id: UUID, rule: NewToolRule) -> dict[str, object]:
    return {
        **vars(rule),
        "team_id": team_id,
        "arguments": json.dumps([condition.model_dump(by_alias=True) for condition in rule.arguments]),
        "only_for": json.dumps(to_store(rule.only_for)),
        "exceptions": json.dumps(to_store(rule.exceptions)),
    }


@dataclass(frozen=True)
class CallToDecide:
    tool: str
    person_id: UUID | None
    is_waiting: bool


async def list_calls(
    connection: AsyncConnection, team_id: UUID, person_id: UUID, *, sees_all: bool
) -> list[WaitingCall]:
    """Those that wait come first, then the newest."""
    values = {"team_id": team_id, "person_id": person_id, "sees_all": sees_all}
    rows = await connection.execute(text(LIST_CALLS), values)
    return [WaitingCall(**row) for row in rows.mappings()]


async def find_call(connection: AsyncConnection, team_id: UUID, call_id: UUID) -> CallToDecide | None:
    row = (await connection.execute(text(LOCK_CALL), {"id": call_id, "team_id": team_id})).mappings().one_or_none()
    return None if row is None else CallToDecide(**row)


async def decide(
    connection: AsyncConnection, team_id: UUID, call_id: UUID, person_id: UUID, *, is_approved: bool, reason: str
) -> bool:
    """False: somebody else was quicker."""
    status = "approved" if is_approved else "refused"
    values = {"id": call_id, "team_id": team_id, "person_id": person_id, "status": status, "reason": reason}
    return (await connection.execute(text(DECIDE), values)).one_or_none() is not None


async def take_approval(connection: AsyncConnection, call: AskedCall) -> UUID | None:
    """None: there is none for exactly this call."""
    taken: UUID | None = (await connection.execute(text(TAKE_APPROVAL), key_of(call))).scalar_one_or_none()
    return taken


async def find_same_call(connection: AsyncConnection, call: AskedCall) -> CallAnswer | None:
    """One that waits, or that somebody has just refused."""
    row = (await connection.execute(text(FIND_CALL), key_of(call))).mappings().one_or_none()
    return None if row is None else CallAnswer(**row)


async def add_call(connection: AsyncConnection, call: AskedCall) -> None:
    await connection.execute(text(FORGET_UNDECIDED), key_of(call))
    await connection.execute(text(ADD_CALL), call.model_dump())


def key_of(call: AskedCall) -> dict[str, object]:
    return {"team_id": call.team_id, "fingerprint": call.fingerprint}
