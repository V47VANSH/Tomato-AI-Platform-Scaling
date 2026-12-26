"""Encrypt what leaves this service, so that only our own services can read it, and nobody can change it unnoticed.

The gateway opens it again in gateway/internal/sealed/sealed.go. The method is AES-256-GCM.
"""

import base64
import binascii
import hashlib
import os
from collections.abc import Sequence

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

FORMAT = b"tomato-settings-1"  # comes first, so that a later format can be told apart
CREDENTIAL_FORMAT = "tomato-credential-1"  # the same for the key of a provider account
NONCE_BYTES = 12  # what the method expects


def read_key(text: str) -> bytes:
    """Return the key that seals: 32 bytes, written as base64. To make one:  openssl rand -base64 32"""
    return read_keys(text)[0]


def read_keys(text: str) -> list[bytes]:
    """While a key is replaced there are two, with a comma between them. The first one seals, and both open."""
    return [read_one_key(part) for part in text.split(",")]  # all of them, so that a wrong one stops the start


def read_one_key(text: str) -> bytes:
    try:
        key = base64.b64decode(text.strip(), validate=True)
    except binascii.Error as error:
        raise ValueError("the key is not base64") from error
    if len(key) != 32:
        raise ValueError("the key must have 32 bytes")
    return key


def seal(key: bytes, content: bytes) -> bytes:
    """A nonce is a number used once. The same content looks different every time, which hides whether it changed."""
    nonce = os.urandom(NONCE_BYTES)
    return FORMAT + nonce + AESGCM(key).encrypt(nonce, content, FORMAT)


def seal_credential(key: bytes, credential: str, address: str) -> str:
    """The key of a provider account, for the database and the gateways:  name of our key . base64

    It opens only together with this address. Whoever can write to the database can then still not make a gateway send
    the credential to an address of their own.
    """
    nonce = os.urandom(NONCE_BYTES)
    sealed = nonce + AESGCM(key).encrypt(nonce, credential.encode(), f"{CREDENTIAL_FORMAT}\n{address}".encode())
    return f"{name_key(key)}.{base64.b64encode(sealed).decode()}"


def open_credential(keys: Sequence[bytes], sealed: str, address: str) -> str:
    """The opposite of seal_credential. ValueError: it was sealed with another key, or for something else."""
    name, _, content = sealed.partition(".")
    key = next((key for key in keys if name_key(key) == name), None)
    if key is None:
        raise ValueError("it was sealed with another key")
    try:
        whole = base64.b64decode(content, validate=True)
        purpose = f"{CREDENTIAL_FORMAT}\n{address}".encode()
        return AESGCM(key).decrypt(whole[:NONCE_BYTES], whole[NONCE_BYTES:], purpose).decode()
    except (InvalidTag, binascii.Error) as error:
        raise ValueError("it was changed, or sealed for something else") from error


def name_key(key: bytes) -> str:
    """The beginning of its hash. It says which key is needed, and nothing about the key."""
    return hashlib.sha256(key).hexdigest()[:8]
