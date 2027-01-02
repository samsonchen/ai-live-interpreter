"""This computer's own address on the local network, and the sockets Core listens on."""

from __future__ import annotations

import ipaddress
import socket
import sys

SHARED = ipaddress.ip_network("100.64.0.0/10")  # handed out by providers and VPNs, not by a home or office network


def usable(address: str) -> bool:
    """Private, so never an address that the whole internet can reach."""
    ip = ipaddress.ip_address(address)
    return ip.is_private and ip not in SHARED and not (ip.is_loopback or ip.is_link_local or ip.is_unspecified)


def private_address() -> str:
    """The private IPv4 address that other devices on the same network can use, or "" if there is none."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))  # chooses a network card; for UDP nothing is sent
            address = s.getsockname()[0]
        except OSError:
            return ""
    return address if usable(address) else ""


def listen(port: int, address: str) -> list[socket.socket]:
    """Only on this computer and its private address, not on every network card. Raises OSError if the port is taken."""
    sockets: list[socket.socket] = []
    try:
        for host in filter(None, ("127.0.0.1", address)):
            s = socket.socket()
            sockets.append(s)
            if sys.platform != "win32":
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind((host, port))
            s.listen(128)
    except OSError:
        for s in sockets:
            s.close()
        raise
    return sockets
