"""Exercise named sessions through independent launcher invocations."""

import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def check_sessions(launcher: str, workspace: Path) -> None:
    def invoke(*args: str, cwd: Path = workspace, status: int = 0) -> str:
        result = subprocess.run(
            [launcher, *args], cwd=cwd, capture_output=True, text=True, timeout=15
        )
        assert result.returncode == status, (args, result)
        return result.stdout

    (workspace / ".git").mkdir()
    (workspace / "sub").mkdir()
    marker = workspace / "marker"
    marker.write_text("host")
    use = ("session", "use", "list", "--")
    invoke("true", status=2)
    invoke("--", "true", status=2)
    invoke("session", "use", "../bad", "--", "true", status=2)
    invoke("session", "use", "list", "true", status=2)
    assert invoke("session", "list") == ""
    invoke(
        *use,
        "sh",
        "-ec",
        'echo saved > "$HOME/session-test"; rm marker; touch /tmp/once; '
        "mkdir locked; touch locked/file; ln -s .. locked/link; chmod 000 locked; exit 17",
        status=17,
    )
    assert marker.read_text() == "host"
    assert not (Path.home() / "session-test").exists()
    assert invoke("session", "list", cwd=workspace / "sub") == "list\n"
    assert invoke("session", "list", cwd=Path.home()) == ""
    assert (
        invoke(
            *use,
            "sh",
            "-ec",
            'test ! -e ../marker; test ! -e /tmp/once; cat "$HOME/session-test"',
            cwd=workspace / "sub",
        )
        == "saved\n"
    )
    clean = ("sh", "-ec", 'test ! -e "$HOME/session-test"; test -f marker')
    invoke("session", "use", "other", "--", *clean)
    invoke("session", "destroy", "other")
    invoke("session", "reset", "list")
    assert invoke("session", "list") == "list\n"
    invoke(*use, *clean)
    assert invoke(*use, "ls", "-A", f"/var/tmp/eph-{os.getuid()}") == ""

    with subprocess.Popen(
        [launcher, *use, "sh", "-c", "echo ready; read line"],
        cwd=workspace,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as active:
        assert active.stdout and active.stdout.readline() == "ready\n"
        invoke(*use, "true", status=1)
        invoke("session", "destroy", "list", status=1)
        active.communicate("done\n", timeout=5)
    invoke("session", "destroy", "list")
    assert invoke("session", "list") == ""


if __name__ == "__main__":
    with TemporaryDirectory(dir="/tmp") as directory:
        check_sessions(sys.argv[1], Path(directory))
