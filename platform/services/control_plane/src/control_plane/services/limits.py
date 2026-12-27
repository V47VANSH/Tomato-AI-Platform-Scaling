"""Limits for persons, applications, models, teams and the whole company."""

from uuid import UUID

from control_plane.domain.checks import to_store
from control_plane.domain.permissions import Permission
from control_plane.domain.problems import Conflict, Invalid, NotFound
from control_plane.repositories import limits as rows
from control_plane.repositories.limits import Limit, NewLimit
from control_plane.services.visit import Visit


async def create_limit(visit: Visit, wish: NewLimit) -> UUID:
    await check_limit(visit, wish)
    limit_id = await rows.add_limit(visit.connection, visit.team_id, wish)
    await visit.record("budget.limit_created", "limits", limit_id, after=describe(wish))
    return limit_id


async def change_limit(visit: Visit, limit_id: UUID, wish: NewLimit) -> None:
    old = await find_limit(visit, limit_id)
    check_may_cover(visit, old.covers)
    await check_limit(visit, wish, except_for=limit_id)
    await rows.change_limit(visit.connection, visit.team_id, limit_id, wish)
    await visit.record("budget.limit_changed", "limits", limit_id, before=describe(old), after=describe(wish))


async def remove_limit(visit: Visit, limit_id: UUID) -> None:
    old = await find_limit(visit, limit_id)
    check_may_cover(visit, old.covers)
    await rows.remove_limit(visit.connection, visit.team_id, limit_id)
    await visit.record("budget.limit_removed", "limits", limit_id, before=describe(old))


async def find_limit(visit: Visit, limit_id: UUID) -> Limit:
    for limit in await rows.list_limits(visit.connection, visit.team_id, with_use=False):
        if limit.id == limit_id:
            return limit
    raise NotFound("Your team has no such limit.")


async def check_limit(visit: Visit, wish: NewLimit, except_for: UUID | None = None) -> None:
    check_may_cover(visit, wish.covers)
    if (wish.covers == "chosen") != bool(wish.chosen_teams):
        raise Invalid("Choose the teams that the limit is for, or let it count for all.")
    named = {name for one in [*wish.only_for, *wish.exceptions] if one.about == "provider" for name in one.values}
    # A name that no account has would never count, and nobody would notice.
    if unknown := named - await rows.find_accounts(visit.connection, named):
        raise Invalid(f'Your team sees no provider account called "{min(unknown)}".')
    for limit in await rows.list_limits(visit.connection, visit.team_id, with_use=False):
        if limit.name == wish.name and limit.id != except_for:
            raise Conflict(f'There is a limit with the name "{wish.name}" already.')


def check_may_cover(visit: Visit, covers: str) -> None:
    """A limit for other teams is a cap on their budgets, so it needs the same right."""
    if covers != "own":
        visit.access.check(Permission.PLATFORM_BUDGET_CAPS_MANAGE)


def describe(limit: NewLimit | Limit) -> dict[str, object]:
    """Only what is set, so that the audit log can be read."""
    described: dict[str, object] = {
        "name": limit.name,
        "covers": limit.covers,
        "for_each": limit.for_each,
        "period": limit.period,
        "only_warns": limit.only_warns,
        "chosen_teams": [str(team) for team in limit.chosen_teams],
        "only_for": to_store(limit.only_for),
        "exceptions": to_store(limit.exceptions),
        "limit_micro_inr": limit.limit_micro_inr,
        "limit_tokens": limit.limit_tokens,
        "limit_requests": limit.limit_requests,
    }
    return {name: value for name, value in described.items() if value not in (None, [])}
