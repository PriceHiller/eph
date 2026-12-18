"""Check loopback connectivity and socket isolation without the Nix relay."""

import errno
import socket
import subprocess
import sys
from pathlib import Path


def check_sockets() -> None:
    for family, local, external in (
        (socket.AF_INET, "127.0.0.1", "192.0.2.1"),
        (socket.AF_INET6, "::1", "2001:db8::1"),
    ):
        with socket.socket(family) as server, socket.socket(family) as client:
            server.bind((local, 0))
            server.listen()
            client.settimeout(5)
            client.connect(server.getsockname())
            with server.accept()[0] as peer:
                peer.sendall(b"x")
                assert client.recv(1) == b"x"
        with socket.socket(family, socket.SOCK_DGRAM) as udp:
            assert udp.connect_ex((external, 53)) == errno.ENETUNREACH

    for family in (socket.AF_UNIX, socket.AF_NETLINK):
        try:
            with socket.socket(family, socket.SOCK_DGRAM):
                raise AssertionError(f"socket creation allowed: {family}")
        except PermissionError as error:
            assert error.errno == errno.EPERM, error


if __name__ == "__main__":
    if sys.argv[1:] == ["--inside"]:
        check_sockets()
    elif len(sys.argv) == 2:
        _ = subprocess.run(
            [sys.argv[1], sys.executable, __file__, "--inside"],
            cwd=Path.home(),
            check=True,
        )
    else:
        sys.exit("usage: sockets.py EPH")
