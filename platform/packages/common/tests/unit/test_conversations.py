from tomato_common.conversations import Conversations


def test_only_with_the_same_token_and_in_the_same_session() -> None:
    sealed = Conversations("a-token").seal("My number: 98765 43210", "session-1")
    assert b"98765" not in sealed
    assert Conversations("a-token").open(sealed, "session-1") == "My number: 98765 43210"
    assert Conversations("another").open(sealed, "session-1") is None
    assert Conversations("a-token").open(sealed, "session-2") is None
    assert Conversations("a-token").open(sealed[:-1], "session-1") is None
    assert Conversations("a-token").open(b"", "session-1") is None
