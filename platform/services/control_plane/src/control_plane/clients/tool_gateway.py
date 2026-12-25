"""The gateway for tools. It alone opens keys and connects to tool servers, so we ask it to look at one for us."""

from collections.abc import Mapping

import httpx2
from pydantic import BaseModel, ValidationError

from control_plane.domain.problems import Unavailable
from control_plane.domain.tools import Look, SignInStep
from control_plane.repositories.tool_servers import SealedKeys

LONGEST_WAIT_SECONDS = 25  # the gateway itself gives up earlier, and says why
AWAY = "The gateway for tools cannot be reached right now. Please try again in a minute."


class ToolGateway:
    def __init__(self, http: httpx2.AsyncClient, token: str) -> None:
        """http: a client whose base address is that of the gateway for tools."""
        self._http = http
        self._headers = {"Authorization": f"Bearer {token}"}

    async def look(self, url: str, keys: SealedKeys, sign_in: str | None = None) -> Look:
        """sign_in: of the person who is looking, for a server where everybody signs in themselves."""
        question = {
            "url": url,
            "credential_sealed": keys.credential,
            "headers_sealed": keys.headers,
            "sign_in_sealed": sign_in,
        }
        return await self._ask("/internal/look", question, Look)

    async def begin_sign_in(self, url: str, state: str, client: str | None, console: str) -> SignInStep:
        """console: the address of our console, where people come back to."""
        question = {
            "url": url,
            "state": state,
            "client_sealed": client,
            "return_to": f"{console}/tools/signed-in",
            # The other side reads this page, so it helps only if our console is on the internet.
            "client_document": f"{console}/tools/about-us.json" if console.startswith("https://") else "",
        }
        return await self._ask("/internal/sign-in/begin", question, SignInStep)

    async def finish_sign_in(self, url: str, begun: str, code: str, issuer: str) -> SignInStep:
        question = {"url": url, "begun": begun, "code": code, "issuer": issuer}
        return await self._ask("/internal/sign-in/finish", question, SignInStep)

    async def renew_sign_in(self, url: str, sealed: str) -> SignInStep:
        return await self._ask("/internal/sign-in/renew", {"url": url, "sealed": sealed}, SignInStep)

    async def _ask[Answer: BaseModel](
        self, address: str, question: Mapping[str, str | None], kind: type[Answer]
    ) -> Answer:
        try:
            answer = await self._http.post(address, json=question, headers=self._headers)
            answer.raise_for_status()
            return kind.model_validate_json(answer.content)
        except (httpx2.HTTPError, ValidationError) as error:
            raise Unavailable(AWAY) from error


def connect_tool_gateway(address: str) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(base_url=address, timeout=LONGEST_WAIT_SECONDS, trust_env=False)
