"""Emit one host snapshot. Only systemd supplies the optional NVIDIA executable."""

import json
import math
import os
import re
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path


def network() -> dict[str, dict[str, int]]:
    counters = {}
    for line in Path("/proc/net/dev").read_text().splitlines()[2:]:
        name, values = line.rsplit(":", 1)
        fields = values.split()
        counters[name.strip()] = {
            "rx_bytes": int(fields[0]),
            "tx_bytes": int(fields[8]),
        }
    return counters


def descriptors(proc: Path) -> Iterator[tuple[int, Path]]:
    # Stream both directories so a large descriptor table cannot exhaust
    # memory before the caller applies its scan limit.
    with os.scandir(proc) as processes:
        for process in processes:
            if not process.name.isdecimal():
                continue
            try:
                if process.stat().st_uid != os.getuid():
                    continue
                with os.scandir(Path(process.path) / "fd") as files:
                    for fd in files:
                        yield int(process.name), Path(fd.path)
            except OSError:
                continue


def drm_clients(proc: Path, *, limit: int = 16384) -> tuple[list[dict], bool]:
    """Group shared descriptors by PCI device and DRM client, retaining all PIDs."""
    clients: dict[tuple[str, int], dict] = {}
    for count, (pid, fd) in enumerate(descriptors(proc)):
        if count >= limit:
            return list(clients.values()), True
        try:
            if not os.readlink(fd).startswith("/dev/dri/"):
                continue
            with (fd.parent.parent / "fdinfo" / fd.name).open() as source:
                text = source.read(16384)
        except OSError:
            # Processes and their descriptors can disappear between reads.
            continue
        fields = dict(re.findall(r"^([\w-]+):[ \t]+(\S+)", text, re.MULTILINE))
        pci = fields.get("drm-pdev")
        identifier = fields.get("drm-client-id", "")
        if not pci or not identifier.isdecimal():
            continue
        key = (pci, int(identifier))
        if key not in clients:
            if len(clients) >= 256:
                return list(clients.values()), True
            engines = re.findall(
                r"^drm-engine-([\w-]+):\s+(\d+) ns$", text, re.MULTILINE
            )
            clients[key] = {
                "pci": pci,
                "client_id": key[1],
                "engine_ns": {k: int(v) for k, v in engines},
                "pids": [],
            }
        pids = clients[key]["pids"]
        if pid not in pids:
            pids.append(pid)
    return list(clients.values()), False


def metric(value: str) -> float | None:
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except ValueError:
        return None


def nvidia(smi: str, driver: Path) -> list[dict] | None:
    # NVML may initialize every GPU even when querying just one.
    try:
        devices = list(driver.glob("????:??:??.?"))
        if not devices or any(
            (device / "power/runtime_status").read_text().strip() != "active"
            for device in devices
        ):
            return None
        output = subprocess.check_output(
            [
                smi,
                "--query-gpu=index,power.draw,utilization.gpu,memory.used",
                "--format=csv,noheader,nounits",
            ],
            stdin=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=3,
            text=True,
        )
        result = []
        for line in output.splitlines():
            index, watts, busy, memory = line.split(",")
            result.append(
                {
                    "index": int(index),
                    "watts": metric(watts),
                    "utilization_pct": metric(busy),
                    "memory_mib": metric(memory),
                }
            )
        return result
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


if __name__ == "__main__":
    if os.geteuid() == 0:
        sys.exit("eph: refusing to collect telemetry as root")
    clients, limited = drm_clients(Path("/proc"))
    snapshot = {
        "version": 1,
        "monotonic_ns": time.monotonic_ns(),
        "network": network(),
        "drm_clients": clients,
        "drm_scan_limited": limited,
        "nvidia": (
            nvidia(sys.argv[1], Path("/sys/bus/pci/drivers/nvidia"))
            if len(sys.argv) == 2
            else None
        ),
    }
    print(json.dumps(snapshot, allow_nan=False))
