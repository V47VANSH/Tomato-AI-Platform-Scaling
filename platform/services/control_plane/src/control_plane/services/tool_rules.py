"""Which calls of tools need a person, and what that person decides (docs/decisions/0056-approval-of-calls-v1.md)."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncEngine

from control_plane.domain.checks import to_store
from control_plane.domain.permissions import Permission
from control_plane.domain.problems import Conflict, Invalid, NeedsSecondPerson, NotFound
from control_plane.domain.tool_rules import AskedCall, CallAnswer
from control_plane.repositories import tool_rules as rows
from control_plane.repositories.tool_rules import NewToolRule, ToolRule
from control_plane.services.visit import Visit


async def create_rule(visit: Visit, wish: NewToolRule) -> UUID:
    await check_rule(visit, wish)
    rule_id = await rows.add_rule(visit.connection, visit.team_id, wish)
    await visit.record("tool.rule_created", "tool_rules", rule_id, after=describe(wish))
    return rule_id


async def change_rule(visit: Visit, rule_id: UUID, wish: NewToolRule) -> None:
    old = await find_rule(visit, rule_id)
    check_may_cover(visit, old.covers)
    await check_rule(visit, wish, except_for=rule_id)
    await rows.change_rule(visit.connection, visit.team_id, rule_id, wish)
    await visit.record("tool.rule_changed", "tool_rules", rule_id, before=describe(old), after=describe(wish))


async def remove_rule(visit: Visit, rule_id: UUID) -> None:
    old = await find_rule(visit, rule_id)
    check_may_cover(visit, old.covers)
    await rows.remove_rule(visit.connection, visit.team_id, rule_id)
    await visit.record("tool.rule_removed", "tool_rules", rule_id, before=describe(old))


async def find_rule(visit: Visit, rule_id: UUID) -> ToolRule:
    for rule in await rows.list_rules(visit.connection, visit.team_id):
        if rule.id == rule_id:
            return rule
    raise NotFound("Your team has no such rule.")


async def check_rule(visit: Visit, wish: NewToolRule, except_for: UUID | None = None) -> None:
    check_may_cover(visit, wish.covers)
    if (wish.covers == "chosen") != bool(wish.chosen_teams):
        raise Invalid("Choose the teams that the rule is for, or let it count for all.")
    for rule in await rows.list_rules(visit.connection, visit.team_id):
        if rule.name == wish.name and rule.id != except_for:
            raise Conflict(f'There is a rule with the name "{wish.name}" already.')


def check_may_cover(visit: Visit, covers: str) -> None:
    if covers != "own":
        visit.access.check(Permission.PLATFORM_GUARDRAILS_MANAGE)


def describe(rule: NewToolRule | ToolRule) -> dict[str, object]:
    """Only what is set, so that the audit log can be read."""
    described: dict[str, object] = {
        "name": rule.name,
        "outcome": rule.outcome,
        "covers": rule.covers,
        "chosen_teams": [str(team) for team in rule.chosen_teams],
        "tools": rule.tools,
        "effects": rule.effects,
        "arguments": [condition.model_dump(by_alias=True) for condition in rule.arguments],
        "only_for": to_store(rule.only_for),
        "exceptions": to_store(rule.exceptions),
    }
    return {name: value for name, value in described.items() if value != []}


async def decide(visit: Visit, call_id: UUID, *, is_approved: bool, reason: str) -> None:
    """The same call can then happen once, or is refused for the next hour."""
    call = await rows.find_call(visit.connection, visit.team_id, call_id)
    if call is None:
        raise NotFound("There is no such call.")
    if call.person_id == visit.person.id:
        raise NeedsSecondPerson("You want this call yourself, so somebody else has to decide.")
    is_decided = call.is_waiting and await rows.decide(
        visit.connection, visit.team_id, call_id, visit.person.id, is_approved=is_approved, reason=reason
    )
    if not is_decided:
        raise Conflict("Somebody has decided about this call already, or it has waited for more than a day.")
    action = "tool.call_approved" if is_approved else "tool.call_refused"
    await visit.record(action, "tool_calls", call_id, after={"tool": call.tool, "reason": reason})


class WaitingCalls:
    """For the gateway, which asks here before a call that needs a person."""

    def __init__(self, platform: AsyncEngine) -> None:
        self._platform = platform

    async def ask(self, call: AskedCall) -> CallAnswer:
        async with self._platform.begin() as connection:
            if (approved := await rows.take_approval(connection, call)) is not None:
                return CallAnswer(id=approved, status="approved")
            if (known := await rows.find_same_call(connection, call)) is not None:
                return known
            await rows.add_call(connection, call)
            waiting = await rows.find_same_call(connection, call)
        if waiting is None:  # somebody decided in this very moment
            return await self.ask(call)
        return waiting
