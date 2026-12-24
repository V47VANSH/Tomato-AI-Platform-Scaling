"""Find out where a name leads, as the gateway would when it connects."""

import asyncio
import socket
from ipaddress import ip_address

from control_plane.domain.addresses import NetworkAddress

LONGEST_SECONDS = 3


async def look_up(host: str, port: int) -> list[NetworkAddress]:
    """Every address of this name. An empty list: nobody knows it, or nobody could tell us in time."""
    try:
        async with asyncio.timeout(LONGEST_SECONDS):
            found = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):  # a TimeoutError is an OSError too
        return []
    return [ip_address(entry[4][0]) for entry in found]
