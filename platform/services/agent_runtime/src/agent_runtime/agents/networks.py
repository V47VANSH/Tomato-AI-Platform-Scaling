"""From where a program calls. The gateway does the same in gateway/internal/auth/address.go."""

import ipaddress
from collections.abc import Sequence

from starlette.requests import Request


def find_address(request: Request, *, is_behind_proxy: bool) -> str:
    """is_behind_proxy: every call comes through our own proxy, so what it writes into a header can be trusted."""
    direct = request.client.host if request.client else ""
    if not is_behind_proxy:
        return direct
    # "1.2.3.4, 203.0.113.7". Every proxy adds the address it saw at the end, so only the last one is from our own. The
    # caller may have invented those before it.
    last = ",".join(request.headers.getlist("X-Forwarded-For")).rpartition(",")[2].strip()
    return last or direct


def works_from(networks: Sequence[str], address: str) -> bool:
    """Whether a key with these networks may be used from there. No networks: from everywhere."""
    if not networks:
        return True
    try:
        caller = ipaddress.ip_address(address)
    except ValueError:
        return False  # nobody knows from where
    if caller.version == 6 and caller.ipv4_mapped:
        caller = caller.ipv4_mapped
    return any(caller in ipaddress.ip_network(network) for network in networks)
