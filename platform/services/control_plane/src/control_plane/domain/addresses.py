"""Where a provider account may lead. Somebody types its address in, and it could point into our own network.

The gateway checks the same when it connects (gateway/internal/providers/addresses.go), because a name can point
somewhere else a second later. Both are tested with contracts/custom-model-addresses.json.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv6Address, IPv6Network, ip_network
from urllib.parse import urlsplit

from control_plane.domain.problems import Invalid

NetworkAddress = IPv4Address | IPv6Address

# This computer, and networks like the one it is in.
PRIVATE = [
    ip_network(block)
    for block in ("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "::1/128", "fc00::/7")
]
# Look public and are not, from the lists of IANA, who gives out all addresses. Clouds hand out their keys at
# 169.254.169.254 and in 100.64.0.0/10.
RESERVED = [
    ip_network(block)
    for block in (
        *("0.0.0.0/8", "100.64.0.0/10", "169.254.0.0/16", "192.0.0.0/24", "192.0.2.0/24", "192.88.99.0/24"),
        *("198.18.0.0/15", "198.51.100.0/24", "203.0.113.0/24", "224.0.0.0/4", "240.0.0.0/4"),
        *("2001::/23", "2001:db8::/32", "2002::/16", "3fff::/20"),
    )
]
PUBLIC_IPV6 = IPv6Network("2000::/3")  # the only part that the public internet uses so far

USUAL_PORTS = {"https": 443, "http": 80}
NO_ADDRESS = "This is no address. It should look like https://models.example/v1."


def may_connect(address: NetworkAddress, *, allows_private: bool) -> bool:
    if isinstance(address, IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped  # ::ffff:10.0.0.1 is only another way to write 10.0.0.1
    if any(address in block for block in PRIVATE):
        return allows_private
    if isinstance(address, IPv6Address) and address not in PUBLIC_IPV6:
        return False
    return not any(address in block for block in RESERVED)


@dataclass(frozen=True)
class Endpoint:
    address: str  # ends before /chat/completions, as the gateway expects it
    host: str
    port: int


def read_endpoint(text: str, *, allows_private: bool) -> Endpoint:
    """Take apart what somebody typed in. Whether its name leads somewhere good is another question."""
    if not re.fullmatch(r"[!-~]+", text):  # only plain letters and signs, and no space
        raise Invalid(NO_ADDRESS)
    try:
        parts = urlsplit(text)
        host, port = parts.hostname, parts.port
    except ValueError as error:
        raise Invalid(NO_ADDRESS) from error
    if parts.scheme not in USUAL_PORTS or not host:
        raise Invalid(NO_ADDRESS)
    if "@" in parts.netloc:
        raise Invalid("Please write the key into its own field and not into the address, where others can see it.")
    if "?" in text or "#" in text:
        raise Invalid("The address must end before any ? or #.")
    if parts.scheme == "http" and not allows_private:
        raise Invalid("The address must begin with https. Otherwise anybody on the way could read the messages.")
    path = parts.path.rstrip("/").removesuffix("/chat/completions").rstrip("/")  # many people copy the whole one
    return Endpoint(f"{parts.scheme}://{parts.netloc.lower()}{path}", host, port or USUAL_PORTS[parts.scheme])


def read_whole_address(text: str, *, allows_private: bool) -> Endpoint:
    """The same rules for an address that is used exactly as it is, such as that of a chat room."""
    endpoint = read_endpoint(text.partition("?")[0], allows_private=allows_private)
    if not re.fullmatch(r"[!-~]+", text) or "#" in text:
        raise Invalid(NO_ADDRESS)
    return Endpoint(text, endpoint.host, endpoint.port)


def check_found(found: Sequence[NetworkAddress], *, allows_private: bool) -> None:
    """found: everything that the name of an endpoint leads to. One bad address among them is enough to refuse it."""
    if not found:
        raise Invalid("Nobody knows this address. Please check how it is written.")
    if not all(may_connect(address, allows_private=allows_private) for address in found):
        raise Invalid("This address is not on the public internet, so the gateway would not connect to it.")
