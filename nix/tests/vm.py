"""Integration tests invoked by the NixOS VM test driver."""

import shlex
from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from test_driver.machine import QemuMachine as TestMachine


def check_eph(
    machine: "TestMachine",
    subtest: Callable[[str], AbstractContextManager[None]],
    launcher: str,
    guest_scripts: str,
) -> None:
    machine.wait_for_unit("multi-user.target")
    machine.wait_for_file("/run/eph-systemd-proxy/bus")
    scripts = PurePosixPath(guest_scripts)
    cases = (
        ("isolated writes, read-only system, and private tmp", "filesystem.py"),
        ("workspace-scoped filesystem sessions", "sessions.py"),
        ("inherited environment and pinned Bubblewrap", "environment.py"),
        ("visible PIDs, scoped signals, private IPC and network", "namespaces.py"),
        ("loopback and Unix socket isolation without the relay", "sockets.py"),
        ("relay policy allows renames but only the relay socket", "relay_policy.py"),
        ("filtered systemd queries", "systemd_proxy.py"),
        ("unsafe workspace is rejected before launch", "unsafe_workspace.py"),
    )
    for name, script in cases:
        with subtest(name):
            command = shlex.join(
                (
                    "runuser",
                    "-u",
                    "eph-test",
                    "--",
                    "python3",
                    str(scripts / script),
                    launcher,
                )
            )
            _ = machine.succeed(command + " 2>&1")
