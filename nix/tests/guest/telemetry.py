"""Compare host and sandbox views of the same VM."""

import json
import socket
import subprocess
import sys
from pathlib import Path


def snapshot() -> dict:
    return json.loads(subprocess.check_output(["eph-telemetry"], timeout=10))


if sys.argv[1] == "--inside":
    assert socket.if_nameindex() == [(1, "lo")]
    first = snapshot()
    second = snapshot()
    assert first["monotonic_ns"] < second["monotonic_ns"]
    assert first["nvidia"] is None
    assert first["network"][sys.argv[2]]["rx_bytes"] >= int(sys.argv[3])
    assert not Path("/dev/dri").exists()
else:
    interface = next(name for _, name in socket.if_nameindex() if name != "lo")
    rx = Path(f"/sys/class/net/{interface}/statistics/rx_bytes").read_text().strip()
    launch = [sys.argv[1], "session", "use", "metrics", "--"]
    subprocess.run(
        [*launch, sys.executable, __file__, "--inside", interface, rx],
        cwd=Path.home(),
        check=True,
    )
