"""Takes the settings of a team out as a file, and brings a file in.

Checking a file and applying it are the same work. A check only takes everything back at the end. So a check cannot say
"fine" about something that then fails, and it shows exactly the changes that would happen.
"""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from functools import partial
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text

from control_plane.domain.permissions import Permission
from control_plane.domain.problems import Problem
from control_plane.repositories import kept as kept_rows
from control_plane.repositories import policies as policy_rows
from control_plane.repositories import routes as route_rows
from control_plane.repositories import teams as team_rows
from control_plane.services import kept, policies, routes
from control_plane.services.access import look_as
from control_plane.services.visit import Visit
from control_plane.settings_file.document import SettingsFile
from control_plane.settings_file.parts import PARTS, Part, find_id


class SettingsChange(BaseModel):
    """The same as the entry in the audit log."""

    action: str
    name: str
    before: dict[str, Any] | None
    after: dict[str, Any] | None


class SettingsTrouble(BaseModel):
    """Why one item of the file cannot be applied."""

    part: str
    name: str
    problem: str


class SettingsReport(BaseModel):
    is_applied: bool  # False: it was only a check, or there is trouble. Then nothing has changed
    changes: list[SettingsChange]
    troubles: list[SettingsTrouble]
    not_in_file: list[str]  # what the team has beside it, and keeps


@dataclass(frozen=True)
class WatchedVisit(Visit):
    """Remembers what is written into the audit log."""

    changes: list[SettingsChange] = field(default_factory=list)

    async def record(
        self,
        action: str,
        entity: str,
        entity_id: UUID | str,
        *,
        before: Mapping[str, object] | None = None,
        after: Mapping[str, object] | None = None,
        team: UUID | None = None,
    ) -> None:
        await super().record(action, entity, entity_id, before=before, after=after, team=team)
        name = str((after or {}).get("name") or (before or {}).get("name") or "")
        old, new = (None if one is None else dict(one) for one in (before, after))
        self.changes.append(SettingsChange(action=action, name=name, before=old, after=new))


async def take_out(visit: Visit) -> SettingsFile:
    found: dict[str, Any] = {part.name: [item for _, item in (await part.read(visit)).values()] for part in PARTS}
    # model_construct: what is there now was checked when it was saved. An old item must not stop the whole file.
    return SettingsFile.model_construct(
        team=(await team_rows.read_team(visit.connection, visit.team_id)).slug,
        guardrails=await policy_rows.read_guardrails(visit.connection, visit.team_id),
        default_route=await read_default_route(visit),
        text_days=await kept_rows.read_days(visit.connection, visit.team_id),
        **found,
    )


async def bring_in(visit: Visit, wish: SettingsFile, *, removes_others: bool, only_checks: bool) -> SettingsReport:
    """All or nothing: with one trouble, nothing is changed. removes_others: what is not in the file goes away, in those
    parts that the file has."""
    watched = WatchedVisit(**{name: getattr(visit, name) for name in Visit.__dataclass_fields__})
    work = Work(watched)
    everything = await visit.connection.begin_nested()
    others = [(part, name, item_id) for part in PARTS for name, item_id in await work.bring_in_part(part, wish)]
    await work.bring_in_single_settings(wish)
    if removes_others:
        for part, name, item_id in reversed(others):  # a policy before the group that it uses
            await work.try_one(part.name, name, part.needs, partial(part.remove, watched, item_id))
    if only_checks or work.troubles:
        await everything.rollback()
    else:
        await everything.commit()
    return SettingsReport(
        is_applied=not only_checks and not work.troubles,
        changes=watched.changes,
        troubles=work.troubles,
        not_in_file=[] if removes_others else [f"{part.name}: {name}" for part, name, _ in others],
    )


class Work:
    def __init__(self, visit: WatchedVisit) -> None:
        self._visit = visit
        self.troubles: list[SettingsTrouble] = []

    async def bring_in_part(self, part: Part[Any], wish: SettingsFile) -> list[tuple[str, UUID]]:
        """Return what the team has in this part and the file does not."""
        items = getattr(wish, part.name)
        if items is None:
            return []
        there = await part.read(self._visit)
        for item in items:
            item_id, now = there.pop(item.name, (None, None))
            if item == now:
                continue
            if item_id is None:
                await self.try_one(part.name, item.name, part.needs, partial(part.add, self._visit, item))
            else:
                await self.try_one(part.name, item.name, part.needs, partial(part.change, self._visit, item_id, item))
        return [(name, item_id) for name, (item_id, _) in there.items()]

    async def bring_in_single_settings(self, wish: SettingsFile) -> None:
        visit = self._visit
        guardrails, days, default = wish.guardrails, wish.text_days, wish.default_route
        if guardrails and guardrails != await policy_rows.read_guardrails(visit.connection, visit.team_id):
            work = partial(policies.set_guardrails, visit, guardrails)
            await self.try_one("guardrails", "", Permission.GUARDRAILS_EDIT, work)
        if days is not None and days != await kept_rows.read_days(visit.connection, visit.team_id):
            await self.try_one("text_days", "", Permission.ACCESS_MANAGE, partial(kept.set_days, visit, days))
        if default is not None and default != await read_default_route(visit):
            await self.try_one(
                "default_route", default, Permission.ROUTES_EDIT, partial(self._choose_default_route, default)
            )

    async def _choose_default_route(self, name: str) -> None:
        found = await route_rows.list_routes(self._visit.connection, look_as(self._visit))
        ids = {route.name: route.id for route in found if not route.is_shared}
        await routes.choose_default(self._visit, find_id(ids, name, "route") if name else None)

    async def try_one(self, part: str, name: str, needs: Permission, work: Callable[[], Awaitable[None]]) -> None:
        """One item that fails must not hide what is wrong with the next one."""
        before = len(self._visit.changes)
        one = await self._visit.connection.begin_nested()
        try:
            self._visit.access.check(needs)
            await work()
            # Some rules of the database are only checked at the end. A check of a file has no end, so ask them now.
            await self._visit.connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
            await self._visit.connection.execute(text("SET CONSTRAINTS ALL DEFERRED"))
        except Problem as problem:
            await one.rollback()
            del self._visit.changes[before:]
            self.troubles.append(SettingsTrouble(part=part, name=name, problem=str(problem)))
        else:
            await one.commit()


async def read_default_route(visit: Visit) -> str:
    """Empty: it has none of its own, so it gets the one that all teams share."""
    for route in await route_rows.list_routes(visit.connection, look_as(visit)):
        if route.is_default and not route.is_shared:
            return route.name
    return ""
