"""Prepare, exercise, and verify the guest filesystem fixtures."""

import errno
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def check_sandbox(home: Path, workspace: Path, outside: Path, temp: Path) -> None:
    assert Path.cwd() == workspace
    assert os.environ["HOME"] == str(home.parent)
    assert os.environ["TMPDIR"] == "/tmp"
    assert not temp.exists()
    temp.mkdir()
    (temp / "sandbox-only").touch()

    marker = workspace / "marker"
    assert marker.read_text() == "original"
    _ = marker.write_text("changed")
    assert marker.read_text() == "changed"

    marker = home / "marker"
    assert marker.read_text() == "original"
    marker.unlink()
    assert not marker.exists()

    assert (outside / "marker").read_text() == "original"
    try:
        (outside / "new-file").touch()
    except OSError as error:
        assert error.errno == errno.EROFS, error
    else:
        raise AssertionError("write outside the overlays succeeded")


def check_filesystem(launcher: str) -> None:
    with (
        TemporaryDirectory(dir=Path.home()) as home_dir,
        TemporaryDirectory(dir="/tmp") as workspace_dir,
        TemporaryDirectory(dir="/var/tmp") as outside_dir,
        TemporaryDirectory(dir="/tmp") as temp_dir,
    ):
        home, workspace, outside, temp = map(
            Path, (home_dir, workspace_dir, outside_dir, temp_dir)
        )
        for directory in (home, workspace, outside):
            _ = (directory / "marker").write_text("original")
        _ = subprocess.run(
            [
                launcher,
                "session",
                "use",
                "filesystem",
                "--",
                sys.executable,
                __file__,
                "--inside",
                *map(str, (home, workspace, outside, temp)),
            ],
            cwd=workspace,
            check=True,
        )
        assert (home / "marker").read_text() == "original"
        assert (workspace / "marker").read_text() == "original"
        assert not (temp / "sandbox-only").exists()
        assert not (outside / "new-file").exists()
        assert os.access(outside, os.W_OK)


if __name__ == "__main__":
    if len(sys.argv) == 6 and sys.argv[1] == "--inside":
        home, workspace, outside, temp = map(Path, sys.argv[2:])
        check_sandbox(home, workspace, outside, temp)
    elif len(sys.argv) == 2:
        check_filesystem(sys.argv[1])
    else:
        sys.exit("usage: filesystem.py EPH")
