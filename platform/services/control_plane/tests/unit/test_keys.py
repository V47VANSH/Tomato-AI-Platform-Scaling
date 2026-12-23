import hashlib
import re

from control_plane.domain.keys import make_key


def test_a_key_has_the_form_that_the_gateway_expects() -> None:
    key = make_key()

    assert re.fullmatch(r"tmt_[A-Za-z0-9_-]{43}", key.secret)  # the same pattern as in gateway/internal/auth/key.go
    assert key.prefix == key.secret[:8]
    assert key.hash == hashlib.sha256(key.secret.encode()).hexdigest()


def test_every_key_is_different() -> None:
    assert len({make_key().secret for _ in range(1000)}) == 1000


def test_a_key_is_not_printed_by_mistake() -> None:
    key = make_key()

    assert key.secret not in repr(key)
    assert key.prefix in repr(key)
