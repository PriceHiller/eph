"""Run a command offline with disposable home and workspace writes."""

import errno
import os
import platform
import pwd
import socket
import stat
import struct
import subprocess
import sys
from pathlib import Path
from typing import NoReturn

LIBEXEC = Path(__file__).resolve().parents[1] / "libexec"
BWRAP = str(LIBEXEC / "bwrap")
ALLOW_NIX_RELAY = str(LIBEXEC / "allow-nix-relay")
HOST_RELAY = "/run/nix-daemon-relay/socket"
SANDBOX_RELAY = "/nix/var/nix/daemon-socket/socket"


def workspace_for(cwd: Path, home: Path) -> Path:
    # Also recognize worktrees, where .git is a file.
    for directory in (cwd, *cwd.parents):
        if directory in (home, Path("/")):
            break
        if (directory / ".git").exists():
            return directory
    return cwd


def overlaps(a: Path, b: Path) -> bool:
    return a == b or a in b.parents or b in a.parents


def socket_filter(*, allow_unix: bool) -> int:
    # Classic BPF over struct seccomp_data. Only native Linux ABIs are allowed.
    # Block io_uring as well so it cannot open sockets on the command's behalf.
    arch, socket_nr = {
        "x86_64": (0xC000003E, 41),
        "aarch64": (0xC00000B7, 198),
    }[platform.machine()]
    kill = 0x80000000
    deny = 0x00050000 | errno.EPERM
    program = [
        (0x20, 0, 0, 4),  # Load AUDIT_ARCH.
        (0x15, 1, 0, arch),
        (0x06, 0, 0, kill),
        (0x20, 0, 0, 0),  # Load syscall number.
        (0x45, 0, 1, 1 << 30),  # Reject the x32 syscall bit.
        (0x06, 0, 0, kill),
    ]
    for syscall in (425, 426, 427):  # io_uring_{setup,enter,register}
        program.extend(((0x15, 0, 1, syscall), (0x06, 0, 0, deny)))
    # Bubblewrap's private network namespace has only loopback.
    families = [socket.AF_INET, socket.AF_INET6]
    if allow_unix:
        families.append(socket.AF_UNIX)
    program.append((0x15, 0, len(families) + 2, socket_nr))
    program.append((0x20, 0, 0, 16))  # Low word of args[0] (socket family).
    for index, family in enumerate(families):
        program.append((0x15, len(families) - index, 0, family))
    program.append((0x06, 0, 0, deny))
    program.append((0x06, 0, 0, 0x7FFF0000))  # Allow everything else.

    fd = os.memfd_create("eph-seccomp")
    bytecode = b"".join(struct.pack("=HBBI", *insn) for insn in program)
    if os.write(fd, bytecode) != len(bytecode):
        raise OSError("incomplete seccomp filter write")
    _ = os.lseek(fd, 0, os.SEEK_SET)
    os.set_inheritable(fd, True)
    return fd


def unix_socket_isolation_supported() -> bool:
    probe = subprocess.run([ALLOW_NIX_RELAY, "--supported"], env={}, check=False)
    if probe.returncode not in (0, 1):
        raise ValueError("could not determine whether Unix sockets can be isolated")
    return probe.returncode == 0


def nix_relay_available() -> bool:
    try:
        relay = os.lstat(HOST_RELAY)
    except FileNotFoundError:
        return False
    if not stat.S_ISSOCK(relay.st_mode):
        raise ValueError(f"expected a Unix socket at {HOST_RELAY}")
    return True


