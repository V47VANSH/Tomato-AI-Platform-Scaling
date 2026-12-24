"""The pass: for five minutes it proves who somebody is and in which team, so the playground needs no API key.

It does not say what they may do. The gateway knows that itself, so a lost role counts at once (docs/decisions/0025). It
checks a pass in gateway/internal/auth/pass.go, and both are tested with contracts/pass.v1.example.json.
"""

import base64
from datetime import datetime, timedelta
from uuid import UUID

import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from control_plane.domain.sealing import name_key, read_one_key

LASTS = timedelta(minutes=5)

# Every JSON Web Token names its kind. With one of our own, nobody can take a login token for a pass or the other way
# round, and the passes that customers will get stay apart too.
KIND = "tomato-pass+jwt"


class PassKeys:
    """The keys that sign passes. Without any, nobody gets one, and everything else works."""

    def __init__(self, text: str) -> None:
        """text: 32 random bytes as base64. To make one:  openssl rand -base64 32

        While a key is replaced there are two, with a comma between them. The first one signs, and gateways accept both.
        """
        parts = text.split(",") if text else []
        self._keys = [Ed25519PrivateKey.from_private_bytes(read_one_key(part)) for part in parts]

    @property
    def can_sign(self) -> bool:
        return bool(self._keys)

    def describe(self) -> list[dict[str, str]]:
        """For the gateways: enough to check a pass, and not enough to make one."""
        halves = [key.public_key().public_bytes_raw() for key in self._keys]
        return [{"id": name_key(half), "public_key": base64.b64encode(half).decode()} for half in halves]

    def issue(self, person_id: UUID, team_id: UUID, now: datetime) -> str:
        claims = {"sub": str(person_id), "team": str(team_id), "iat": now, "exp": now + LASTS}
        header = {"typ": KIND, "kid": self.describe()[0]["id"]}
        return jwt.encode(claims, self._keys[0], algorithm="EdDSA", headers=header)
