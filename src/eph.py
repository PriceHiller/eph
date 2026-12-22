"""Run commands offline in workspace-scoped filesystem sessions."""

import errno
import fcntl
import hashlib
import os
import platform
import pwd
import re
import shutil
import socket
import stat
import struct
import subprocess
import sys
from pathlib import Path
from typing import NoReturn

LIBEXEC = Path(__file__).resolve().parents[1] / "libexec"
BWRAP = str(LIBEXEC / "bwrap")
RESTRICT = str(LIBEXEC / "restrict")
SYSTEMD_PROXY = "/run/eph-systemd-proxy/bus"
TELEMETRY = "/run/eph-telemetry/socket"
HOST_RELAY = "/run/nix-daemon-relay/socket"
SANDBOX_RELAY = "/nix/var/nix/daemon-socket/socket"
SESSION_ROOT = Path(f"/var/tmp/eph-{os.getuid()}")
USAGE = """usage: eph session use ID -- command [args...]
       eph session list
       eph session reset ID
       eph session destroy ID"""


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


def session_root() -> Path:
    home = Path(pwd.getpwuid(os.getuid()).pw_dir).resolve(strict=True)
    workspace = workspace_for(Path.cwd(), home)
    key = hashlib.sha256(os.fsencode(home) + b"\0" + os.fsencode(workspace)).hexdigest()
    root = SESSION_ROOT / key
    for directory in (SESSION_ROOT, root):
        directory.mkdir(mode=0o700, exist_ok=True)
        info = directory.lstat()
        if (
            not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != 0o700
        ):
            raise ValueError(f"unsafe session directory: {directory}")
    return root


def remove_session(session: Path) -> None:
    # Commands may have left read-only directories in the upper layer.
    for parent, children, _ in os.walk(session):
        for child in children:
            path = Path(parent) / child
            if not path.is_symlink():
                path.chmod(0o700)
    shutil.rmtree(session)


def session_command(args: list[str]) -> int:
    if args == ["--help"]:
        print(USAGE)
        return 0
    command = []
    match args:
        case ["list"]:
            for entry in sorted(session_root().iterdir()):
                if not entry.name.startswith(".") and entry.is_dir():
                    print(entry.name)
            return 0
        case ["reset" | "destroy", name]:
            pass
        case ["use", name, "--", first, *rest] if first:
            command = [first, *rest]
        case _:
            print(USAGE, file=sys.stderr)
            return 2
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", name):
        print("eph: invalid session ID", file=sys.stderr)
        return 2

    root = session_root()
    session = root / name
    if not command and not session.is_dir():
        raise ValueError(f"unknown session: {name}")
    lock_path = root / f".{name}.lock"
    with lock_path.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError(f"session is busy: {name}") from None
        # Destroy may have replaced the session between open and flock.
        if not os.path.samestat(os.fstat(lock.fileno()), lock_path.stat()):
            raise ValueError(f"session changed: {name}")
        if command:
            session.mkdir(mode=0o700, exist_ok=True)
        if not stat.S_ISDIR(session.lstat().st_mode):
            raise ValueError(f"unsafe session directory: {session}")
        if command:
            run(command, session, lock.fileno())
        remove_session(session)
        if args[0] == "reset":
            session.mkdir(mode=0o700)
        else:
            lock_path.unlink()
    return 0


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
    families = [socket.AF_INET, socket.AF_INET6, socket.AF_NETLINK]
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
    probe = subprocess.run([RESTRICT, "--supported"], env={}, check=False)
    if probe.returncode not in (0, 1):
        raise ValueError("could not determine whether Unix sockets can be isolated")
    return probe.returncode == 0


def relay_available(path: str) -> bool:
    try:
        relay = os.lstat(path)
    except (FileNotFoundError, PermissionError):
        return False
    if not stat.S_ISSOCK(relay.st_mode):
        raise ValueError(f"expected a Unix socket at {path}")
    return True


def run(command: list[str], session: Path, lock_fd: int) -> NoReturn:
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
        if overlaps(path, SESSION_ROOT):
            raise ValueError(f"overlay overlaps session storage: {path}")
        if any(overlaps(path, p) for p in reserved):
            raise ValueError(f"overlay overlaps a reserved path: {path}")
        if os.statvfs(path).f_flag & os.ST_NOEXEC:
            raise ValueError(f"cannot overlay a noexec path: {path}")

    runtime_dir = f"/run/user/{user.pw_uid}"
    mounts = [
        "--ro-bind",
        "/",
        "/",
        "--dev",
        "/dev",
        "--perms",
        "1777",
        "--tmpfs",
        str(temp),
    ]
    # Without a login session, the mount point may be missing on read-only /run.
    if Path(runtime_dir).is_dir():
        mounts.extend(("--perms", "0700", "--tmpfs", runtime_dir))
    else:
        mounts.extend(("--tmpfs", "/run/user", "--perms", "0700", "--dir", runtime_dir))
    mounts.extend(("--tmpfs", str(SESSION_ROOT)))
    os.set_inheritable(lock_fd, True)
    mounts.extend(("--sync-fd", str(lock_fd)))
    # Mount the overlays after /tmp so a workspace under host /tmp is visible.
    for index, path in enumerate(overlays):
        mounts.extend(("--overlay-src", str(path)))
        upper = session / f"upper-{index}"
        work = session / f"work-{index}"
        upper.mkdir(exist_ok=True)
        work.mkdir(exist_ok=True)
        mounts.extend(("--overlay", str(upper), str(work), str(path)))

    relay_env: list[str] = []
    sockets: list[str] = []
    allow_unix = unix_socket_isolation_supported()
    if allow_unix and relay_available(HOST_RELAY):
        mounts.extend(
            (
                "--tmpfs",
                str(Path(SANDBOX_RELAY).parent),
                "--ro-bind",
                HOST_RELAY,
                SANDBOX_RELAY,
            )
        )
        relay_env.extend(("--setenv", "NIX_REMOTE", "daemon"))
        sockets.append(SANDBOX_RELAY)
    if allow_unix and relay_available(SYSTEMD_PROXY):
        sockets.append(SYSTEMD_PROXY)
        relay_env.extend(
            (
                "--setenv",
                "DBUS_SYSTEM_BUS_ADDRESS",
                f"unix:path={SYSTEMD_PROXY}",
                "--setenv",
                "SYSTEMCTL_FORCE_BUS",
                "1",
            )
        )
    if allow_unix and relay_available(TELEMETRY):
        sockets.append(TELEMETRY)
    # Signal isolation also applies when seccomp blocks Unix sockets.
    command = [RESTRICT, *sockets, "--", *command]

    filter_fd = socket_filter(allow_unix=allow_unix)
    for name in os.listdir("/proc/self/fd"):
        fd = int(name)
        if fd > 2 and fd not in (filter_fd, lock_fd):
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
            "--unshare-ipc",
            "--unshare-net",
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
            *relay_env,
            "--seccomp",
            str(filter_fd),
            "--",
            *command,
        ],
        os.environ,
    )


def main() -> int:
    command = sys.argv[1:]
    if command == ["--help"]:
        print(USAGE)
        return 0
    if not command or command[0] != "session":
        print(USAGE, file=sys.stderr)
        return 2
    try:
        if os.geteuid() == 0:
            raise ValueError("do not run eph as root")
        return session_command(command[1:])
    except (OSError, ValueError) as error:
        print(f"eph: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
