"""Check that Eph rejects /tmp itself as a workspace before launching."""

import subprocess
import sys

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: unsafe_workspace.py EPH")
    result = subprocess.run(
        [sys.argv[1], "session", "use", "unsafe", "--", "echo", "command-started"],
        cwd="/tmp",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
    )
    assert result.returncode != 0, result.stdout
    assert "workspace overlaps home or covers /tmp" in result.stdout, result.stdout
    assert "command-started" not in result.stdout, result.stdout
