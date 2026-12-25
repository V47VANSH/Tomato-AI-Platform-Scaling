"""Networks, as administrators write them:  203.0.113.0/24"""

import ipaddress


def read_network(text: str) -> str:
    """The same in its usual form. Raises ValueError with a sentence for whoever typed it."""
    try:
        network = ipaddress.ip_network(text.strip())  # one address alone is a network too: 203.0.113.7/32
    except ValueError as error:
        raise ValueError(f"“{text}” is no network. Write one like 203.0.113.0/24, or a single address.") from error
    if network.version == 6 and network.network_address.ipv4_mapped:
        raise ValueError(f"“{text}” is an IPv4 address in the form of IPv6. Please write it as IPv4.")
    return str(network)
