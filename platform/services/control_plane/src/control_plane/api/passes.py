"""Passes for the playground. Somebody who is signed in can ask the models of a team without an API key."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel

from control_plane.api.team_access import TeamRules
from control_plane.domain.passes import LASTS, PassKeys
from control_plane.domain.permissions import Permission
from control_plane.domain.problems import Unavailable
from control_plane.services.visit import Visit


class NewPass(BaseModel):
    secret: str  # the gateway takes it in the same place as an API key
    ends_at: datetime


def create_router(rules: TeamRules, keys: PassKeys) -> APIRouter:
    router = APIRouter(prefix="/api/teams/{team_id}", tags=["passes"])

    @router.post("/passes", status_code=201)
    async def issue_pass(visit: Annotated[Visit, rules.may(Permission.DEVELOPMENT_KEYS_CREATE)]) -> NewPass:
        """No entry in the audit log, because nothing changes. Every request with it leaves a trace with their name."""
        if not keys.can_sign:
            raise Unavailable("The playground is switched off. The control plane needs TOMATO_PASS_SIGNING_KEY for it.")
        now = datetime.now(UTC)
        return NewPass(secret=keys.issue(visit.person.id, visit.team_id, now), ends_at=now + LASTS)

    return router
