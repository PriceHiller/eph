"""Check that commands can create a nested user namespace."""

import subprocess
import sys
from pathlib import Path

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: namespaces.py EPH")
    _ = subprocess.run(
        [sys.argv[1], "session", "use", "ns", "--", "unshare", "--user", "--", "true"],
        cwd=Path.home(),
        check=True,
    )
