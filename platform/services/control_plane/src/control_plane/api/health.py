"""How the parts of the platform are."""

from fastapi import APIRouter

from control_plane.api.person_access import PersonAccess
from control_plane.domain.permissions import Permission
from control_plane.services.health import Health, HealthCheck


def create_router(access: PersonAccess, check: HealthCheck) -> APIRouter:
    router = APIRouter(prefix="/api/platform/health", tags=["platform"])

    @router.get("", dependencies=[access.on_platform(Permission.PLATFORM_SETTINGS_READ)])
    async def show_health() -> Health:
        """Asks every part now. At most a few seconds."""
        return await check.look()

    return router
