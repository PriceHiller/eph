"""Read a single snapshot from the optional Eph telemetry socket."""

import json
import socket
import sys
import time


def main() -> None:
    if len(sys.argv) != 1:
        sys.exit("usage: eph-telemetry")
    deadline = time.monotonic() + 8
    data = bytearray()
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(8)
        client.connect("/run/eph-telemetry/socket")
        while True:
            client.settimeout(max(0, deadline - time.monotonic()))
            chunk = client.recv(65536)
            if not chunk:
                break
            data.extend(chunk)
            if len(data) > 1024 * 1024:
                sys.exit("eph-telemetry: oversized snapshot")
    snapshot = json.loads(data)
    if not isinstance(snapshot, dict) or snapshot.get("version") != 1:
        sys.exit("eph-telemetry: unsupported snapshot")
    print(json.dumps(snapshot))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        sys.exit(f"eph-telemetry: {error}")
