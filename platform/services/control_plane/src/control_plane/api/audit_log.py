"""The audit log of one team, and that of the platform itself. Reading only: nobody can change an entry."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response

from control_plane.api.numbers import A_TABLE, as_file
from control_plane.api.person_access import PersonAccess
from control_plane.api.team_access import TeamRules
from control_plane.domain.permissions import Permission
from control_plane.repositories import audit_log
from control_plane.repositories.audit_log import Check, Page
from control_plane.services.numbers import download_audit_log
from control_plane.services.visit import Visit

OlderThan = Annotated[int | None, Query(ge=1, le=2**62, description="The id of the last entry of the page before")]
Kind = Annotated[str | None, Query(pattern="^[a-z_]{1,40}$", description="Such as key, for key.created")]
Actor = Annotated[UUID | None, Query(description="Only what this person did")]


def create_router(rules: TeamRules, access: PersonAccess) -> APIRouter:
    router = APIRouter(prefix="/api", tags=["audit log"])
    may_look_at_the_platform = access.on_platform(Permission.PLATFORM_SETTINGS_READ)

    @router.get("/teams/{team_id}/audit-log")
    async def read_log(
        visit: Annotated[Visit, rules.may_look], older_than: OlderThan = None, kind: Kind = None, actor: Actor = None
    ) -> Page:
        return await audit_log.read_page(
            visit.connection, visit.team_id, older_than=older_than, kind=kind, actor_id=actor
        )

    @router.get("/teams/{team_id}/downloads/audit-log", responses=A_TABLE, response_class=Response)
    async def download_log(visit: Annotated[Visit, rules.may_look]) -> Response:
        """At most 10,000 entries, the newest."""
        return as_file(await download_audit_log(visit), "audit-log")

    @router.get("/teams/{team_id}/audit-log/check")
    async def check_log(visit: Annotated[Visit, rules.may_look]) -> Check:
        """Whether any entry of this team was changed or removed, worked out anew."""
        return await audit_log.check(visit.connection, visit.team_id)

    @router.get("/platform/audit-log")
    async def read_log_of_the_platform(
        visit: Annotated[Visit, may_look_at_the_platform],
        older_than: OlderThan = None,
        kind: Kind = None,
        actor: Actor = None,
    ) -> Page:
        """What concerns no single team, such as accounts and prices."""
        return await audit_log.read_page(visit.connection, None, older_than=older_than, kind=kind, actor_id=actor)

    @router.get("/platform/audit-log/check")
    async def check_log_of_the_platform(visit: Annotated[Visit, may_look_at_the_platform]) -> Check:
        return await audit_log.check(visit.connection, None)

    return router
