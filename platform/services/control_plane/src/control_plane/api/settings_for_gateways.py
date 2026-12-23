"""GET /internal/settings: "is there something newer than what I have?" """

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Response

from control_plane.api.service_access import ServiceAccess
from control_plane.services.gateway_settings import GatewaySettings


def create_router(settings: GatewaySettings, access: ServiceAccess) -> APIRouter:
    router = APIRouter(dependencies=[Depends(access.only("gateway"))])

    # HTTP has a usual way to ask this: the caller names its version in If-None-Match, and 304 means "nothing newer".
    @router.get("/internal/settings")
    async def give_settings(if_none_match: Annotated[str, Header()] = "") -> Response:
        version = await settings.read_version()
        if if_none_match == f'"{version}"':
            return Response(status_code=304)
        newest = await settings.get_newest()
        return Response(newest.document, media_type="application/json", headers={"ETag": f'"{newest.version}"'})

    return router
