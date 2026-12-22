"""Exercise DRM and NVIDIA collection without requiring GPU hardware."""

import runpy
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

collector = runpy.run_path(sys.argv[1])
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    for pid in ("123", "456"):
        process = root / pid
        (process / "fd").mkdir(parents=True)
        (process / "fdinfo").mkdir()
        for fd in ("3", "4"):
            (process / "fd" / fd).symlink_to("/dev/dri/renderD128")
            (process / "fdinfo" / fd).write_text(
                "drm-client-id:\t9\ndrm-pdev:\t0000:00:02.0\n"
                "drm-engine-render:\t347 ns\ndrm-memory-local:\t64 KiB\n"
                "private:\tsecret\n"
            )
    clients, limited = collector["drm_clients"](root)
    assert not limited and len(clients) == 1
    assert sorted(clients[0].pop("pids")) == [123, 456]
    assert clients[0] == {
        "pci": "0000:00:02.0",
        "client_id": 9,
        "engine_ns": {"render": 347},
    }
    partial, limited = collector["drm_clients"](root, limit=1)
    assert limited and len(partial) == 1
    assert partial[0]["engine_ns"] == {"render": 347}

    power = root / "0000:01:00.0/power"
    power.mkdir(parents=True)
    status = power / "runtime_status"
    with patch("subprocess.check_output", return_value="0, 4.55, 3, 128\n") as smi:
        status.write_text("suspended\n")
        assert collector["nvidia"]("nvidia-smi", root) is None
        smi.assert_not_called()
        status.write_text("active\n")
        assert collector["nvidia"]("nvidia-smi", root) == [
            {"index": 0, "watts": 4.55, "utilization_pct": 3, "memory_mib": 128}
        ]
        smi.return_value = "0, NaN, [N/A], 128\n"
        assert collector["nvidia"]("nvidia-smi", root) == [
            {"index": 0, "watts": None, "utilization_pct": None, "memory_mib": 128}
        ]
        other = root / "0000:02:00.0/power"
        other.mkdir(parents=True)
        (other / "runtime_status").write_text("suspended\n")
        smi.reset_mock()
        assert collector["nvidia"]("nvidia-smi", root) is None
        smi.assert_not_called()
