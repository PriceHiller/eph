"""Check the Landlock policy used when the Nix relay is enabled."""

import socket
import subprocess
import sys
import tempfile
from pathlib import Path


def check_policy(directory: Path) -> None:
    source = directory / "source"
    destination = directory / "destination"
    source.mkdir()
    destination.mkdir()
    original = source / "metadata"
    original.write_text("metadata")
    renamed = original.rename(destination / original.name)
    linked = source / "linked"
    linked.hardlink_to(renamed)
    assert linked.samefile(renamed)

    with socket.socket(socket.AF_UNIX) as client:
        client.connect(str(directory / "relay.sock"))
    with socket.socket(socket.AF_UNIX) as client:
        client.connect(str(directory / "proxy.sock"))
    with socket.socket(socket.AF_UNIX) as client:
        try:
            client.connect(str(directory / "other.sock"))
        except PermissionError:
            pass
        else:
            raise AssertionError("Landlock allowed a connection to another socket")


def run_test(launcher: Path) -> None:
    helper = launcher.resolve().parents[1] / "libexec" / "restrict"
    probe = subprocess.run([helper, "--supported"], check=False)
    if probe.returncode == 1:
        print("Skipping relay policy test: Landlock ABI 9 is unavailable")
        return
    probe.check_returncode()

    with (
        tempfile.TemporaryDirectory() as tmp,
        socket.socket(socket.AF_UNIX) as relay,
        socket.socket(socket.AF_UNIX) as proxy,
        socket.socket(socket.AF_UNIX) as other,
    ):
        directory = Path(tmp)
        relay_path = directory / "relay.sock"
        relay.bind(str(relay_path))
        relay.listen()
        proxy_path = directory / "proxy.sock"
        proxy.bind(str(proxy_path))
        proxy.listen()
        other.bind(str(directory / "other.sock"))
        other.listen()
        command = [sys.executable, __file__, "--inside", tmp]
        _ = subprocess.run(
            [helper, relay_path, proxy_path, "--", *command],
            check=True,
        )


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--inside":
        check_policy(Path(sys.argv[2]))
    elif len(sys.argv) == 2:
        run_test(Path(sys.argv[1]))
    else:
        sys.exit("usage: relay_policy.py EPH")
