#!/usr/bin/env python3
"""Install one driving rover module over a named USB serial port."""
import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROFILE = Path.home() / "Library/Application Support/BiomeRTE/rover-replacement/provision.json"
OFFSETS = {"bootloader.bin": 0, "partitions.bin": 0x8000, "boot_app0.bin": 0xe000, "firmware.bin": 0x10000}

def image_manifest():
    data = json.loads((ROOT / "manifest.json").read_text())
    chip = data["chip"]
    if chip not in ("esp32c3", "esp32s3") or set(data["sha256"]) != set(OFFSETS):
        raise ValueError("Unknown release manifest")
    for name, expected in data["sha256"].items():
        if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"{name} hash differs from its release manifest")
    return data

def camera_nvs(cfg, out):
    keys = [("rover-factory", [("ssid", "string", cfg["ssid"]), ("password", "string", cfg["wifi_password"]),
                               ("admin", "string", cfg["camera_admin_password"])]),
            ("rover-push", [("host", "string", cfg["sensor_host"]), ("port", "u16", cfg["sensor_port"]),
                            ("token", "string", cfg["sensor_token"])]),
            ("rear-ota", [("key", "string", cfg["camera_ota_key"])])]
    if not re.fullmatch("[0-9a-f]{64}", cfg["camera_ota_key"]) or not 12 <= len(cfg["camera_admin_password"].encode()) <= 31:
        raise ValueError("Invalid camera admin credential or OTA key")
    if not cfg["sensor_host"] or not cfg["sensor_token"] or not 0 < cfg["sensor_port"] < 65536:
        raise ValueError("Missing sensor receiver settings")
    with tempfile.TemporaryDirectory() as work:
        src = Path(work) / "nvs.csv"
        with src.open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["key", "type", "encoding", "value"])
            for ns, fields in keys:
                w.writerow([ns, "namespace", "", ""])
                for key, enc, value in fields:
                    w.writerow([key,"data",enc,value])
        subprocess.run([sys.executable, "-m", "esp_idf_nvs_partition_gen", "generate", str(src), str(out),
                        "0x5000"], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if out.stat().st_size != 0x5000:
        raise ValueError("Generated NVS size differs from the camera partition")

def esptool(chip, port, *args, capture=False):
    return subprocess.run([sys.executable, "-m", "esptool", "--chip", chip, "--port", port, *args],
                          check=True, capture_output=capture, text=True)

def usb_mac(chip, port):
    output = esptool(chip, port, "read_mac", capture=True).stdout.lower()
    found = re.search(r"mac:\s*((?:[0-9a-f]{2}:){5}[0-9a-f]{2})\b", output)
    if not found:
        raise RuntimeError("Unable to establish physical USB MAC")
    if chip == "esp32c3" and found[1] != "14:63:93:94:0f:28":
        raise ValueError("The connected C3 does not match the commissioned drive MAC")
    return found[1]

def observed_at():
    return datetime.now(timezone.utc).isoformat()

def write_receipt(name, data):
    dest = PROFILE.with_name(name)
    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=dest.parent, delete=False) as out:
        json.dump(data, out, indent=2)
    os.replace(out.name, dest)
    return dest

def drive_release(line, expected):
    info = re.fullmatch(r"STEP_INFO (rover-drive\.[^ ]+) [^ ]+ [^ ]+ [^ ]+", line)
    if info and info[1] != expected:
        raise ValueError(f"Connected drive reports {info[1]}; this installer expects {expected}")
    return info is not None

def provision_drive(port, cfg, expected):
    import serial
    cmd = "\t".join(["PROVISION", cfg["ssid"], cfg["wifi_password"], cfg["drive_ota_password"]]).encode() + b"\n"
    deadline = time.monotonic() + 50
    while time.monotonic() < deadline:
        try:
            with serial.Serial(port, 115200, timeout=0.3, write_timeout=2) as dev:
                announced = False
                while time.monotonic() < deadline:
                    if not announced:
                        dev.write(b"INFO\n")
                    line = dev.readline().strip()
                    if not announced and drive_release(line.decode("ascii", "replace"), expected):
                        dev.write(cmd)
                        dev.flush()
                        announced = True
                    if announced and line == b"STEP_PROVISION_OK":
                        return
                    if announced and line == b"STEP_PROVISION_FAILED":
                        raise RuntimeError("Device rejected provisioning")
        except serial.SerialException:
            time.sleep(0.25)
    raise RuntimeError("Unable to confirm C3 serial provisioning")

DRIVE_RESOURCE = "stepper.c3.146393940f28"
DRIVE_SCOPES = ["cap.offer", "provider.poll", "cap.fenced", "stream.attach",
                "offer:device.outputs.stream:1", "resource:" + DRIVE_RESOURCE]

