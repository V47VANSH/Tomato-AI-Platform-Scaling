import base64

import pytest
from control_plane.domain.sealing import read_key, seal
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

KEY = b"k" * 32  # invented

# Written out and not taken from the code, because the gateway expects exactly this.
FORMAT = b"tomato-settings-1"
BEGIN = len(FORMAT) + 12


def test_whoever_has_the_key_can_open_it() -> None:
    """The gateway does this in Go. Its own test opens a value that this function made."""
    sealed = seal(KEY, b'{"format":1}')

    assert sealed[: len(FORMAT)] == FORMAT
    assert AESGCM(KEY).decrypt(sealed[len(FORMAT) : BEGIN], sealed[BEGIN:], FORMAT) == b'{"format":1}'


def test_the_content_cannot_be_seen() -> None:
    first, second = seal(KEY, b"a hash of a key"), seal(KEY, b"a hash of a key")

    assert b"hash" not in first
    assert first != second  # so nobody sees either whether something changed


def test_a_key_is_32_bytes_in_base64() -> None:
    assert read_key(base64.b64encode(KEY).decode()) == KEY


@pytest.mark.parametrize("length", [0, 16, 31, 33])
def test_a_key_of_another_length_is_refused(length: int) -> None:
    with pytest.raises(ValueError, match="32 bytes"):
        read_key(base64.b64encode(b"k" * length).decode())


@pytest.mark.parametrize("text", ["!", "a", "k" * 43 + "!"])
def test_what_is_not_base64_is_refused(text: str) -> None:
    with pytest.raises(ValueError, match="not base64"):
        read_key(text)
