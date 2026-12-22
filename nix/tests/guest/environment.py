"""Check inherited environment and launcher lookup from the guest."""

import argparse
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def check_environment(launcher: Path, home: Path) -> None:
    tools = home / "tool-bin"
    tools.mkdir()
    for name in ("bwrap", "eph-path-test"):
        executable = tools / name
        _ = shutil.copyfile(Path(__file__).with_name(name + ".sh"), executable)
        executable.chmod(0o755)
    _ = subprocess.run(
        [launcher, "session", "use", "env", "--", sys.executable, __file__],
        cwd=home,
        env={
            **os.environ,
            "PATH": f"{tools}:{os.environ['PATH']}",
            "NIX_CONFIG": "show-trace = true",
            "TMPDIR": "/var/tmp",
            "XDG_RUNTIME_DIR": str(home),
            "EXPECTED_HOSTNAME": os.uname().nodename,
            "EXPECTED_CPUS": Path("/sys/devices/system/cpu/online").read_text(),
        },
        check=True,
    )


def check_sandbox() -> None:
    assert os.uname().nodename == os.environ["EXPECTED_HOSTNAME"]
    online = Path("/sys/devices/system/cpu/online")
    assert online.read_text() == os.environ["EXPECTED_CPUS"]
    assert Path("/run/systemd/system").is_dir()
    for path in ("/sys", "/run"):
        assert os.statvfs(path).f_flag & os.ST_RDONLY, path
    assert os.environ["NIX_CONFIG"] == "show-trace = true"
    assert os.environ["TMPDIR"] == "/tmp"
    runtime = Path(os.environ["XDG_RUNTIME_DIR"])
    assert runtime == Path(f"/run/user/{os.getuid()}")
    metadata = runtime.stat()
    assert metadata.st_uid == os.getuid()
    assert stat.S_IMODE(metadata.st_mode) == 0o700
    (runtime / "eph-test").touch(exist_ok=False)
    output = subprocess.check_output(["eph-path-test"], text=True)
    assert output.strip() == "caller-path", output


if __name__ == "__main__":
    if len(sys.argv) == 1:
        check_sandbox()
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        _ = parser.add_argument("launcher", type=Path)
        args = parser.parse_args()
        with TemporaryDirectory(dir=Path.home()) as directory:
            check_environment(args.launcher, Path(directory))
