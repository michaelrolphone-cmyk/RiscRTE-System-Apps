#!/usr/bin/env python3
"""Repair the factory OTA receiver on a relay migrated by bootstrap_relay6ch_ota."""
import argparse
import fcntl
import hashlib
import http.client
import json
from pathlib import Path
import re
import sys
import time

from bootstrap_relay6ch_ota import (
    FACTORY, FLASH_CAPACITIES, KEY, OTADATA, SECTOR, TABLE, SerialFlash, atomic,
    enrollment, load_release, padded, require, save_state, sha,
)
from upload_relay6ch_ota import image_info, observe, status


def outside_sha(data, length):
    hashed = hashlib.sha256()
    view = memoryview(data)
    hashed.update(view[:FACTORY])
    hashed.update(view[FACTORY+length:])
    return hashed.hexdigest()


def factory_boot(snapshot, info, device):
    return (snapshot.get("device") == device and snapshot.get("partition") == "factory"
            and snapshot.get("trial") == "factory" and snapshot.get("enrolled") is True
            and snapshot.get("version") == info["version"] and snapshot.get("app_sha256") == info["app_sha256"])


def prepare(args):
    mac = args.mac
    require(re.fullmatch(r"(?:[a-f0-9]{2}:){5}[a-f0-9]{2}", mac), "Invalid eFuse MAC")
    source = load_release(args.original_package, args.original_manifest_sha256)
    target = load_release(args.package, args.manifest_sha256)
    old, new = image_info(source[FACTORY]), image_info(target[FACTORY])
    require(old["version"] == "2.2.0-usb" and new["version"] == "2.2.1-usb",
            "This factory repair is for 2.2.0-usb to 2.2.1-usb")
    require(source[TABLE] == target[TABLE], "USB refresh cannot change the partition table")
    migration = json.loads((args.migration_dir / "receipt.json").read_text())
    key = enrollment(args.key_file, False)
    require(migration["state"] == "written" and migration["mac"] == mac
            and migration["release_manifest_sha256"] == args.original_manifest_sha256
            and migration["factory_app_sha256"] == old["sha256"] and migration["key_sha256"] == sha(key)
            and migration["partition_table_sha256"] == sha(padded(source[TABLE])),
            "Migration receipt does not match this board, source firmware, table or enrollment")
    return source, target[FACTORY], key, {
        "device": "relay6ch." + mac.replace(":", ""), "mac": mac,
        "original_manifest_sha256": args.original_manifest_sha256,
        "target_manifest_sha256": args.manifest_sha256, "key_sha256": sha(key),
        "capacity": migration["physical_flash_bytes"], "source": old, "target": new,
    }


def verify_flash_identity(data, source, key, plan):
    require(len(data) == plan["capacity"] and plan["capacity"] in FLASH_CAPACITIES.values(), "Wrong flash capacity")
    require(data[TABLE:TABLE+SECTOR] == padded(source[TABLE]), "Migrated partition table differs")
    require(data[:len(source[0])] == source[0], "Migrated bootloader differs")
    require(data[KEY:KEY+SECTOR] == padded(b"R6OTA001" + key), "Enrolled receiver key differs")
    require(data[OTADATA:OTADATA+2*SECTOR] == b"\xff" * (2*SECTOR),
            "OTA boot selection changed; refusing to modify the factory app")


def refresh(board, source, new, key, plan, directory, receipt, before, restore=False):
    """The caller holds the device lock; all USB reads and writes use one identified session."""
    backup_file = directory / "before-factory-refresh.bin"
    receipt_file = directory / "receipt.json"
    span = len(padded(new))
    require(board.flash_bytes == plan["capacity"], "Device capacity differs from migration receipt")
    current = board.read(0, board.flash_bytes)
    verify_flash_identity(current, source, key, plan)
    if not receipt:
        require(not restore and factory_boot(before, plan["source"], plan["device"]),
                "Current LAN factory boot does not match previous migration")
        require(current[FACTORY:FACTORY+len(source[FACTORY])] == source[FACTORY],
                "Current factory application differs from the original package")
        atomic(backup_file, current)
        receipt = {"plan": plan, "before": observe(before), "backup_sha256": sha(current),
                   "outside_before_sha256": outside_sha(current, span), "state": "writing"}
        save_state(receipt_file, receipt)
    require(receipt["plan"] == plan, "Receipt belongs to another board or release")
    backup = backup_file.read_bytes()
    require(len(backup) == board.flash_bytes and sha(backup) == receipt["backup_sha256"],
            "Invalid pre-refresh flash backup")
    verify_flash_identity(backup, source, key, plan)
    require(backup[FACTORY:FACTORY+len(source[FACTORY])] == source[FACTORY],
            "Backup has incorrect source application")
    state = receipt["state"]
    if restore and state not in ("restoring", "restore_reset_pending"):
        # Operational NVS can change after the new image first boots. Preserve
        # current state while recovering exactly the sectors the repair wrote.
        restore_before = outside_sha(current, span)
        if state == "writing":
            require(restore_before == receipt["outside_before_sha256"],
                    "Flash outside factory changed during the interrupted write")
        receipt["restore_outside_before_sha256"] = restore_before
        receipt["state"] = "restoring"
        save_state(receipt_file, receipt)
        state = "restoring"
    phase = "restoring" if restore else "writing"
    pending = "restore_reset_pending" if restore else "reset_pending"
    require(state in (phase, pending), "Cannot resume this phase of the factory refresh")
    protected = receipt["restore_outside_before_sha256" if restore else "outside_before_sha256"]
    expected = backup[FACTORY:FACTORY+span] if restore else padded(new)
    if state == phase:
        require(outside_sha(current, span) == protected, "Flash outside factory write differs from its pre-write witness")
        if current[FACTORY:FACTORY+span] != expected:
            board.write(FACTORY, expected)
        after = board.read(0, board.flash_bytes)
        actual = outside_sha(after, span)
        require(len(after) == board.flash_bytes and actual == protected,
                "Outside-factory readback failed; device held for recovery")
        require(after[FACTORY:FACTORY+span] == expected, "Factory application readback failed")
        receipt["restore_outside_after_sha256" if restore else "outside_after_sha256"] = actual
        receipt["factory_written_offset"] = FACTORY
        receipt["factory_written_sector_bytes"] = span
        receipt["state"] = pending
        save_state(receipt_file, receipt)
    else:
        require(current[FACTORY:FACTORY+span] == expected, "Factory application changed before reset confirmation")
    board.reset()
    receipt["state"] = "awaiting_restore_boot" if restore else "awaiting_boot"
    save_state(receipt_file, receipt)
    return receipt


