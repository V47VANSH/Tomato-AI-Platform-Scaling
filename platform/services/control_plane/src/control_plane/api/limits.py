"""Limits, alerts, and the channels that hear about them."""

from typing import Annotated, Self
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field, SecretStr, model_validator

from control_plane.api.forms import Created, MicroRupees, Name, Tokens
from control_plane.api.team_access import TeamRules
from control_plane.domain.checks import Covers, LimitConditions
from control_plane.domain.limits import ChannelKind, Counted, LimitPeriod
from control_plane.domain.permissions import Permission
from control_plane.repositories import alerts as alert_rows
from control_plane.repositories import limits as rows
from control_plane.repositories.limits import NewLimit
from control_plane.services import limits
from control_plane.services.alerts import AlertChannels
from control_plane.services.visit import Visit


class LimitForm(BaseModel):
    name: Name
    covers: Covers = "own"  # the others are for the Platform team
    chosen_teams: Annotated[list[UUID], Field(max_length=200)] = []
    for_each: Counted
    period: LimitPeriod
    limit_micro_inr: MicroRupees | None = None
    limit_tokens: Tokens | None = None
    limit_requests: Tokens | None = None
    only_warns: bool = False
    only_for: LimitConditions = []  # all of them must hold
    exceptions: LimitConditions = []  # one of them is enough

    @model_validator(mode="after")
    def limits_something(self) -> Self:
        if self.limit_micro_inr is None and self.limit_tokens is None and self.limit_requests is None:
            raise ValueError("A limit needs an amount in rupees, in tokens or in requests.")
        return self

    def as_wish(self) -> NewLimit:
        return NewLimit(**{name: getattr(self, name) for name in type(self).model_fields})


class LimitsOfTeam(BaseModel):
    own: list[rows.Limit]
    companys: list[rows.CompanyLimit]  # that count for this team, and that it cannot change


class ChannelForm(BaseModel):
    name: Name
    kind: ChannelKind
    address: Annotated[SecretStr, Field(min_length=1, max_length=2000)]


def create_router(rules: TeamRules, channels: AlertChannels) -> APIRouter:
    router = APIRouter(prefix="/api/teams/{team_id}", tags=["limits"])
    may_edit = rules.may(Permission.BUDGETS_EDIT)

    @router.get("/limits")
    async def list_limits(visit: Annotated[Visit, rules.may_look]) -> LimitsOfTeam:
        """Who has used how much is only there for who may see the usage of the team."""
        may_see = visit.access.allows(Permission.USAGE_READ) or visit.access.allows(Permission.PLATFORM_USAGE_READ)
        return LimitsOfTeam(
            own=await rows.list_limits(visit.connection, visit.team_id, with_use=may_see),
            companys=await rows.list_company_limits(visit.connection, visit.team_id),
        )

    @router.get("/my-limits")
    async def list_my_limits(visit: Annotated[Visit, rules.may_belong]) -> list[rows.OwnLimit]:
        """The limits for each person, with what I have used."""
        return await rows.list_limits_of_person(visit.connection, visit.team_id, visit.person.id)

    @router.post("/limits", status_code=201)
    async def create_limit(visit: Annotated[Visit, may_edit], form: LimitForm) -> Created:
        """A limit for other teams also needs platform.budget_caps.manage."""
        return Created(id=await limits.create_limit(visit, form.as_wish()))

    @router.put("/limits/{limit_id}", status_code=204)
    async def change_limit(visit: Annotated[Visit, may_edit], limit_id: UUID, form: LimitForm) -> None:
        await limits.change_limit(visit, limit_id, form.as_wish())

    @router.delete("/limits/{limit_id}", status_code=204)
    async def remove_limit(visit: Annotated[Visit, may_edit], limit_id: UUID) -> None:
        await limits.remove_limit(visit, limit_id)

    @router.get("/alerts")
    async def list_alerts(visit: Annotated[Visit, rules.may_see_usage]) -> list[alert_rows.Alert]:
        """The newest 50: who has used 75, 90, 95 or 100 percent."""
        return await alert_rows.list_alerts(visit.connection, visit.team_id)

    @router.get("/alert-channels")
    async def list_channels(visit: Annotated[Visit, rules.may_look]) -> list[alert_rows.AlertChannel]:
        return await alert_rows.list_channels(visit.connection, visit.team_id)

    @router.post("/alert-channels", status_code=201)
    async def add_channel(visit: Annotated[Visit, may_edit], form: ChannelForm) -> Created:
        """The address is a secret, and nobody can read it here again."""
        return Created(id=await channels.add(visit, form.name, form.kind, form.address.get_secret_value()))

    @router.post("/alert-channels/{channel_id}/test", status_code=204)
    async def test_channel(visit: Annotated[Visit, may_edit], channel_id: UUID) -> None:
        await channels.try_out(visit, channel_id)

    @router.delete("/alert-channels/{channel_id}", status_code=204)
    async def remove_channel(visit: Annotated[Visit, may_edit], channel_id: UUID) -> None:
        await channels.remove(visit, channel_id)

    return router
