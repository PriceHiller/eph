"""Run a command in a disposable, offline view of the current workspace."""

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

SANDBOX_HOME = "/tmp/.eph-home"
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
    if allow_unix:
        program.extend(
            (
                (0x15, 0, 4, socket_nr),
                (0x20, 0, 0, 16),  # Low word of args[0] (socket family).
                (0x15, 1, 0, socket.AF_UNIX),
                (0x06, 0, 0, deny),
                (0x20, 0, 0, 0),  # Restore syscall number.
            )
        )
    else:
        program.extend(((0x15, 0, 1, socket_nr), (0x06, 0, 0, deny)))
    for syscall in (425, 426, 427):  # io_uring_{setup,enter,register}
        program.extend(((0x15, 0, 1, syscall), (0x06, 0, 0, deny)))
    program.append((0x06, 0, 0, 0x7FFF0000))  # Allow everything else.

    fd = os.memfd_create("eph-seccomp")
    bytecode = b"".join(struct.pack("=HBBI", *insn) for insn in program)
    if os.write(fd, bytecode) != len(bytecode):
        raise OSError("incomplete seccomp filter write")
    _ = os.lseek(fd, 0, os.SEEK_SET)
    os.set_inheritable(fd, True)
    return fd


def nix_relay_available() -> bool:
    try:
        relay = os.lstat(HOST_RELAY)
    except FileNotFoundError:
        return False
    if not stat.S_ISSOCK(relay.st_mode):
        raise ValueError(f"expected a Unix socket at {HOST_RELAY}")
    probe = subprocess.run([ALLOW_NIX_RELAY, "--supported"], env={}, check=False)
    if probe.returncode not in (0, 1):
        raise ValueError("could not determine whether the Nix relay can be isolated")
    return probe.returncode == 0


def run(command: list[str]) -> NoReturn:
    if os.geteuid() == 0:
        raise ValueError("do not run eph as root")
    if platform.machine() not in ("x86_64", "aarch64"):
        raise ValueError("no seccomp filter for this architecture")

    user = pwd.getpwuid(os.getuid())
    home = Path(user.pw_dir)
    cwd = Path.cwd()
    workspace = workspace_for(cwd, home)
    if workspace == home or workspace in home.parents:
        raise ValueError("run from a project directory, not your home or an ancestor")

    # Make tool entry points available at their usual paths, not all of /run,
    # /nix/var/nix, or the caller's home. Follow profile symlinks at mount time.
    tools = [
        Path("/nix/store"),
        Path("/run/current-system"),
        Path("/etc/profiles/per-user") / user.pw_name,
        Path("/nix/var/nix/profiles/default"),
        Path("/nix/profile"),
        *(
            home / path
            for path in (
                ".nix-profile",
                ".local/state/nix/profile",
                ".local/bin",
                ".local/share/npm",
                ".local/share/bun",
                ".local/share/poetry/bin",
                ".local/share/cargo/bin",
                ".local/share/Dotnet",
                ".local/share/go/bin",
            )
        ),
        Path("/usr/local/go"),
    ]
    reserved = [
        Path("/" + name)
        for name in ("dev", "proc", "sys", "run", "nix", "etc", "bin", "usr")
    ]
    if any(overlaps(workspace, p) for p in (*tools, *reserved, Path(SANDBOX_HOME))):
        raise ValueError(f"workspace overlaps a reserved path: {workspace}")
    if workspace == Path("/tmp") or workspace in Path("/tmp").parents:
        raise ValueError("run from a project directory, not /tmp")

    mounts = ["--ro-bind", "/nix/store", "/nix/store"]
    for path in tools[1:]:
        if path.is_dir():
            mounts.extend(("--ro-bind", str(path.resolve(strict=True)), str(path)))
    for name in ("passwd", "group", "nsswitch.conf", "ssl/certs/ca-certificates.crt"):
        path = Path("/etc") / name
        if path.is_file():
            mounts.extend(("--ro-bind", str(path.resolve(strict=True)), str(path)))
    for name in ("/bin/sh", "/usr/bin/env"):
        target = Path(name).resolve(strict=True)
        if Path("/nix/store") not in target.parents:
            raise ValueError(f"expected {name} to resolve into /nix/store")
        mounts.extend(("--symlink", str(target), name))

    # Keep only PATH entries backed by the explicit tool mounts. Never take a
    # launcher dependency from PATH, and never pass through host credentials.
    path_entries: list[str] = []
    for entry in os.get_exec_path():
        path = Path(entry)
        if not path.is_absolute() or ".." in path.parts:
            continue
        if any(tool == path or tool in path.parents for tool in tools):
            path_entries.append(str(path))
    path_entries.extend(
        (
            f"/etc/profiles/per-user/{user.pw_name}/bin",
            "/run/current-system/sw/bin",
            "/bin",
            "/usr/bin",
        )
    )

    nix_env: list[str] = []
    use_nix = nix_relay_available()
    if use_nix:
        mounts.extend(("--ro-bind", HOST_RELAY, SANDBOX_RELAY))
        nix_env = [
            "--setenv",
            "NIX_REMOTE",
            "daemon",
            "--setenv",
            "NIX_CONFIG",
            "extra-experimental-features = nix-command flakes",
        ]
        # Apply Landlock after Bubblewrap mounts the relay but before any
        # caller-supplied program can run with AF_UNIX enabled.
        command = [ALLOW_NIX_RELAY, SANDBOX_RELAY, *command]

    filter_fd = socket_filter(allow_unix=use_nix)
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
            "--disable-userns",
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
            "--proc",
            "/proc",
            "--dev",
            "/dev",
            "--perms",
            "1777",
            "--tmpfs",
            "/tmp",
            "--perms",
            "0700",
            "--dir",
            SANDBOX_HOME,
            *mounts,
            "--overlay-src",
            str(workspace),
            "--tmp-overlay",
            str(workspace),
            "--chdir",
            str(cwd),
            "--clearenv",
            "--setenv",
            "HOME",
            SANDBOX_HOME,
            "--setenv",
            "USER",
            user.pw_name,
            "--setenv",
            "LOGNAME",
            user.pw_name,
            "--setenv",
            "PATH",
            ":".join(dict.fromkeys(path_entries)),
            "--setenv",
            "TMPDIR",
            "/tmp",
            *nix_env,
            "--seccomp",
            str(filter_fd),
            "--",
            *command,
        ],
        {},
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