def run(command: list[str]) -> NoReturn:
    if os.geteuid() == 0:
        raise ValueError("do not run eph as root")
    if platform.machine() not in ("x86_64", "aarch64"):
        raise ValueError("no seccomp filter for this architecture")

    user = pwd.getpwuid(os.getuid())
    home = Path(user.pw_dir).resolve(strict=True)
    cwd = Path.cwd()
    reserved = tuple(
        map(Path, ("/bin", "/dev", "/etc", "/nix", "/proc", "/run", "/sys", "/usr"))
    )
    temp = Path("/tmp")
    overlays = [home]
    if overlaps(home, temp):
        raise ValueError(f"home overlaps {temp}: {home}")
    if not cwd.is_relative_to(home):
        workspace = workspace_for(cwd, home)
        if overlaps(workspace, home) or workspace == temp or workspace in temp.parents:
            raise ValueError(f"workspace overlaps home or covers {temp}: {workspace}")
        overlays.append(workspace)
    for path in overlays:
        if any(overlaps(path, p) for p in reserved):
            raise ValueError(f"overlay overlaps a reserved path: {path}")
        if os.statvfs(path).f_flag & os.ST_NOEXEC:
            raise ValueError(f"cannot overlay a noexec path: {path}")

    system = Path("/run/current-system").resolve(strict=True)
    if Path("/nix/store") not in system.parents:
        raise ValueError("expected /run/current-system to resolve into /nix/store")
    runtime_dir = f"/run/user/{user.pw_uid}"
    mounts = [
        "--ro-bind",
        "/",
        "/",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--tmpfs",
        "/sys",
        "--tmpfs",
        "/run",
        "--perms",
        "0700",
        "--dir",
        runtime_dir,
        "--symlink",
        str(system),
        "/run/current-system",
        "--perms",
        "1777",
        "--tmpfs",
        str(temp),
    ]
    # Mount the overlays after /tmp so a workspace under host /tmp is visible.
    for path in overlays:
        mounts.extend(("--overlay-src", str(path), "--tmp-overlay", str(path)))

    nix_env: list[str] = []
    allow_unix = unix_socket_isolation_supported()
    use_nix = allow_unix and nix_relay_available()
    if use_nix:
        mounts.extend(
            (
                "--tmpfs",
                str(Path(SANDBOX_RELAY).parent),
                "--ro-bind",
                HOST_RELAY,
                SANDBOX_RELAY,
            )
        )
        nix_env = ["--setenv", "NIX_REMOTE", "daemon"]
    if allow_unix:
        # Apply Landlock before any caller-supplied program runs with AF_UNIX.
        relay = SANDBOX_RELAY if use_nix else "--no-relay"
        command = [ALLOW_NIX_RELAY, relay, *command]

    filter_fd = socket_filter(allow_unix=allow_unix)
    for name in os.listdir("/proc/self/fd"):
        fd = int(name)
        if fd > 2 and fd != filter_fd:
            try:
                os.close(fd)
            except OSError as error:
                if error.errno != errno.EBADF:
                    raise

    os.execve(
        BWRAP,
        [
            BWRAP,
            "--unshare-user",
            "--unshare-pid",
            "--unshare-ipc",
            "--unshare-net",
            "--unshare-uts",
            "--hostname",
            "eph",
            "--cap-drop",
            "ALL",
            "--die-with-parent",
            "--new-session",
            *mounts,
            "--chdir",
            str(cwd),
            "--setenv",
            "HOME",
            str(home),
            "--setenv",
            "USER",
            user.pw_name,
            "--setenv",
            "LOGNAME",
            user.pw_name,
            "--setenv",
            "TMPDIR",
            "/tmp",
            "--setenv",
            "XDG_RUNTIME_DIR",
            runtime_dir,
            *nix_env,
            "--seccomp",
            str(filter_fd),
            "--",
            *command,
        ],
        os.environ,
    )


def main() -> int:
    command = sys.argv[1:]
    if command == ["--help"] or not command:
        print(
            "usage: eph [--] command [args...]",
            file=sys.stdout if command else sys.stderr,
        )
        return 0 if command else 2
    if command[0] == "--":
        command = command[1:]
    if not command:
        print("eph: missing command", file=sys.stderr)
        return 2
    try:
        run(command)
    except (OSError, ValueError) as error:
        print(f"eph: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
