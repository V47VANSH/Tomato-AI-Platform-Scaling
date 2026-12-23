"""Which of our own services is calling. Each has its own token, and each address says who may use it."""

import hmac
from collections.abc import Callable, Mapping
from typing import Annotated

from fastapi import Header, HTTPException


class ServiceAccess:
    def __init__(self, tokens: Mapping[str, str]) -> None:
        """tokens: the name of each service, and the token that proves it."""
        self._tokens = {service: token.encode() for service, token in tokens.items()}

    def only(self, *allowed: str) -> Callable[[str], None]:
        """Create the check for one address:  dependencies=[Depends(access.only("gateway"))]"""

        def check(authorization: Annotated[str, Header()] = "") -> None:
            service = self._recognise(authorization)
            if service is None:
                raise HTTPException(401, "Unknown service")
            if service not in allowed:
                raise HTTPException(403, f"{service} may not use this address")

        return check

    def _recognise(self, authorization: str) -> str | None:
        """Return the name of the service that has this token."""
        kind, _, given = authorization.partition(" ")
        if kind.lower() != "bearer":
            return None
        for service, token in self._tokens.items():
            # An ordinary comparison stops at the first wrong letter. The time it takes would help to guess the next.
            if hmac.compare_digest(given.encode(), token):
                return service
        return None
