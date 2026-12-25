"""Servers outside our network that somebody types in: where they may be, and how their keys are kept.

Provider accounts and tool servers share these rules.
"""

import json
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass

from control_plane.domain.addresses import NetworkAddress, check_found, read_endpoint
from control_plane.domain.sealing import seal_credential

type LookUp = Callable[[str, int], Awaitable[Sequence[NetworkAddress]]]


@dataclass(frozen=True)
class Secrets:
    """None: as before, so a new account has none. Empty: remove what we have."""

    credential: str | None
    headers: Mapping[str, str] | None

    def describe(self) -> dict[str, object]:
        """For the audit log, which never contains a key. Only what was changed."""
        changed: dict[str, object] = {}
        if self.credential is not None:
            changed["has_credential"] = self.credential != ""
        if self.headers is not None:
            changed["header_names"] = sorted(self.headers)
        return changed


@dataclass(frozen=True)
class OurClient:
    """Who we are at a place where people sign in, if somebody had to register us there."""

    id: str  # empty: remove what we have
    secret: str  # empty: it needs none


class Outside:
    def __init__(self, sealing_key: bytes, look_up: LookUp, *, allows_private: bool) -> None:
        """look_up: finds the addresses of a name. allows_private: only for development."""
        self._sealing_key = sealing_key
        self._look_up = look_up
        self._allows_private = allows_private

    async def check_address(self, address: str) -> str:
        """Return it in the form that the gateway expects."""
        endpoint = read_endpoint(address, allows_private=self._allows_private)
        found = await self._look_up(endpoint.host, endpoint.port)
        check_found(found, allows_private=self._allows_private)
        return endpoint.address

    def seal(self, credential: str | None, address: str) -> str | None:
        return seal_credential(self._sealing_key, credential, address) if credential else None

    def seal_client(self, client: OurClient | None, address: str) -> str | None:
        """The gateway opens it in gateway/internal/tools/signin.go."""
        text = json.dumps({"id": client.id, "secret": client.secret}) if client and client.id else None
        return self.seal(text, f"sign-in client {address}")

    def seal_headers(self, headers: Mapping[str, str] | None, address: str) -> str | None:
        return self.seal(json.dumps(dict(headers)) if headers else None, address)
