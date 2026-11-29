"""Check that Eph blocks socket creation when the relay is disabled."""

import errno
import socket
import subprocess
import sys
from pathlib import Path


def check_sockets() -> None:
    for family in (socket.AF_INET, socket.AF_UNIX):
        try:
            with socket.socket(family):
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