def commission_drive(port, expected):
    import serial
    deadline = time.monotonic() + 100
    next_check = 0
    fp = None
    release_seen = False
    last_phase = None
    approved = False
    call = None
    approval_id = uuid.uuid4().hex
    gateway = Path.home() / ".local/share/biome-mac-terminal"
    if (gateway / "mac_provider.py").is_file():
        sys.path.insert(0, str(gateway))
        from mac_provider import invoke
        call = invoke
    receipt = PROFILE.with_name("drive-commissioning.json")
    receipt.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    while time.monotonic() < deadline:
        try:
            with serial.Serial(port, 115200, timeout=0.75, write_timeout=2) as dev:
                while time.monotonic() < deadline:
                    dev.write(b"SOCKET\n" if release_seen else b"INFO\n")
                    line = dev.readline().decode("ascii", "replace").strip()
                    if not release_seen:
                        release_seen = drive_release(line, expected)
                        time.sleep(0.25)
                        continue
                    state = re.fullmatch(r"STEP_SOCKET phase=([\w-]+) resource=([\w.]+) actor=([0-9a-f]{64}) connected=[01] clock=[01]", line)
                    if not state or state[2] != DRIVE_RESOURCE:
                        time.sleep(0.25)
                        continue
                    if fp is not None and fp != state[3]:
                        raise RuntimeError("Physical identity changed during commissioning")
                    fp = state[3]
                    args = {"fingerprint": fp, "scopes": DRIVE_SCOPES}
                    ready = state[1] in ("awaiting-control-session", "socket-connected")
                    data = {"source":"usb", "port":port, "resource":DRIVE_RESOURCE, "fingerprint":fp,
                            "mac":"14:63:93:94:0f:28", "firmware":expected, "observed_at":observed_at(),
                            "phase":state[1], "registered":ready, "operation":"pair.approve", "arguments":args}
                    if state[1] != last_phase:
                        write_receipt(receipt.name, data)
                        last_phase = state[1]
                    if ready:
                        print(f"Signed output offer confirmed by {DRIVE_RESOURCE}. Physical fingerprint {fp}.")
                        return True
                    if state[1] == "awaiting-enrollment-approval" and call and not approved and time.monotonic() >= next_check:
                        try:
                            rows = call("pair.list", {}, uuid.uuid4().hex, "site")
                            candidate = next((r for r in rows if r.get("id") == fp), {})
                            if candidate.get("state") == "pending":
                                result = call("pair.approve", args, approval_id, "site")
                                approved = result.get("id") == fp and result.get("state") == "approved"
                            elif candidate.get("state") in ("approved", "enrolled"):
                                approved = True
                        except (RuntimeError, OSError, ValueError) as error:
                            print(f"Managed owner request unavailable ({type(error).__name__}).")
                            if type(error).__name__ == "OAuthAuthorizationLost":
                                call = None
                        next_check = time.monotonic() + 4
                    if state[1] == "awaiting-enrollment-approval" and not call:
                        print("Enrollment pending. Use the USB fingerprint and exact pair.approve arguments in", receipt)
                        return False
                    time.sleep(0.65)
        except serial.SerialException:
            time.sleep(0.5)
    print("Enrollment pending. Re-run --commission with the same USB port.")
    if fp:
        print("Observed physical fingerprint", fp, "and saved", receipt)
    return False

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", help="USB device, e.g. /dev/cu.usbmodem1101")
    parser.add_argument("--profile", type=Path, default=PROFILE)
    parser.add_argument("--prepare", action="store_true", help="Validate protected provisioning without opening USB")
    parser.add_argument("--commission", action="store_true", help="Recheck the physically connected C3 on its serial port without flashing")
    args=parser.parse_args()
    if not args.prepare and not args.port:
        parser.error("Select --port or --prepare")
    os.umask(0o077)
    manifest=image_manifest()
    chip=manifest["chip"]
    if args.commission:
        if args.prepare or chip != "esp32c3" or not args.port:
            parser.error("--commission requires the C3 package and --port")
        usb_mac(chip, args.port)
        return 0 if commission_drive(args.port, manifest["release"]) else 3
    if args.profile.stat().st_mode & 0o077:
        raise ValueError("Private profile requires owner-only permissions")
    cfg=json.loads(args.profile.read_text())
    if not 1 <= len(cfg["ssid"].encode()) <= 31 or not 8 <= len(cfg["wifi_password"].encode()) <= 63:
        raise ValueError("Invalid station credentials")
    if chip == "esp32c3" and (not 24 <= len(cfg["drive_ota_password"].encode()) <= 32 or
                              any(c in cfg[k] for c in "\r\n\t" for k in ("ssid","wifi_password","drive_ota_password"))):
        raise ValueError("Invalid C3 serial provisioning fields")
    with tempfile.TemporaryDirectory() as work:
        offsets = {offset: ROOT / name for name,offset in OFFSETS.items()}
        if chip == "esp32s3":
            nvs = Path(work) / "nvs.bin"
            camera_nvs(cfg, nvs)
            offsets[0x9000]=nvs
        if args.prepare:
            print(f"Verified {chip} release images and provisioning inputs.")
            return
        mac = usb_mac(chip, args.port)
        segments=[arg for offset,path in sorted(offsets.items()) for arg in (hex(offset),str(path))]
        esptool(chip,args.port,"write_flash",*segments)
        drive = chip == "esp32c3"
        write_receipt("drive-usb-flash.json" if drive else "camera-usb-flash.json",
                      {"source":"usb", "port":args.port, "mac":mac, "chip":chip, "observed_at":observed_at(),
                       "firmware":manifest["release"],
                       "app_sha256":hashlib.sha256((ROOT/"firmware.bin").read_bytes()).hexdigest(),
                       "esptool_write_verified":True})
        if drive:
            provision_drive(args.port,cfg,manifest["release"])
            print("C3 USB write and Riverhouse provisioning confirmed.")
            return 0 if commission_drive(args.port, manifest["release"]) else 3
        print(f"USB write and provisioning complete for {chip}.")
if __name__ == "__main__":
    sys.exit(main())
