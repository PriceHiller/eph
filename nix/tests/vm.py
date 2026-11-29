"""Integration tests invoked by the NixOS VM test driver."""

import shlex
from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import PurePosixPath
from typing import Protocol


class Machine(Protocol):
    def wait_for_unit(self, unit: str, /) -> None: ...
    def succeed(self, command: str, /) -> str: ...


def check_eph(
    machine: Machine,
    subtest: Callable[[str], AbstractContextManager[None]],
    launcher: str,
    guest_scripts: str,
) -> None:
    machine.wait_for_unit("multi-user.target")
    scripts = PurePosixPath(guest_scripts)
    cases = (
        ("disposable writes, read-only system, and private tmp", "filesystem.py"),
        ("inherited environment and pinned Bubblewrap", "environment.py"),
        ("nested user namespaces are allowed", "namespaces.py"),
        ("socket creation is blocked without the relay", "sockets.py"),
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
