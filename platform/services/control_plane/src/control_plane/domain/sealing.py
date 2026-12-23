"""Encrypt what leaves this service, so that only our own services can read it, and nobody can change it unnoticed.

The gateway opens it again in gateway/internal/sealed/sealed.go. The method is AES-256-GCM.
"""

import base64
import binascii
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

FORMAT = b"tomato-settings-1"  # comes first, so that a later format can be told apart
NONCE_BYTES = 12  # what the method expects


def read_key(text: str) -> bytes:
    """32 bytes, written as base64. To make one:  openssl rand -base64 32"""
    try:
        key = base64.b64decode(text, validate=True)
    except binascii.Error as error:
        raise ValueError("the key is not base64") from error
    if len(key) != 32:
        raise ValueError("the key must have 32 bytes")
    return key


def seal(key: bytes, content: bytes) -> bytes:
    """A nonce is a number used once. The same content looks different every time, which hides whether it changed."""
    nonce = os.urandom(NONCE_BYTES)
    return FORMAT + nonce + AESGCM(key).encrypt(nonce, content, FORMAT)
