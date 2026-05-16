"""Print SmartCam device information.

Usage:
    SMARTCAM_PASSWORD=... python examples/print_device_info.py 192.168.1.50
"""

from __future__ import annotations

import json
import os
import sys

from smartcam_local import SmartCamClient


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: print_device_info.py <camera-host>", file=sys.stderr)
        return 2

    password = os.environ.get("SMARTCAM_PASSWORD")
    if not password:
        print("SMARTCAM_PASSWORD is required", file=sys.stderr)
        return 2

    camera = SmartCamClient(host=sys.argv[1], username="admin", password=password)
    print(json.dumps(camera.device_info(), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