def confirm_once(receipt, host, port):
    plan = receipt["plan"]
    restoring = receipt["state"] in ("restore_reset_pending", "awaiting_restore_boot", "restored")
    candidate = plan["source" if restoring else "target"]
    try:
        observation = status(host, port, plan["device"])
    except (ValueError, KeyError, OSError, http.client.HTTPException):
        return False
    if not factory_boot(observation, candidate, plan["device"]):
        return False
    if observation["boot_id"] in {receipt["before"]["boot_id"], receipt.get("restore_from_boot_id")}:
        return False
    receipt["restored_boot" if restoring else "confirmed_boot"] = observe(observation)
    receipt["state"] = "restored" if restoring else "confirmed"
    return True


def confirm(receipt, path, args):
    deadline = time.monotonic() + args.timeout
    while True:
        if confirm_once(receipt, args.host, args.ota_port):
            save_state(path, receipt)
            return True
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        time.sleep(min(2, remaining))


def execute(args):
    source, new, key, plan = prepare(args)
    root = args.recovery_dir
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(not root.is_symlink() and root.stat().st_mode & 0o077 == 0, "Use a private recovery directory")
    require(root.resolve() != args.migration_dir.resolve(), "Keep the original migration receipt separately")
    path = root / "receipt.json"
    receipt = json.loads(path.read_text()) if path.exists() else None
    require(not receipt or receipt["plan"] == plan, "Recovery directory belongs to a different board or release")
    state = receipt["state"] if receipt else None
    if args.verify_only:
        require(state in ("reset_pending", "restore_reset_pending", "awaiting_boot", "awaiting_restore_boot",
                          "confirmed", "restored"), "There is no completed write to verify")
        return confirm(receipt, path, args)
    restoring = args.restore or state in ("restoring", "restore_reset_pending", "awaiting_restore_boot", "restored")
    if state == ("restored" if restoring else "confirmed"):
        return True
    pending = "restore_reset_pending" if restoring else "reset_pending"
    if state == pending and confirm_once(receipt, args.host, args.ota_port):
        save_state(path, receipt)
        return True
    if state == ("awaiting_restore_boot" if restoring else "awaiting_boot"):
        return confirm(receipt, path, args)
    before = {}
    if not receipt:
        require(not restoring, "No prior refresh to restore")
        before = status(args.host, args.ota_port, plan["device"])
        require(factory_boot(before, plan["source"], plan["device"]), "Expected original enrolled factory app on LAN")
    elif restoring and state in ("confirmed", "awaiting_boot"):
        # An unbootable image is recoverable over USB. A working OTA slot is
        # independently disqualified by checking the actual OTA selection in ROM.
        try:
            before = status(args.host, args.ota_port, plan["device"])
        except (ValueError, KeyError, OSError, http.client.HTTPException):
            pass
        if before:
            require(factory_boot(before, plan["target"], plan["device"]), "Refusing to restore a different running app")
            receipt["restore_from_boot_id"] = before["boot_id"]
        elif "confirmed_boot" in receipt:
            receipt["restore_from_boot_id"] = receipt["confirmed_boot"]["boot_id"]
    board = SerialFlash(args.port, args.mac, args.baud)
    try:
        receipt = refresh(board, source, new, key, plan, root, receipt, before, restoring)
    except BaseException:
        if not board.needs_recovery and state not in ("writing", "restoring"):
            board.reset()
        raise
    finally:
        board.close()
    return confirm(receipt, path, args)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--original-package", required=True, type=Path)
    cli.add_argument("--original-manifest-sha256", required=True)
    cli.add_argument("--migration-dir", required=True, type=Path)
    cli.add_argument("--package", required=True, type=Path)
    cli.add_argument("--manifest-sha256", required=True)
    cli.add_argument("--key-file", required=True, type=Path)
    cli.add_argument("--recovery-dir", required=True, type=Path)
    cli.add_argument("--port", required=True, help="USB serial port")
    cli.add_argument("--mac", required=True, type=str.lower)
    cli.add_argument("--host", required=True, help="Relay's LAN address")
    cli.add_argument("--ota-port", type=int, default=3233)
    cli.add_argument("--baud", type=int, default=460800)
    cli.add_argument("--timeout", type=float, default=90)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--restore", action="store_true")
    mode.add_argument("--verify-only", action="store_true")
    args = cli.parse_args()
    with (args.migration_dir / "bootstrap.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        ok = execute(args)
    print(("Confirmed factory boot" if ok else "Factory boot verification pending"),
          "receipt", args.recovery_dir / "receipt.json")
    return 0 if ok else 3


if __name__ == "__main__":
    sys.exit(main())
