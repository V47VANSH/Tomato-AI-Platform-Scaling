"""What the company asks of new keys."""

from typing import Annotated

from fastapi import APIRouter

from control_plane.api.person_access import PersonAccess
from control_plane.api.team_access import TeamRules
from control_plane.domain.permissions import Permission
from control_plane.repositories import key_rules as rows
from control_plane.repositories.key_rules import KeyRules
from control_plane.services import key_rules
from control_plane.services.visit import Visit


def create_router(rules: TeamRules, access: PersonAccess) -> APIRouter:
    router = APIRouter(prefix="/api", tags=["keys"])

    @router.get("/teams/{team_id}/key-rules")
    async def show_key_rules(visit: Annotated[Visit, rules.may_look]) -> KeyRules:
        """The same for every team."""
        return await rows.read_rules(visit.connection)

    @router.put("/platform/key-rules", status_code=204)
    async def change_key_rules(
        visit: Annotated[Visit, access.on_platform(Permission.PLATFORM_TEAMS_MANAGE)], form: KeyRules
    ) -> None:
        """They count for new keys, and for old ones when they are renewed."""
        await key_rules.change_rules(visit, form)

    return router
