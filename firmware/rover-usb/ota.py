#!/usr/bin/env python3
"""Update one commissioned rover module from its extracted release archive."""
import argparse
import hashlib
import hmac
import http.client
import ipaddress
import json
from pathlib import Path
import re
import secrets
import socket
import sqlite3
import sys
import time

import install as usb
import upload_ota

RECEIVER = "rover-gimbal-s3"
DRIVE_HOST = "rover-step-280f94"
ROUTES = Path.home() / ".local/share/biome-robot-vision/device-routes.sqlite3"


def camera_host():
    if ROUTES.is_file():
        with sqlite3.connect(ROUTES.as_uri() + "?mode=ro", uri=True) as db:
            row = db.execute("SELECT host FROM routes WHERE device_id=?", (RECEIVER,)).fetchone()
        if row:
            return str(ipaddress.IPv4Address(row[0]))
    raise ValueError("No current rover-gimbal-s3 route. Connect the camera or pass --host with its station IP.")


def get_json(host, path, headers=None):
    conn = http.client.HTTPConnection(host, timeout=4)
    try:
        conn.request("GET", path, headers=headers or {})
        response = conn.getresponse()
        if response.status != 200:
            raise OSError(f"Drive returned HTTP {response.status}")
        body = response.read(2049)
        if len(body) > 2048:
            raise ValueError("Unexpected drive response size")
        return json.loads(body)
    finally:
        conn.close()


def drive_state(host, password):
    key = hmac.digest(password.encode(), b"rover-drive-state-key-v1", "sha256")
    challenge = f"{int(time.time())}.{secrets.token_hex(16)}"
    def mac(message):
        return hmac.new(key, message.encode(), hashlib.sha256).hexdigest()
    state = get_json(host, "/api/drive-state?challenge=" + challenge,
                     {"Authorization": "RoverState " + mac("read:" + challenge)})
    resource, boot = state["resource"], state["boot_id"]
    epoch, mask = state["motion_epoch"], state["physical_mask"]
    if (resource != usb.DRIVE_RESOURCE or not re.fullmatch("[0-9a-f]{32}", boot)
            or type(epoch) is not int or epoch < 0 or type(mask) is not int or not 0 <= mask <= 15):
        raise ValueError("Unexpected drive identity or state")
    expected = mac("\n".join(["drive-state-v1", challenge, resource, boot, str(epoch), str(mask)]))
    if not hmac.compare_digest(expected, state["proof"]):
        raise ValueError("Drive identity proof failed")
    if mask:
        raise ValueError("Release the drive controls before updating")
    version = get_json(host, "/version")
    if (version["host"] != DRIVE_HOST or version["slot"] not in ("app0", "app1")
            or version["ota_port"] != 3232 or version["outputs_ready"] is not True):
        raise ValueError("Drive OTA is unavailable")
    return boot, version["slot"], version["build"]


def update_drive(host, cfg, release, *, check):
    password = cfg["drive_ota_password"]
    boot, slot, current = drive_state(host, password)
    if check:
        print("Verified commissioned drive", host, current, slot)
        return 0
    try:
        upload_ota.send_image(host, (usb.ROOT / "firmware.bin").read_bytes(), password)
    except (OSError, RuntimeError) as error:
        print(f"Transfer reply incomplete ({type(error).__name__}). Checking the physical boot.", file=sys.stderr)
    deadline = time.monotonic() + 100
    while time.monotonic() < deadline:
        try:
            new_boot, new_slot, current = drive_state(host, password)
            if new_boot != boot and new_slot != slot and current == release:
                print("Verified physical drive boot", current, new_slot)
                return 0
        except (OSError, http.client.HTTPException):
            pass
        time.sleep(1)
    raise RuntimeError("The drive did not confirm the expected release in the alternate OTA slot")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", help="Current station IPv4 address or LAN hostname")
    parser.add_argument("--check", action="store_true", help="Read the live target without uploading")
    parser.add_argument("--profile", type=Path, default=usb.PROFILE)
    args = parser.parse_args()
    chip = usb.image_manifest()
    manifest = json.loads((usb.ROOT / "manifest.json").read_text())
    if args.profile.stat().st_mode & 0o077:
        raise ValueError("Private profile requires owner-only permissions")
    cfg = json.loads(args.profile.read_text())
    if chip == "esp32c3":
        host = socket.gethostbyname(args.host or DRIVE_HOST + ".local")
        return update_drive(host, cfg, manifest["release"], check=args.check)
    host = socket.gethostbyname(args.host or camera_host())
    if cfg["receiver_id"] != RECEIVER or not re.fullmatch("[a-f0-9]{64}", cfg["camera_ota_key"]):
        raise ValueError("Invalid S3 identity or recovery key in private profile")
    if args.check:
        state = upload_ota.board_state(host, RECEIVER, recovery=True)
        print("Observed front camera", host, state["firmware"], state["running_partition"])
        return 0
    ok = upload_ota.install(host, RECEIVER, usb.ROOT, manifest["sha256"]["firmware.bin"],
                            manifest["release"], recovery_key=cfg["camera_ota_key"])
    return 0 if ok else 3


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
        sys.exit(str(error))
