"""API keys of a team. A new one is shown once, in the answer that creates it."""

from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field

from control_plane.api.forms import Name, PerMinute
from control_plane.api.team_access import TeamRules
from control_plane.domain.keys import LONGEST_REPORT_KEY, PER_MINUTE_OF_A_PERSON, PER_MINUTE_OF_REPORTS
from control_plane.domain.permissions import Permission
from control_plane.repositories import keys as rows
from control_plane.services import key_rules, keys
from control_plane.services.applications import find_application
from control_plane.services.keys import KeyWish
from control_plane.services.members import find_role_to_give
from control_plane.services.visit import Visit


class NewApplicationKey(BaseModel):
    name: Name
    application_id: UUID  # together with the environment, every rupee has a known owner
    environment: Literal["development", "staging", "production"]
    role_id: UUID
    uses: Annotated[set[Literal["models", "tools", "agents", "customer_passes"]], Field(min_length=1)] = {"models"}
    rpm_limit: PerMinute | None = None
    days: Annotated[int, Field(ge=1, le=3650)] | None = None  # None: it works until somebody revokes it


class NewOwnKey(BaseModel):
    name: Name
    days: Annotated[int, Field(ge=1, le=90)] = 30


class NewReportKey(BaseModel):
    name: Name
    days: Annotated[int, Field(ge=1, le=LONGEST_REPORT_KEY)] = LONGEST_REPORT_KEY


class Renewal(BaseModel):
    hours: Annotated[int, Field(ge=0, le=168)] = 24  # that the old key goes on


class KeyForm(BaseModel):
    name: Name
    rpm_limit: PerMinute | None


class NewKey(BaseModel):
    id: UUID
    prefix: str
    secret: str  # shown now and never again


def create_router(rules: TeamRules) -> APIRouter:
    router = APIRouter(prefix="/api/teams/{team_id}", tags=["keys"])
    may_manage = rules.may(Permission.APPLICATION_KEYS_MANAGE)

    async def make(visit: Visit, wish: KeyWish) -> NewKey:
        key_id, key = await keys.create_key(visit.connection, visit.actor, visit.team_id, wish)
        return NewKey(id=key_id, prefix=key.prefix, secret=key.secret)

    @router.get("/keys")
    async def list_keys(visit: Annotated[Visit, rules.may_look]) -> list[rows.Key]:
        return await rows.list_keys(visit.connection, visit.team_id)

    @router.post("/keys", status_code=201)
    async def create_application_key(visit: Annotated[Visit, may_manage], form: NewApplicationKey) -> NewKey:
        role = await find_role_to_give(visit, form.role_id)
        application = await find_application(visit, form.application_id)
        await key_rules.check_key_of_application(visit, application, form.days)
        wish = KeyWish(
            application=application.name,
            application_id=application.id,
            environment=form.environment,
            role_id=role.id,
            name=form.name,
            uses=sorted(form.uses),
            rpm_limit=form.rpm_limit,
            expires_at=None if form.days is None else in_days(form.days),
        )
        return await make(visit, wish)

    @router.put("/keys/{key_id}", status_code=204)
    async def change_key(visit: Annotated[Visit, may_manage], key_id: UUID, form: KeyForm) -> None:
        await keys.change_key(visit, key_id, form.name, form.rpm_limit)

    @router.post("/keys/{key_id}/renewals", status_code=201)
    async def renew_key(visit: Annotated[Visit, may_manage], key_id: UUID, form: Renewal) -> NewKey:
        """A new key that may do the same. The old one goes on for some hours, so that nothing stops meanwhile."""
        new_id, key = await keys.renew_key(visit, key_id, form.hours)
        return NewKey(id=new_id, prefix=key.prefix, secret=key.secret)

    @router.delete("/keys/{key_id}", status_code=204)
    async def revoke_key(visit: Annotated[Visit, may_manage], key_id: UUID) -> None:
        """Also somebody's own key. It stops within a second, and there is no way back."""
        await keys.revoke_key(visit, key_id)

    @router.post("/own-keys", status_code=201)
    async def create_own_key(
        visit: Annotated[Visit, rules.may(Permission.DEVELOPMENT_KEYS_CREATE)], form: NewOwnKey
    ) -> NewKey:
        """For trying things out in one's own code. It has the role of its owner, whatever that is at the moment."""
        await key_rules.check_own_key(visit, form.days)
        wish = KeyWish(
            application="development",
            environment="development",
            role_id=None,
            owner_id=visit.person.id,
            name=form.name,
            uses=("models", "tools", "agents"),  # what the person may do with them, their role says
            rpm_limit=PER_MINUTE_OF_A_PERSON,
            expires_at=in_days(form.days),
        )
        return await make(visit, wish)

    @router.post("/report-keys", status_code=201)
    async def create_report_key(
        visit: Annotated[Visit, rules.may(Permission.REPORT_KEYS_CREATE)], form: NewReportKey
    ) -> NewKey:
        """For one's own assistant. It only reads numbers: those of this team, or in the Platform team those of all."""
        await key_rules.check_own_key(visit, form.days)
        wish = KeyWish(
            application="reports",
            environment="production",
            role_id=None,
            owner_id=visit.person.id,
            name=form.name,
            uses=("reports",),
            rpm_limit=PER_MINUTE_OF_REPORTS,
            expires_at=in_days(form.days) - CLOCK_DIFFERENCE,
        )
        return await make(visit, wish)

    @router.delete("/own-keys/{key_id}", status_code=204)
    async def revoke_own_key(visit: Annotated[Visit, rules.may_belong], key_id: UUID) -> None:
        await keys.revoke_key(visit, key_id, only_own=True)

    return router


# The database counts the 30 days of a report key from its own clock, and from when it began with the request.
CLOCK_DIFFERENCE = timedelta(minutes=1)


def in_days(days: int) -> datetime:
    return datetime.now(UTC) + timedelta(days=days)
