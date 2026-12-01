"""Shared address policy for QC connections to record-supplied public services."""

import ipaddress

_GLOBAL_IPV6 = ipaddress.ip_network("2000::/3")


def is_public_unicast(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Decide whether a resolved address is eligible for a direct QC connection.

    Args:
        ip: Parsed numeric destination which the caller will actually connect to.

    Returns:
        True for public unicast addresses, excluding reserved and transition ranges.
    """
    return bool(ip.is_global and not ip.is_multicast and not ip.is_reserved
                and (ip.version == 4 or (ip in _GLOBAL_IPV6 and not ip.ipv4_mapped
                                         and not ip.sixtofour and not ip.teredo)))
