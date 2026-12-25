"""What the Platform team does with other teams. Everything about one team goes into that team's own audit log."""

from uuid import UUID

from control_plane.domain.budgets import Period
from control_plane.domain.problems import Conflict, NeedsSecondPerson, NotFound
from control_plane.repositories import members, people, policies, roles
from control_plane.repositories import teams as rows
from control_plane.services.teams import create_team
from control_plane.services.visit import Visit


async def add_team(visit: Visit, slug: str, name: str) -> UUID:
    if await rows.is_slug_taken(visit.connection, slug):
        raise Conflict(f'"{slug}" is the name of another team or of a provider account already.')
    return await create_team(visit.connection, visit.actor, slug, name)


async def change_team(visit: Visit, team_id: UUID, name: str, *, is_disabled: bool) -> None:
    """The keys of a disabled team stop within a second, and its people do not see it any more. Nothing is deleted."""
    old = await rows.lock_team(visit.connection, team_id)
    if old is None:
        raise NotFound("There is no such team.")
    if is_disabled and team_id == people.PLATFORM_TEAM:
        raise Conflict("The Platform team cannot be disabled.")
    await rows.change_team(visit.connection, team_id, name, is_disabled=is_disabled)
    before, after = {"name": old[0], "is_disabled": old[1]}, {"name": name, "is_disabled": is_disabled}
    await visit.record("team.changed", "teams", team_id, before=before, after=after, team=team_id)


async def assign_admin(visit: Visit, team_id: UUID, person_id: UUID) -> None:
    """A team without a working admin could not help itself. The team's own admins are told (docs/decisions/0015)."""
    if await rows.lock_team(visit.connection, team_id) is None:
        raise NotFound("There is no such team.")
    if not await people.can_sign_in(visit.connection, person_id):
        raise NotFound("There is no such account, or it is disabled.")
    admin = await roles.read_role(visit.connection, await rows.find_admin_role(visit.connection, team_id))
    if team_id == people.PLATFORM_TEAM:
        visit.access.check_may_give(admin.permissions)
    old_id = await members.read_role_of(visit.connection, team_id, person_id)
    if old_id is None:
        await members.add_member(visit.connection, team_id, person_id, admin.id)
        before = None
    else:
        before = {"role": (await roles.read_role(visit.connection, old_id)).name}
        await members.set_role_of(visit.connection, team_id, person_id, admin.id)
    after = {"role": admin.name}
    await visit.record("member.admin_assigned", "team_members", person_id, before=before, after=after, team=team_id)


async def set_cap(visit: Visit, team_id: UUID, period: Period, cap_micro_inr: int) -> None:
    """The first cap, or a lower one. For a bigger one somebody asks and somebody else approves, also here."""
    if await rows.lock_team(visit.connection, team_id) is None:
        raise NotFound("There is no such team.")
    old = await policies.read_budget(visit.connection, team_id, period)
    if old.cap_micro_inr is not None and cap_micro_inr > old.cap_micro_inr:
        raise NeedsSecondPerson("A bigger cap needs a request from the team, and somebody else who approves it.")
    await policies.set_cap(visit.connection, team_id, period, cap_micro_inr)
    before, after = {"cap_micro_inr": old.cap_micro_inr}, {"cap_micro_inr": cap_micro_inr}
    await visit.record("budget.cap_set", "budgets", period, before=before, after=after, team=team_id)
