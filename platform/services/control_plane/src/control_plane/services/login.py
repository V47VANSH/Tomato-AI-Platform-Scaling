"""Who is asking? Finds out from the login token alone, without asking anybody (docs/decisions/0025)."""

import asyncio
import logging
import time
from collections.abc import Callable
from typing import Protocol

import jwt

from control_plane.domain.login_token import PLEASE_SIGN_IN, read_key_id, read_token
from control_plane.domain.people import SignedIn
from control_plane.domain.problems import NotSignedIn, Unavailable

logger = logging.getLogger(__name__)

# A key that the login service has withdrawn must stop working here too.
READ_AGAIN_AFTER_SECONDS = 600
# Anybody can invent a token that names an unknown key. That must not make us ask the login service every time.
ASK_AT_MOST_EVERY_SECONDS = 10


class Keys(Protocol):
    async def read_keys(self) -> dict[str, jwt.PyJWK]: ...


class Login:
    def __init__(self, service: Keys | None, issuer: str, clock: Callable[[], float] = time.monotonic) -> None:
        """service: None if no login service is set up. Then nobody can sign in, and everything else works."""
        self._service = service
        self._issuer = issuer
        self._clock = clock
        self._keys: dict[str, jwt.PyJWK] = {}
        self._read_at = self._asked_at = float("-inf")
        self._one_at_a_time = asyncio.Lock()

    async def identify(self, authorization: str) -> SignedIn:
        """authorization: "Bearer <token>". Raises NotSignedIn, or Unavailable if we cannot tell."""
        if self._service is None:
            raise Unavailable("No login service is set up. Fill in SUPABASE_URL, as .env.example explains.")
        kind, _, token = authorization.partition(" ")
        if kind.lower() != "bearer":
            raise NotSignedIn(PLEASE_SIGN_IN)
        key = await self._find_key(self._service, read_key_id(token))
        return read_token(token, key, self._issuer)

    async def _find_key(self, service: Keys, key_id: str) -> jwt.PyJWK:
        known = self._keys.get(key_id)
        if known and (not self._is_time_to_read_again() or self._one_at_a_time.locked()):
            return known  # also while somebody else is reading them again
        async with self._one_at_a_time:
            if self._keys.get(key_id) is None or self._is_time_to_read_again():
                await self._read_keys(service)
        found = self._keys.get(key_id)
        if found:
            return found
        if self._read_at < self._asked_at:
            # It may be a good token. "Please sign in again" would send people round in a circle.
            raise Unavailable("Your login cannot be checked right now. Please try again in a minute.")
        raise NotSignedIn(PLEASE_SIGN_IN)

    def _is_time_to_read_again(self) -> bool:
        return self._clock() - self._read_at >= READ_AGAIN_AFTER_SECONDS

    async def _read_keys(self, service: Keys) -> None:
        """If the login service is away, the keys that we have stay. Who is signed in can go on working."""
        now = self._clock()
        if now - self._asked_at < ASK_AT_MOST_EVERY_SECONDS:
            return
        self._asked_at = now
        try:
            self._keys = await service.read_keys()
            self._read_at = now
        except Unavailable:
            logger.warning("the keys of the login service cannot be read")
