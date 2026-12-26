"""Where a custom model may be. The gateway is tested with the same examples."""

import asyncio
import json
from ipaddress import ip_address
from pathlib import Path

import pytest
from control_plane.clients.names import look_up
from control_plane.domain.addresses import check_found, may_connect, read_endpoint, read_whole_address
from control_plane.domain.problems import Invalid

CONTRACTS = Path(__file__).resolve().parents[5] / "contracts"
EXAMPLES: dict[str, list[str]] = json.loads((CONTRACTS / "custom-model-addresses.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("group", "usually", "with_switch"),
    [
        ("public", True, True),
        ("private", False, True),
        ("never", False, False),
    ],
)
def test_the_examples_of_the_contract(group: str, usually: bool, with_switch: bool) -> None:
    assert len(EXAMPLES[group]) > 10
    for text in EXAMPLES[group]:
        address = ip_address(text)
        assert may_connect(address, allows_private=False) == usually, text
        assert may_connect(address, allows_private=True) == with_switch, text


@pytest.mark.parametrize(
    ("typed", "address", "host", "port"),
    [
        ("https://models.example/v1", "https://models.example/v1", "models.example", 443),
        ("https://models.example/v1/", "https://models.example/v1", "models.example", 443),
        ("https://models.example", "https://models.example", "models.example", 443),
        ("https://Models.Example/V1/chat/completions", "https://models.example/V1", "models.example", 443),
        ("https://models.example:8443/v1/chat/completions/", "https://models.example:8443/v1", "models.example", 8443),
        ("https://[2606:4700::6812:7c0]/v1", "https://[2606:4700::6812:7c0]/v1", "2606:4700::6812:7c0", 443),
    ],
)
def test_what_people_type_in(typed: str, address: str, host: str, port: int) -> None:
    endpoint = read_endpoint(typed, allows_private=False)
    assert (endpoint.address, endpoint.host, endpoint.port) == (address, host, port)


@pytest.mark.parametrize(
    ("typed", "reason"),
    [
        ("", "should look like"),
        ("models.example/v1", "should look like"),
        ("ftp://models.example/v1", "should look like"),
        ("https:///v1", "should look like"),
        ("https://models.example:port/v1", "should look like"),
        ("https://models.example:99999/v1", "should look like"),
        ("https://[::1/v1", "should look like"),
        ("https://models.example/ v1", "should look like"),
        ("https://models.example/v1\n", "should look like"),
        ("https://mödels.example/v1", "should look like"),
        ("https://asha:secret@models.example/v1", "its own field"),
        ("https://token@models.example/v1", "its own field"),
        ("https://models.example/v1?key=secret", "before any"),
        ("https://models.example/v1#here", "before any"),
        ("https://models.example/v1?", "before any"),
        ("http://models.example/v1", "begin with https"),
    ],
)
def test_what_is_refused(typed: str, reason: str) -> None:
    with pytest.raises(Invalid, match=reason) as refusal:
        read_endpoint(typed, allows_private=False)
    assert "secret" not in str(refusal.value)


def test_the_address_of_a_chat_room_stays_as_it_is() -> None:
    """Often the secret stands behind the question mark."""
    typed = "https://Rooms.example/hook/chat/completions/?key=secret&thread=7"
    endpoint = read_whole_address(typed, allows_private=False)
    assert (endpoint.address, endpoint.host, endpoint.port) == (typed, "rooms.example", 443)


@pytest.mark.parametrize(
    "typed",
    [
        "https://rooms.example/hook?key=a b",
        "https://rooms.example/hook?key=1#here",
        "http://rooms.example/hook?key=1",
        "?",
    ],
)
def test_wrong_addresses_of_chat_rooms(typed: str) -> None:
    with pytest.raises(Invalid):
        read_whole_address(typed, allows_private=False)


def test_a_model_on_this_computer_needs_no_https() -> None:
    endpoint = read_endpoint("http://localhost/v1", allows_private=True)
    assert (endpoint.address, endpoint.port) == ("http://localhost/v1", 80)


def test_one_bad_address_is_enough() -> None:
    good, bad = ip_address("104.18.7.192"), ip_address("10.0.0.5")
    check_found([good], allows_private=False)
    check_found([good, bad], allows_private=True)
    for found in ([bad], [good, bad], [bad, good]):
        with pytest.raises(Invalid, match="not on the public internet"):
            check_found(found, allows_private=False)
    with pytest.raises(Invalid, match="Nobody knows"):
        check_found([], allows_private=True)


def test_names_are_looked_up() -> None:
    assert ip_address("127.0.0.1") in asyncio.run(look_up("localhost", 443))
    assert asyncio.run(look_up("nobody.invalid", 443)) == []  # this ending is reserved for names that do not exist
    assert asyncio.run(look_up("a" * 300, 443)) == []  # too long for a name
