"""The gateway for tools. It alone opens keys and connects to tool servers, so we ask it to look at one for us."""

import httpx2
from pydantic import ValidationError

from control_plane.domain.problems import Unavailable
from control_plane.domain.tools import Look
from control_plane.repositories.tool_servers import SealedKeys

LONGEST_WAIT_SECONDS = 25  # the gateway itself gives up earlier, and says why
AWAY = "The gateway for tools cannot be reached right now. Please try again in a minute."


class ToolGateway:
    def __init__(self, http: httpx2.AsyncClient, token: str) -> None:
        """http: a client whose base address is that of the gateway for tools."""
        self._http = http
        self._headers = {"Authorization": f"Bearer {token}"}

    async def look(self, url: str, keys: SealedKeys) -> Look:
        question = {"url": url, "credential_sealed": keys.credential, "headers_sealed": keys.headers}
        try:
            answer = await self._http.post("/internal/look", json=question, headers=self._headers)
            answer.raise_for_status()
            return Look.model_validate_json(answer.content)
        except (httpx2.HTTPError, ValidationError) as error:
            raise Unavailable(AWAY) from error


def connect_tool_gateway(address: str) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(base_url=address, timeout=LONGEST_WAIT_SECONDS, trust_env=False)
