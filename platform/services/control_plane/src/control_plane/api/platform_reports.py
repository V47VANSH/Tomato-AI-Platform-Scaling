"""For the tool gateway: the numbers that somebody's report key may show.

The gateway hands on the key itself. So it can never ask in the name of somebody whose key it has not seen, and the
right to see numbers is checked here, with the same code as for the console.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, SecretStr

from control_plane.api.person_access import read_access
from control_plane.api.service_access import ServiceAccess
from control_plane.database.connection import Database
from control_plane.domain.keys import hash_key
from control_plane.domain.people import Session, SignedIn
from control_plane.domain.permissions import Permission
from control_plane.domain.platform_reports import Report
from control_plane.domain.problems import NotSignedIn, Problem
from control_plane.repositories.keys import find_report_key
from control_plane.repositories.people import PLATFORM_TEAM, set_identity
from control_plane.services.platform_reports import answer
from control_plane.services.visit import Visit


class ReportCall(BaseModel):
    key: SecretStr
    report: Report
    arguments: dict[str, Any]  # as a model wrote them


class ReportAnswer(BaseModel):
    text: str  # for a model to read
    is_mistake: bool = False


@asynccontextmanager
async def open_with_key(database: Database, secret: str) -> AsyncIterator[Visit]:
    """As if the owner of the key had opened the console in this moment."""
    async with database.snapshot.connect() as connection:
        key = await find_report_key(connection, hash_key(secret))
    if key is None:
        raise NotSignedIn("This key does not work any more. Its owner can make a new one in the console.")
    now = datetime.now(UTC)
    owner = SignedIn(key.owner_id, "", Session(key.id, now, now))  # a key goes on when its owner signs out
    is_platform = key.team_id == PLATFORM_TEAM
    engine, traces = (database.platform, database.all_traces) if is_platform else (database.team, database.team_traces)
    async with engine.begin() as connection:
        await set_identity(connection, key.team_id, owner.id)
        access = await read_access(connection, owner, key.team_id)
        if access is None:
            raise NotSignedIn("The owner of this key does not belong to its team any more.")
        access.check(Permission.REPORT_KEYS_CREATE)
        access.check(Permission.PLATFORM_USAGE_READ if is_platform else Permission.USAGE_READ)
        yield Visit(connection, owner, access, log=key.team_id, traces=traces)


def create_internal_router(database: Database, access: ServiceAccess) -> APIRouter:
    router = APIRouter(dependencies=[Depends(access.only("gateway"))])

    @router.post("/internal/reports")
    async def read_report(call: ReportCall) -> ReportAnswer:
        """A mistake is an answer too: the model reads it, and can ask better."""
        try:
            async with open_with_key(database, call.key.get_secret_value()) as visit:
                return ReportAnswer(text=await answer(visit, call.report, call.arguments))
        except Problem as problem:
            return ReportAnswer(text=str(problem), is_mistake=True)

    return router
