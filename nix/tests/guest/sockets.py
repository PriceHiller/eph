"""Check loopback connectivity and socket isolation without the Nix relay."""

import errno
import os
import socket
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def check_blocked(family: socket.AddressFamily) -> None:
    try:
        with socket.socket(family, socket.SOCK_DGRAM):
            raise AssertionError(f"socket creation allowed: {family}")
    except PermissionError as error:
        assert error.errno == errno.EPERM, error


def check_sockets(host_socket: str) -> None:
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

    # On Linux, if_nameindex queries interfaces via NETLINK_ROUTE.
    assert [name for _, name in socket.if_nameindex()] == ["lo"]
    check_blocked(socket.AF_VSOCK)
    if not host_socket:
        check_blocked(socket.AF_UNIX)
        return

    for address in (
        "/tmp/test.sock",
        os.environ["XDG_RUNTIME_DIR"] + "/test.sock",
        "\0test",
    ):
        with (
            socket.socket(socket.AF_UNIX) as server,
            socket.socket(socket.AF_UNIX) as client,
        ):
            server.bind(address)
            server.listen()
            client.connect(address)
    with socket.socket(socket.AF_UNIX) as client:
        assert client.connect_ex(host_socket) == errno.EACCES


def run_test(launcher: Path) -> None:
    helper = launcher.resolve().parents[1] / "libexec" / "allow-nix-relay"
    probe = subprocess.run([helper, "--supported"], check=False)
    if probe.returncode != 1:
        probe.check_returncode()
    with (
        TemporaryDirectory(dir="/var/tmp") as directory,
        socket.socket(socket.AF_UNIX) as host,
    ):
        address = directory + "/host.sock"
        host.bind(address)
        host.listen()
        _ = subprocess.run(
            [
                launcher,
                "session",
                "use",
                "sockets",
                "--",
                sys.executable,
                __file__,
                "--inside",
                address if probe.returncode == 0 else "",
            ],
            cwd=Path.home(),
            check=True,
        )


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--inside":
        check_sockets(sys.argv[2])
    elif len(sys.argv) == 2:
        run_test(Path(sys.argv[1]))
    else:
        sys.exit("usage: sockets.py EPH")
