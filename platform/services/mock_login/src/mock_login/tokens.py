"""Login tokens as Supabase makes them: signed with a private key that never leaves this process."""

import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt
from cryptography.hazmat.primitives.asymmetric import ec

from mock_login.accounts import Account, Refusal, Session

ALGORITHM = "ES256"
AUDIENCE = "authenticated"


class Tokens:
    def __init__(self, issuer: str, lifetime: timedelta) -> None:
        self._issuer = issuer
        self.lifetime = lifetime
        self._key = ec.generate_private_key(ec.SECP256R1())
        self._key_id = str(uuid4())

    def make(self, account: Account, session: Session | None = None) -> str:
        """session: None begins a new one, for tests that need no password."""
        now = datetime.now(UTC)
        claims = {
            "iss": self._issuer,
            "sub": str(account.id),
            "aud": AUDIENCE,
            "iat": now,
            "exp": now + self.lifetime,
            "email": account.email,
            "phone": "",
            "role": "authenticated",
            "aal": "aal1",
            "amr": [{"method": "password", "timestamp": int(now.timestamp())}],
            "session_id": str((session or Session(account.id)).id),
            "is_anonymous": False,
            "app_metadata": {"provider": "email", "providers": ["email"]},
            "user_metadata": {"email_verified": True},
        }
        return jwt.encode(claims, self._key, algorithm=ALGORITHM, headers={"kid": self._key_id})

    def read(self, token: str) -> Session:
        """Return whose token it is, and of which session."""
        try:
            claims = jwt.decode(token, self._key.public_key(), algorithms=[ALGORITHM], audience=AUDIENCE)
        except jwt.InvalidTokenError as error:
            raise Refusal(403, "bad_jwt", "invalid JWT: unable to parse or verify signature") from error
        return Session(UUID(claims["sub"]), UUID(claims["session_id"]))

    def describe_public_key(self) -> dict[str, object]:
        """What everybody may know: with it, a signature can be checked and not made."""
        described = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(self._key.public_key()))
        return {**described, "kid": self._key_id, "alg": ALGORITHM, "use": "sig", "key_ops": ["verify"], "ext": True}
