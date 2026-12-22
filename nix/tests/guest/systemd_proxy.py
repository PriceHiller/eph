"""Check the systemd proxy with real clients in the NixOS test VM."""

import errno
import socket
import subprocess
import sys
from pathlib import Path

MANAGER = [
    "busctl",
    "call",
    "org.freedesktop.systemd1",
    "/org/freedesktop/systemd1",
    "org.freedesktop.systemd1.Manager",
]


def inspect() -> None:
    unit = "eph-systemd-proxy.service"
    for args, expected in [
        (["is-active", unit], "active"),
        (["is-enabled", unit], "enabled"),
        (["show", "-p", "ActiveState", unit], "ActiveState=active"),
        (["list-units", "--no-legend", unit], unit),
        (["status", "--no-pager", "-n", "0", unit], unit),
    ]:
        output = subprocess.check_output(["systemctl", *args], text=True)
        assert expected in output.split(), output

    with socket.socket(socket.AF_UNIX) as client:
        assert client.connect_ex("/run/dbus/system_bus_socket") == errno.EACCES
    for args in [
        ["GetDefaultTarget"],
        ["StopUnit", "ss", unit, "replace"],
        ["StartUnit", "ss", unit, "replace"],
    ]:
        result = subprocess.run([*MANAGER, *args], capture_output=True, text=True)
        assert result.returncode != 0 and "denied" in result.stderr.lower(), result


if __name__ == "__main__":
    if sys.argv[1] == "--inside":
        inspect()
    else:
        # A denied mutation alone could be explained by polkit.
        subprocess.run([*MANAGER, "GetDefaultTarget"], check=True)
        launch = [sys.argv[1], "session", "use", "bus", "--"]
        subprocess.run(
            [*launch, sys.executable, __file__, "--inside"],
            cwd=Path.home(),
            check=True,
        )
