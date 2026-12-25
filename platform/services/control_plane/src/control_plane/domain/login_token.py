"""Read a login token. Everything in it is worthless until its signature is checked, so nothing is read before."""

from datetime import UTC, datetime
from uuid import UUID

import jwt

from control_plane.domain.people import Session, SignedIn
from control_plane.domain.problems import NotSignedIn

# Signatures with a private and a public key. We hold only the public one. Never one with a shared secret (HS256): an
# attacker could then sign with the public key, which everybody can read.
ALGORITHMS = {"ES256", "RS256"}
AUDIENCE = "authenticated"  # what Supabase writes into the token of a person who signed in
SECONDS_OF_DIFFERENCE = 10  # our clock and theirs are never exactly the same

PLEASE_SIGN_IN = "Please sign in again."


def read_key_id(token: str) -> str:
    """Which key is said to have signed it."""
    try:
        key_id = jwt.get_unverified_header(token).get("kid")
    except jwt.InvalidTokenError as error:
        raise NotSignedIn(PLEASE_SIGN_IN) from error
    if not isinstance(key_id, str):
        raise NotSignedIn(PLEASE_SIGN_IN)
    return key_id


def read_token(token: str, key: jwt.PyJWK, issuer: str) -> SignedIn:
    """Check the signature, who made the token and for whom, and whether it still holds. Raises NotSignedIn."""
    if key.algorithm_name not in ALGORITHMS:
        raise NotSignedIn(PLEASE_SIGN_IN)
    try:
        claims = jwt.decode(
            token,
            key,
            algorithms=[key.algorithm_name],  # the one of the key, whatever the token says
            audience=AUDIENCE,
            issuer=issuer,
            leeway=SECONDS_OF_DIFFERENCE,
            options={"require": ["exp", "iat", "iss", "aud", "sub", "email", "session_id"]},
        )
        session = Session(
            id=UUID(claims["session_id"]),
            token_made_at=datetime.fromtimestamp(claims["iat"], UTC),
            token_ends_at=datetime.fromtimestamp(claims["exp"], UTC),
        )
        return SignedIn(UUID(claims["sub"]), str(claims["email"]).lower(), session)
    except (jwt.InvalidTokenError, ValueError) as error:  # ValueError: one of the ids is none
        raise NotSignedIn(PLEASE_SIGN_IN) from error
