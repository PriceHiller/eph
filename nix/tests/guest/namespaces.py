"""Check host process visibility, namespace sharing and nested user namespaces."""

import os
import signal
import subprocess
import sys
from pathlib import Path


def namespace(name: str) -> str:
    return os.readlink(f"/proc/self/ns/{name}")


def check_namespaces(caller: int) -> None:
    assert os.statvfs("/proc").f_flag & os.ST_RDONLY
    assert Path(f"/proc/{caller}/stat").read_text().startswith(f"{caller} ")
    try:
        os.readlink(f"/proc/{caller}/root")
    except PermissionError:
        pass
    else:
        raise AssertionError("sandbox could follow its caller's process root")
    assert namespace("pid") == os.environ["HOST_PID_NS"]
    assert namespace("ipc") != os.environ["HOST_IPC_NS"]
    assert namespace("net") != os.environ["HOST_NET_NS"]
    try:
        os.kill(caller, signal.SIGCONT)
    except PermissionError:
        pass
    else:
        raise AssertionError("sandbox could signal its caller")
    with subprocess.Popen(["cat"], stdin=subprocess.PIPE) as child:
        child.terminate()
        assert child.wait(timeout=5) == -signal.SIGTERM
    _ = subprocess.run(["unshare", "--user", "--", "true"], check=True)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--inside":
        check_namespaces(int(sys.argv[2]))
    elif len(sys.argv) == 2:
        _ = subprocess.run(
            [
                sys.argv[1],
                "session",
                "use",
                "ns",
                "--",
                sys.executable,
                __file__,
                "--inside",
                str(os.getpid()),
            ],
            env={
                **os.environ,
                "HOST_PID_NS": namespace("pid"),
                "HOST_IPC_NS": namespace("ipc"),
                "HOST_NET_NS": namespace("net"),
            },
            cwd=Path.home(),
            check=True,
        )
    else:
        sys.exit("usage: namespaces.py EPH")
