"""Sends a message to an address that somebody typed in: a chat room, or a program of their own."""

from collections.abc import Mapping

import httpx2

from control_plane.domain.addresses import check_found, read_whole_address
from control_plane.services.provider_accounts import LookUp

LONGEST_WAIT_SECONDS = 5


class Channels:
    def __init__(self, http: httpx2.AsyncClient, look_up: LookUp, *, allows_private: bool) -> None:
        self._http = http
        self._look_up = look_up
        self._allows_private = allows_private

    async def check(self, address: str) -> str:
        """Return the host. The address must lead to the public internet, now and each time that we send."""
        endpoint = read_whole_address(address, allows_private=self._allows_private)
        check_found(await self._look_up(endpoint.host, endpoint.port), allows_private=self._allows_private)
        return endpoint.host

    async def send(self, address: str, message: Mapping[str, object]) -> str:
        """Return what went wrong, or nothing. The words are for people, and never repeat the address."""
        endpoint = read_whole_address(address, allows_private=self._allows_private)
        found = await self._look_up(endpoint.host, endpoint.port)
        check_found(found, allows_private=self._allows_private)
        # To exactly the place that we have checked. A name can lead somewhere else a moment later.
        url = httpx2.URL(address)
        request = self._http.build_request(
            "POST",
            url.copy_with(host=str(found[0])),
            json=dict(message),
            headers={"Host": url.netloc.decode()},
            extensions={"sni_hostname": endpoint.host},
        )
        try:
            answer = await self._http.send(request, stream=True)  # nobody reads what comes back
            await answer.aclose()
        except httpx2.HTTPError:
            return "It cannot be reached."
        return "" if answer.is_success else f"It answered with the status {answer.status_code}."

    async def close(self) -> None:
        await self._http.aclose()


def connect_channels(look_up: LookUp, *, allows_private: bool) -> Channels:
    http = httpx2.AsyncClient(timeout=LONGEST_WAIT_SECONDS, follow_redirects=False, trust_env=False)
    return Channels(http, look_up, allows_private=allows_private)
