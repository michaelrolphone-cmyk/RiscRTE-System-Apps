#!/usr/bin/env python3
"""Exercise actual diagnostic records and the unchanged 169-aim gimbal raster."""
from pathlib import Path
import argparse
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--arduinojson", type=Path, required=True,
                        help="Pinned ArduinoJson 6.21.5 src directory")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory(prefix="gimbal-diagnostics-") as directory:
        common = ["c++", "-std=c++11", "-Wall", "-Wextra", "-Werror",
                  "-I", str(root / "test_gimbal"),
                  "-I", str(root / "test_gimbal/diagnostic_stubs"),
                  "-I", str(root / "test_gimbal/panic_stubs"),
                  "-I", str(root / "gimbal/include"),
                  "-isystem", str(root / "overlay/test/lidar_adapter/stubs"),
                  "-isystem", str(root / "overlay/test/bno_optional/stubs"),
                  "-I", str(args.arduinojson)]
        for name, sources in (
            ("records", [root / "test_gimbal/test_diagnostics.cpp"]),
            ("panic", [root / "test_gimbal/test_panic.cpp"]),
            ("raster", [root / "test_gimbal/test_gimbal.cpp", root / "gimbal/src/rover_gimbal.cpp"]),
        ):
            binary = Path(directory) / name
            subprocess.run(common + [str(p) for p in sources] + ["-o", str(binary)], check=True)
            subprocess.run([str(binary)], check=True, timeout=15)


if __name__ == "__main__":
    main()
