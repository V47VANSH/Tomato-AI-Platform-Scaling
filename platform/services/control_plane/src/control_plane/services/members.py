"""Add people to a team, change their role, remove them. The database itself keeps a team's last admin."""

from uuid import UUID

from control_plane.domain.problems import Conflict, NotFound
from control_plane.repositories import members as rows
from control_plane.repositories import roles
from control_plane.repositories.members import Member
from control_plane.repositories.roles import Role
from control_plane.services.visit import Visit


async def list_members(visit: Visit) -> list[Member]:
    members = await rows.list_members(visit.connection, visit.team_id)
    if visit.access.sees_emails:
        return members
    return [member.model_copy(update={"email": None}) for member in members]


async def add_member(visit: Visit, email: str, role_id: UUID) -> UUID:
    role = await find_role_to_give(visit, role_id)
    person_id = await rows.find_person(visit.connection, email)
    if person_id is None:
        raise NotFound("Nobody has an account with this address. The Platform team can create one.")
    if not await rows.add_member(visit.connection, visit.team_id, person_id, role.id):
        raise Conflict("This person belongs to the team already.")
    await visit.record("member.added", "team_members", person_id, after={"role": role.name})
    return person_id


async def change_role(visit: Visit, person_id: UUID, role_id: UUID) -> None:
    old = await find_role_of(visit, person_id)
    visit.access.check_may_change(old.permissions)
    new = await find_role_to_give(visit, role_id)
    if new.id == old.id:
        return
    await rows.set_role_of(visit.connection, visit.team_id, person_id, new.id)
    before, after = {"role": old.name}, {"role": new.name}
    await visit.record("member.role_changed", "team_members", person_id, before=before, after=after)


async def remove_member(visit: Visit, person_id: UUID) -> None:
    """Counts at their next click, and within a second for their own keys."""
    role = await find_role_of(visit, person_id)
    visit.access.check_may_change(role.permissions)
    await rows.remove_member(visit.connection, visit.team_id, person_id)
    await visit.record("member.removed", "team_members", person_id, before={"role": role.name})


async def find_role_to_give(visit: Visit, role_id: UUID) -> Role:
    """A role that fits this team, and allows nothing that the giver may not do."""
    role = await roles.find_role_for_team(visit.connection, visit.team_id, role_id)
    if role is None:
        raise NotFound("There is no such role in this team.")
    visit.access.check_may_give(role.permissions)
    return role


async def find_role_of(visit: Visit, person_id: UUID) -> Role:
    role_id = await rows.read_role_of(visit.connection, visit.team_id, person_id)
    if role_id is None:
        raise NotFound("This person does not belong to the team.")
    return await roles.read_role(visit.connection, role_id)
