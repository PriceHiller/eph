"""Host-side feasibility probe; not used by the Eph launcher."""

import argparse
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

# These subtrees are replaced, not inherited from the host mount namespace.
REPLACED = tuple(map(Path, ("/dev", "/proc", "/run", "/sys", "/tmp")))
SPECIAL_FILESYSTEMS = {
    b"autofs",
    b"binfmt_misc",
    b"bpf",
    b"cgroup",
    b"cgroup2",
    b"configfs",
    b"debugfs",
    b"devpts",
    b"devtmpfs",
    b"efivarfs",
    b"fusectl",
    b"mqueue",
    b"nsfs",
    b"proc",
    b"pstore",
    b"rpc_pipefs",
    b"securityfs",
    b"sysfs",
    b"tracefs",
}


def decode_mount_path(value: bytes) -> Path:
    return Path(
        os.fsdecode(
            re.sub(
                rb"\\([0-7]{3})",
                lambda match: bytes([int(match[1], 8)]),
                value,
            )
        )
    )


def overlay_paths(mountinfo: bytes, *, needed_by: tuple[Path, ...] = ()) -> list[Path]:
    mounts: set[Path] = set()
    for line in mountinfo.splitlines():
        before, after = line.split(b" - ", 1)
        fields = before.split()
        path = decode_mount_path(fields[4])
        if any(path.is_relative_to(root) for root in REPLACED):
            continue
        if needed_by and not any(target.is_relative_to(path) for target in needed_by):
            continue
        if path in mounts:
            raise ValueError(f"{path}: stacked mounts are not handled by this probe")
        if after.split()[0] in SPECIAL_FILESYSTEMS:
            raise ValueError(
                f"{path}: unexpected special filesystem {os.fsdecode(after.split()[0])}"
            )
        if b"noexec" in fields[5].split(b","):
            raise ValueError(
                f"{path}: Bubblewrap's tmp-overlay would not preserve noexec"
            )
        mounts.add(path)
    if Path("/") not in mounts:
        raise ValueError("no root mount found")
    return sorted(mounts, key=lambda path: (len(path.parts), path))


CHECK = r"""
import os
from pathlib import Path
import sys

marker = Path(sys.argv[1])
if not os.statvfs("/").f_flag & os.ST_NODEV or not os.statvfs("/").f_flag & os.ST_NOSUID:
    sys.exit("root overlay lacks nodev or nosuid")
if marker.read_bytes() != b"host marker":
    sys.exit("sandbox did not see the home marker")
marker.write_bytes(b"sandbox marker")
if marker.read_bytes() != b"sandbox marker":
    sys.exit("sandbox did not see its own write")
marker.unlink()
if marker.exists():
    sys.exit("sandbox did not see its own deletion")
"""


def probe(bwrap: Path, *, minimal: bool) -> None:
    if os.geteuid() == 0:
        raise ValueError("run the probe as your ordinary user, not root")
    if not bwrap.is_absolute():
        raise ValueError("pass an absolute Bubblewrap executable path")
    python = Path(sys.executable).resolve(strict=True)
    home = Path.home().resolve(strict=True)
    mounts = overlay_paths(
        Path("/proc/self/mountinfo").read_bytes(),
        needed_by=(home, python) if minimal else (),
    )
    args = [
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
    ]
    for path in mounts:
        if not stat.S_ISDIR(path.stat().st_mode):
            raise ValueError(
                f"{path}: not a directory; tmp-overlay cannot cover this mount"
            )
        args.extend(("--overlay-src", str(path), "--tmp-overlay", str(path)))
    args.extend(
        (
            "--proc",
            "/proc",
            "--dev",
            "/dev",
            "--tmpfs",
            "/sys",
            "--tmpfs",
            "/run",
            "--perms",
            "1777",
            "--tmpfs",
            "/tmp",
        )
    )
    with tempfile.TemporaryDirectory(
        prefix=".eph-overlay-probe-", dir=home
    ) as directory:
        marker = Path(directory) / "marker"
        marker.write_bytes(b"host marker")
        try:
            subprocess.run(
                [*args, "--", str(python), "-I", "-c", CHECK, str(marker)],
                stdin=subprocess.DEVNULL,
                env={},
                check=True,
            )
        finally:
            if not marker.is_file() or marker.read_bytes() != b"host marker":
                raise ValueError(
                    "the host marker changed; the disposable write check failed"
                )
    print(f"Verified a disposable home write and deletion with {len(mounts)} overlays.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bwrap", type=Path, help="absolute path to Bubblewrap")
    parser.add_argument(
        "--minimal",
        action="store_true",
        help="overlay only mounts needed for Python and the home marker",
    )
    args = parser.parse_args()
    try:
        probe(args.bwrap, minimal=args.minimal)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        if isinstance(error, subprocess.CalledProcessError):
            error = (
                f"Bubblewrap or the sandbox check exited with status {error.returncode}"
            )
        print(f"eph overlay probe: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
