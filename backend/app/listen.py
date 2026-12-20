"""Bind the API on IPv4 and IPv6 so http://localhost works without a failed ::1 attempt.

Windows resolves localhost to ::1 before 127.0.0.1. A server that listens only on
0.0.0.0 makes the browser wait for that IPv6 connection to fail, then retry IPv4.
"""

from __future__ import annotations

import socket


def listen_sockets(port: int) -> list[socket.socket]:
    sockets: list[socket.socket] = []
    ipv4 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    ipv4.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    ipv4.bind(("0.0.0.0", port))
    ipv4.listen(2048)
    ipv4.set_inheritable(True)
    sockets.append(ipv4)
    try:
        ipv6 = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
        ipv6.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        ipv6.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        ipv6.bind(("::", port))
        ipv6.listen(2048)
        ipv6.set_inheritable(True)
        sockets.append(ipv6)
    except OSError as exc:
        print(f"IPv6 listen skipped: {exc}", flush=True)
    return sockets
