"""All settings of a team as one file."""

from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel

from control_plane.api.team_access import TeamRules
from control_plane.services.visit import Visit
from control_plane.settings_file.document import SettingsFile
from control_plane.settings_file.service import SettingsReport, bring_in, take_out


class NewSettings(BaseModel):
    settings: SettingsFile
    removes_others: bool = False  # what is not in the file goes away, in those parts that the file has


def create_router(rules: TeamRules) -> APIRouter:
    """Who may bring in what is asked for each item, because each kind has a right of its own."""
    router = APIRouter(prefix="/api/teams/{team_id}/settings-file", tags=["settings as a file"])

    @router.get("")
    async def take_settings_out(visit: Annotated[Visit, rules.may_look]) -> SettingsFile:
        """Without any key or secret."""
        return await take_out(visit)

    @router.post("/check")
    async def check_settings(visit: Annotated[Visit, rules.may_belong], form: NewSettings) -> SettingsReport:
        """What would change. Nothing does."""
        return await bring_in(visit, form.settings, removes_others=form.removes_others, only_checks=True)

    @router.post("")
    async def bring_settings_in(visit: Annotated[Visit, rules.may_belong], form: NewSettings) -> SettingsReport:
        """All of it or, if there is any trouble, nothing."""
        return await bring_in(visit, form.settings, removes_others=form.removes_others, only_checks=False)

    return router
