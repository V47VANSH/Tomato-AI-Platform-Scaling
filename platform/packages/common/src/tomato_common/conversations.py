"""Conversations with agents, encrypted in the database.

People read them without personal data. But the model needs the next question together with all that was said, as it was
said. So that is kept too, and only the control plane and the agent runtime can open it.
"""

import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

NONCE_BYTES = 12  # what the method expects


class Conversations:
    def __init__(self, token: str) -> None:
        """token: the one with which the agent runtime proves itself. Both services have it, and nobody else.

        So no further secret is needed. The price: with another token, nobody can go on with an old conversation.
        """
        make_key = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"tomato-conversations-1")
        self._method = AESGCM(make_key.derive(token.encode()))

    def seal(self, text: str, session: str) -> bytes:
        """It opens only together with the id of its session, so nobody can put it into another one."""
        nonce = os.urandom(NONCE_BYTES)
        return nonce + self._method.encrypt(nonce, text.encode(), session.encode())

    def open(self, sealed: bytes, session: str) -> str | None:
        """None: it was sealed with another token, or somebody has changed it."""
        try:
            return self._method.decrypt(sealed[:NONCE_BYTES], sealed[NONCE_BYTES:], session.encode()).decode()
        except (InvalidTag, ValueError):
            return None
