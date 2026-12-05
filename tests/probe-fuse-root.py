"""Host-side fuse-overlayfs experiment. Runs a fixed check, not user commands."""

import argparse
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

CHECK = r"""
import hashlib
import os
from pathlib import Path
import subprocess
import sys

def require(condition, message):
    if not condition:
        sys.exit(message)

marker = Path(sys.argv[1])
require(os.statvfs("/").f_flag & os.ST_NODEV, "FUSE root lacks nodev")
require(os.statvfs("/").f_flag & os.ST_NOSUID, "FUSE root lacks nosuid")
require(marker.read_bytes() == b"host marker", "home marker not visible")
require(hashlib.sha256(Path("/etc/machine-id").read_bytes()).hexdigest() == sys.argv[2],
        "host machine-id file mount not visible")
marker.write_bytes(b"sandbox marker")
require(marker.read_bytes() == b"sandbox marker", "sandbox write not visible")
marker.unlink()
require(not marker.exists(), "sandbox deletion not visible")
subprocess.run(["sh", "-ec", "command -v sh; command -v env; env true"], check=True)
"""


@contextmanager
def fuse_root(base: Path, fuse_overlayfs: Path, fusermount: Path):
    upper, work, merged = (base / name for name in ("upper", "work", "merged"))
    for path in (upper, work, merged):
        path.mkdir(mode=0o700)
    daemon = subprocess.Popen(
        [
            str(fuse_overlayfs),
            "-f",
            "-o",
            # Record copied-up ownership in user xattrs: the daemon cannot
            # chown the copies it creates of root-owned ancestors like /home.
            f"lowerdir=/,upperdir={upper},workdir={work},xattr_permissions=2",
            str(merged),
        ],
        stdin=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 10
        while not merged.is_mount():
            if daemon.poll() is not None:
                raise ValueError(
                    f"fuse-overlayfs exited during setup: {daemon.returncode}"
                )
            if time.monotonic() >= deadline:
                raise ValueError("timed out waiting for the FUSE mount")
            time.sleep(0.02)
        yield merged
    finally:
        try:
            if merged.is_mount():
                subprocess.run([str(fusermount), "-u", str(merged)], check=True)
        finally:
            if daemon.poll() is None:
                daemon.terminate()
                try:
                    daemon.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    daemon.kill()
                    daemon.wait()


def probe(bwrap: Path, fuse_overlayfs: Path, fusermount: Path) -> None:
    if os.geteuid() == 0:
        raise ValueError("run the probe as your ordinary user, not root")
    if not all(path.is_absolute() for path in (bwrap, fuse_overlayfs, fusermount)):
        raise ValueError("pass absolute executable paths")
    python = Path(sys.executable).resolve(strict=True)
    system = Path("/run/current-system").resolve(strict=True)
    if not system.is_relative_to("/nix/store"):
        raise ValueError("expected /run/current-system to resolve into the Nix store")
    machine_id = hashlib.sha256(Path("/etc/machine-id").read_bytes()).hexdigest()
    # Put the backing directories under /tmp, which is replaced before the
    # check runs. Never hand an arbitrary command a view of the backing files.
    with (
        tempfile.TemporaryDirectory(prefix="eph-fuse-probe-", dir="/tmp") as base,
        tempfile.TemporaryDirectory(prefix=".eph-fuse-probe-", dir=Path.home()) as home,
    ):
        marker = Path(home).resolve() / "marker"
        marker.write_bytes(b"host marker")
        try:
            with fuse_root(Path(base), fuse_overlayfs, fusermount) as merged:
                subprocess.run(
                    [
                        str(bwrap),
                        "--unshare-user",
                        "--unshare-pid",
                        "--unshare-net",
                        "--unshare-ipc",
                        "--cap-drop",
                        "ALL",
                        "--die-with-parent",
                        "--new-session",
                        "--clearenv",
                        "--chdir",
                        "/",
                        "--bind",
                        str(merged),
                        "/",
                        "--proc",
                        "/proc",
                        "--dev",
                        "/dev",
                        "--tmpfs",
                        "/sys",
                        "--tmpfs",
                        "/run",
                        "--symlink",
                        str(system),
                        "/run/current-system",
                        "--perms",
                        "1777",
                        "--tmpfs",
                        "/tmp",
                        "--setenv",
                        "PATH",
                        "/run/current-system/sw/bin:/bin:/usr/bin",
                        "--",
                        str(python),
                        "-I",
                        "-c",
                        CHECK,
                        str(marker),
                        machine_id,
                    ],
                    stdin=subprocess.DEVNULL,
                    env={},
                    check=True,
                )
        finally:
            if not marker.is_file() or marker.read_bytes() != b"host marker":
                raise ValueError(
                    "the host marker changed; the disposable write check failed"
                )
    print("Verified a disposable home write and deletion under the FUSE root.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bwrap", type=Path)
    parser.add_argument("fuse_overlayfs", type=Path)
    parser.add_argument("fusermount", type=Path)
    args = parser.parse_args()
    try:
        probe(args.bwrap, args.fuse_overlayfs, args.fusermount)
    except subprocess.CalledProcessError as error:
        print(
            f"eph FUSE probe: subprocess exited with status {error.returncode}",
            file=sys.stderr,
        )
        return 1
    except (OSError, ValueError) as error:
        print(f"eph FUSE probe: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
