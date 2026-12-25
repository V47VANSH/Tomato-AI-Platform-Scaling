"""Applications: who answers for them, and switching all keys of one off together."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection

from control_plane.domain.permissions import Permission
from control_plane.domain.problems import Conflict, Invalid, NotFound
from control_plane.domain.provider_accounts import DataLevel
from control_plane.repositories import applications as rows
from control_plane.repositories import members
from control_plane.repositories.applications import Application
from control_plane.repositories.audit import Actor, record
from control_plane.services.visit import Visit

# Whoever may only make applications can say that one is more sensitive, and not that it is less. Without a choice a
# request counts as internal, but its caller may say that it is public.
STRICTNESS: dict[DataLevel | None, int] = {"public": 0, None: 1, "internal": 2, "confidential": 3, "restricted": 4}


async def create_application(visit: Visit, name: str, description: str, owner_id: UUID | None) -> UUID:
    await check_owner(visit, owner_id)
    application_id = await rows.add_application(
        visit.connection, visit.team_id, name, description, owner_id, visit.person.id
    )
    if application_id is None:
        raise Conflict(f'This team has an application "{name}" already.')
    after = {"name": name, "description": description, "owner_id": owner_id}
    await visit.record("application.created", "applications", application_id, after=after)
    return application_id


async def change_application(
    visit: Visit,
    application_id: UUID,
    description: str,
    owner_id: UUID | None,
    *,
    is_disabled: bool,
    is_limited: bool,
    data_level: DataLevel | None,
) -> None:
    """Its name stays, because costs and traces are found by it. Switched off: its keys stop within a second."""
    old = await find_application(visit, application_id)
    if owner_id != old.owner_id:
        await check_owner(visit, owner_id)
    if is_limited != old.is_limited or STRICTNESS[data_level] < STRICTNESS[old.data_level]:
        visit.access.check(Permission.ACCESS_MANAGE)
    await rows.change_application(
        visit.connection,
        visit.team_id,
        application_id,
        description,
        owner_id,
        is_disabled=is_disabled,
        is_limited=is_limited,
        data_level=data_level,
    )
    before, after = describe(old), describe(await find_application(visit, application_id))
    if after != before:
        await visit.record("application.changed", "applications", application_id, before=before, after=after)


async def set_networks(visit: Visit, application_id: UUID, networks: list[str]) -> None:
    """Its keys stop within a second everywhere else. Empty: they work from everywhere."""
    old = await find_application(visit, application_id)
    if sorted(networks) == sorted(old.networks):
        return
    await rows.set_networks(visit.connection, visit.team_id, application_id, networks)
    before, after = {"name": old.name, "networks": old.networks}, {"name": old.name, "networks": networks}
    await visit.record("application.networks_changed", "applications", application_id, before=before, after=after)


def describe(application: Application) -> dict[str, object]:
    return application.model_dump(include={"name", "description", "owner", "is_disabled", "is_limited", "data_level"})


async def find_application(visit: Visit, application_id: UUID) -> Application:
    application = await rows.find_application(visit.connection, visit.team_id, application_id)
    if application is None:
        raise NotFound("There is no such application in this team.")
    return application


async def check_owner(visit: Visit, owner_id: UUID | None) -> None:
    if owner_id is not None and await members.read_role_of(visit.connection, visit.team_id, owner_id) is None:
        raise Invalid("Only somebody from this team can answer for it.")


async def find_or_make(connection: AsyncConnection, actor: Actor, team_id: UUID, name: str) -> Application:
    """For the terminal and the test hook, where nobody makes the application first."""
    if made := await rows.add_application(connection, team_id, name):
        await record(connection, actor, "application.created", "applications", made, {"name": name}, team_id)
    application = await rows.find_by_name(connection, team_id, name)
    if application is None:
        raise LookupError(f"The application {name} cannot be made")
    return application
