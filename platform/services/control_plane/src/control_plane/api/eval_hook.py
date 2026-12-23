"""POST /internal/eval/team: the gateway passes on what an evaluator sent to POST /api/eval/team."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from control_plane.api.service_access import ServiceAccess
from control_plane.domain.eval_team import EvalTeamWish, TooManyTeams
from control_plane.services.eval_teams import EvalTeams


def create_router(eval_teams: EvalTeams, access: ServiceAccess) -> APIRouter:
    router = APIRouter(dependencies=[Depends(access.only("gateway"))])

    # The body is read by hand: it may be missing, and an error must say in one sentence what is wrong.
    @router.post("/internal/eval/team")
    async def create_team(request: Request, x_caller_address: Annotated[str, Header()]) -> JSONResponse:
        try:
            wish = EvalTeamWish.model_validate_json(await request.body() or b"{}")
        except ValidationError as error:
            return JSONResponse(describe(error), status_code=400)
        try:
            key = await eval_teams.create(wish, x_caller_address)
        except TooManyTeams as refusal:
            return JSONResponse(
                {"message": refusal.reason, "field": None},
                status_code=429,
                headers={"Retry-After": str(refusal.retry_after_seconds)},
            )
        return JSONResponse({"api_key": key}, headers={"Cache-Control": "no-store"})

    return router


def describe(error: ValidationError) -> dict[str, str | None]:
    """Name the first wrong field, without repeating what the caller wrote."""
    first = error.errors(include_url=False, include_context=False, include_input=False)[0]
    field = str(first["loc"][0]) if first["loc"] else None
    return {"message": f"{field or 'The body'}: {first['msg']}", "field": field}
