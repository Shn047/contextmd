"""Optional proof that conversion never uses the network.

With CONTEXTMD_BLOCK_NETWORK=1, a Python audit hook rejects every socket
connection and DNS lookup that is not to the loopback interface, in the
server and in each parse process. Tests and `make offline-check` turn it on;
any library that tried to reach the internet would then fail loudly.
"""

import ipaddress
import os
import sys

_installed = False
_LOCAL_NAMES = {"localhost", "127.0.0.1", "::1"}


def _is_local(host) -> bool:
    if isinstance(host, bytes):
        host = host.decode(errors="replace")
    if not isinstance(host, str):
        return False
    if host in _LOCAL_NAMES:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _hook(event: str, args) -> None:
    if event == "socket.connect":
        address = args[1]
        if isinstance(address, tuple) and not _is_local(address[0]):
            raise PermissionError(f"network blocked by CONTEXTMD_BLOCK_NETWORK: {address[0]}")
    elif event == "socket.getaddrinfo":
        if args[0] is not None and not _is_local(args[0]):
            raise PermissionError(f"DNS lookup blocked by CONTEXTMD_BLOCK_NETWORK: {args[0]!r}")


def install_if_requested() -> None:
    global _installed
    if os.environ.get("CONTEXTMD_BLOCK_NETWORK") == "1" and not _installed:
        sys.addaudithook(_hook)  # audit hooks cannot be removed, so this lasts for the process
        _installed = True
