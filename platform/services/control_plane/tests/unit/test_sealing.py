import base64

import pytest
from control_plane.domain.sealing import open_credential, read_key, read_keys, seal, seal_credential
from cryptography.exceptions import InvalidTag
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


def test_the_key_of_a_custom_model_opens_only_for_its_address() -> None:
    """The gateway's test opens one that this function made, too."""
    name, _, text = seal_credential(KEY, "invented", "https://models.example/v1").partition(".")
    sealed = base64.b64decode(text)

    assert name == "5e318f8c"  # the beginning of the SHA-256 of our key, so the gateway knows which one it needs
    binding = b"tomato-credential-1\nhttps://models.example/v1"
    assert AESGCM(KEY).decrypt(sealed[:12], sealed[12:], binding) == b"invented"
    with pytest.raises(InvalidTag):
        AESGCM(KEY).decrypt(sealed[:12], sealed[12:], b"tomato-credential-1\nhttps://thief.example/v1")


def test_the_same_key_looks_different_every_time() -> None:
    """Otherwise everybody could see which models share one."""
    first, second = (seal_credential(KEY, "invented", "https://models.example/v1") for _ in range(2))
    assert first != second


def test_we_open_what_we_have_sealed() -> None:
    sealed = seal_credential(KEY, "https://rooms.example/secret", "alerts")

    assert open_credential([KEY], sealed, "alerts") == "https://rooms.example/secret"
    with pytest.raises(ValueError, match="something else"):
        open_credential([KEY], sealed, "a provider")


def test_another_key_does_not_open_it() -> None:
    other = b"n" * 32
    for mine, theirs in ((KEY, other), (other, KEY)):
        with pytest.raises(ValueError, match="another key"):
            open_credential([theirs], seal_credential(mine, "invented", "alerts"), "alerts")


@pytest.mark.parametrize("extra", ["!", "A"])  # no sign of base64, and one too many
def test_what_was_changed_does_not_open(extra: str) -> None:
    sealed = seal_credential(KEY, "https://rooms.example/secret", "alerts")

    with pytest.raises(ValueError, match="changed"):
        open_credential([KEY], sealed + extra, "alerts")


def test_while_a_key_is_replaced_the_first_one_seals_and_both_open() -> None:
    new, old = base64.b64encode(b"n" * 32).decode(), base64.b64encode(KEY).decode()
    assert read_key(f"{new}, {old}") == b"n" * 32
    assert open_credential(read_keys(f"{new}, {old}"), seal_credential(KEY, "older", "alerts"), "alerts") == "older"
    with pytest.raises(ValueError, match="32 bytes"):
        read_key(f"{new},{base64.b64encode(b'short').decode()}")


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
