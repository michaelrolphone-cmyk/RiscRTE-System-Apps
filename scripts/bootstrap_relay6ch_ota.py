#!/usr/bin/env python3
"""Migrate one identified factory relay to its OTA layout using esptool 4.8.1."""
import argparse
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import struct
import tempfile
from types import SimpleNamespace

from upload_relay6ch_ota import image_info

SECTOR = 0x1000
LAYOUT_SIZE = 0x800000
FLASH_CAPACITIES = {"8MB": LAYOUT_SIZE, "16MB": 2 * LAYOUT_SIZE}
TABLE = 0x8000
FACTORY = 0x50000
OTADATA = 0x4A000
KEY = 0x4C000
LEGACY = {
    "nvs": (1, 2, 0x9000, 0x40000), "phy_init": (1, 1, 0x49000, SECTOR),
    "factory": (0, 0, FACTORY, 0x300000),
}
TARGET = {
    **LEGACY, "otadata": (1, 0, OTADATA, 2 * SECTOR), "ota_key": (1, 0x40, KEY, SECTOR),
    "ota_0": (0, 0x10, 0x350000, 0x200000), "ota_1": (0, 0x11, 0x550000, 0x200000),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def entries(table):
    partitions = {}
    for pos in range(0, len(table) - 31, 32):
        row = table[pos:pos + 32]
        if row[:16] == b"\xeb\xeb" + b"\xff" * 14:
            require(row[16:] == hashlib.md5(table[:pos]).digest(), "Partition table MD5 mismatch")
            require(table[pos+32:] == b"\xff" * (len(table)-pos-32), "Extra data follows partition table")
            return partitions
        magic, typ, sub, start, size, label, flags = struct.unpack("<2sBBII16sI", row)
        name = label.rstrip(b"\0").decode("ascii")
        require(magic == b"\xaaP" and name not in partitions and not flags, "Invalid or protected partition table")
        partitions[name] = (typ, sub, start, size)
    raise ValueError("Missing partition table checksum")


def atomic(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temp, path)
            directory = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            if temp.exists():
                temp.unlink()


def save_state(path, record):
    atomic(path, (json.dumps(record, indent=2) + "\n").encode())


def padded(data):
    return data + b"\xff" * (-len(data) % SECTOR)


def check_esp_image(image):
    require(len(image) >= 56 and image[0] == 0xE9 and image[12:14] == b'\x09\x00',
            "Expected ESP32-S3 image")
    require(image[23] == 1 and hashlib.sha256(image[:-32]).digest() == image[-32:],
            "Incomplete ESP32-S3 image")


def load_release(package, manifest_sha):
    raw = (package / "flash-manifest.json").read_bytes()
    require(sha(raw) == manifest_sha, "Release manifest differs from the supplied SHA-256")
    manifest = json.loads(raw)
    require(manifest["profile"] == "waveshare-esp32-s3-relay-6ch" and manifest["chip"] == "esp32s3"
            and manifest["flash_bytes"] == LAYOUT_SIZE, "Wrong release profile or flash size")
    def checked(component):
        name = component["asset"]
        require(Path(name).name == name, "Invalid component filename")
        data = (package / name).read_bytes()
        require(len(data) == component["size_bytes"] and sha(data) == component["sha256"],
                "Release checksum or size mismatch for " + name)
        return data

    components = manifest["components"]
    require(len(components) == 3 and {x["offset"] for x in components} == {0, TABLE, FACTORY},
            "Unexpected USB release components")
    images = {x["offset"]: checked(x) for x in components}
    require(0 < len(images[0]) <= TABLE and 0 < len(images[TABLE]) <= SECTOR, "Oversized bootstrap metadata")
    require(entries(images[TABLE]) == TARGET, "Release has unexpected OTA partition layout")
    usb = manifest["usb_bootstrap"]
    wifi = manifest["ota_application"]
    require(usb["offset"] == FACTORY and next(x for x in components if x["offset"] == FACTORY)["asset"] == usb["asset"],
            "Factory component does not match USB bootstrap")
    require(checked(usb) == images[FACTORY], "Factory and USB image differ")
    app = checked(wifi)
    for image, info in [(images[FACTORY], usb), (app, wifi)]:
        embedded = image_info(image)
        require(embedded['app_sha256'] == info['app_sha256'] and embedded['version'] == info['version'],
                "Release manifest differs from embedded relay application digest or version")
    check_esp_image(images[0])
    require(usb["app_sha256"] != wifi["app_sha256"] and wifi["version"] == manifest["version"]
            and usb["version"] == wifi["version"] + "-usb",
            "Expected distinct USB bootstrap and final OTA release applications")
    return images


def enrollment(path, create):
    if not path.exists() and create:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent) as temp:
            temp.write(os.urandom(32))
            temp.flush()
            os.fsync(temp.fileno())
            try:
                os.link(temp.name, path)
            except FileExistsError:
                pass
            directory = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
    require(path.is_file() and not path.is_symlink() and path.stat().st_mode & 0o077 == 0,
            "Expected a private, regular 32-byte OTA key file")
    key = path.read_bytes()
    require(len(key) == 32 and key not in (bytes(32), b'\xff' * 32), "Invalid OTA enrollment key")
    return key


class SerialFlash:
    def __init__(self, port, mac, baud):
        import esptool
        require(esptool.__version__ == "4.8.1", "Use esptool==4.8.1 for the preserving bootstrap")
        self.api = esptool
        self.esp = esptool.detect_chip(port=port)
        try:
            actual_mac = ":".join("%02x" % x for x in self.esp.read_mac())
            require(self.esp.CHIP_NAME == "ESP32-S3" and actual_mac == mac, "Chip or eFuse MAC mismatch")
            require(not self.esp.secure_download_mode and not self.esp.get_flash_encryption_enabled()
                    and not self.esp.get_secure_boot_enabled(), "Protected device requires its own signed bootstrap")
            self.esp = self.esp.run_stub()
            if baud != 115200:
                self.esp.change_baud(baud)
            capacity = esptool.detect_flash_size(self.esp)
            require(capacity in FLASH_CAPACITIES, "Expected physical 8 or 16 MiB flash")
            self.flash_bytes = FLASH_CAPACITIES[capacity]
            self.esp.flash_set_parameters(self.flash_bytes)
            # A disconnected device must be identified again before resuming.
            self.esp.WRITE_FLASH_ATTEMPTS = 1
            self.needs_recovery = False
        except BaseException:
            self.close()
            raise

    def read(self, start, size):
        # esptool 4 accumulates immutable bytes internally. Bound the work per
        # transaction for full 16 MiB backups on small maintenance hosts.
        blocks = []
        for offset in range(start, start + size, 0x40000):
            length = min(0x40000, start + size - offset)
            data = self.esp.read_flash(offset, length)
            require(len(data) == length, "Incomplete flash read at 0x%x" % offset)
            blocks.append(data)
        return b"".join(blocks)

    def write(self, start, data):
        # Even on larger devices the authenticated package describes only the
        # lower 8 MiB. No USB operation writes either the OTA slots or saved NVS.
        limits = {0: TABLE, TABLE: SECTOR, OTADATA: 2 * SECTOR, KEY: SECTOR, FACTORY: LEGACY["factory"][3]}
        require(start in limits and 0 < len(data) <= limits[start] and len(data) % SECTOR == 0,
                "Write is outside the preserving migration sectors")
        source = io.BytesIO(data)
        source.name = "component-0x%x.bin" % start
        options = SimpleNamespace(chip="esp32s3", addr_filename=[(start, source)],
                                  flash_size="keep", flash_mode="keep", flash_freq="keep",
                                  compress=True, no_compress=False, no_stub=False, verify=False,
                                  force=False, encrypt=False, encrypt_files=None, erase_all=False,
                                  ignore_flash_encryption_efuse_setting=False)
        self.needs_recovery = True
        self.api.write_flash(self.esp, options)

    def reset(self):
        self.esp.hard_reset()

    def close(self):
        self.esp._port.close()


def migrate(board, images, key, root, mac, digest, backup_only=False, restore=False):
    state_path = root / "receipt.json"
    backup_path = root / "original-flash.bin"
    capacity = board.flash_bytes
    require(capacity in FLASH_CAPACITIES.values(), "Unsupported physical flash size")
    saved = state_path.exists()
    if saved:
        receipt = json.loads(state_path.read_text())
        require((receipt["mac"], receipt["release_manifest_sha256"]) == (mac, digest),
                "Backup directory belongs to another receiver or release")
        original = backup_path.read_bytes()
        require(capacity == receipt.get("physical_flash_bytes", LAYOUT_SIZE),
                "Physical flash size differs from this migration's backup")
        require(len(original) == capacity and sha(original) == receipt["backup_sha256"], "Backup checksum mismatch")
    else:
        require(not restore, "No migration to restore")
        original = board.read(0, capacity)
        require(len(original) == capacity, "Incomplete flash backup")
        require(entries(original[TABLE:TABLE + SECTOR]) == LEGACY,
                "Running table differs from supported legacy layout; use existing receipt for interrupted migration")
        require(original[FACTORY] == 0xe9, "Missing original factory application")
        atomic(backup_path, original)
        receipt = {"mac": mac, "release_manifest_sha256": digest, "backup_sha256": sha(original), "state": "backed_up",
                   "physical_flash_bytes": capacity, "layout_flash_bytes": LAYOUT_SIZE,
                   "upper_flash_bytes": capacity - LAYOUT_SIZE}
        save_state(state_path, receipt)
    if backup_only:
        require(receipt["state"] == "backed_up", "A migration already started; use its receipt")
        board.reset()
        return receipt
    if not restore:
        require(receipt["state"] not in ("restoring", "restore_reset_pending", "restored"), "This migration has been restored")
        key_sha = sha(key)
        require(receipt.get("key_sha256", key_sha) == key_sha, "Enrollment key differs from this migration")
        receipt["key_sha256"] = key_sha
    final = "restored" if restore else "written"
    pending = "restore_reset_pending" if restore else "reset_pending"
    if receipt["state"] == final:
        return receipt
    if receipt["state"] == pending:
        board.reset()
        receipt["state"] = final
        save_state(state_path, receipt)
        return receipt
    if saved and receipt["state"] == "backed_up":
        # The board may have run between --backup-only and installation.
        fresh = board.read(0, capacity)
        require(len(fresh) == capacity and entries(fresh[TABLE:TABLE + SECTOR]) == LEGACY,
                "Device layout changed since the original backup")
        if sha(fresh) != receipt["backup_sha256"]:
            # Save the new point-in-time snapshot under a separate immutable name.
            backup_path = root / ("before-write-" + sha(fresh) + ".bin")
            atomic(backup_path, fresh)
            receipt["write_backup_file"] = backup_path.name
            receipt["write_backup_sha256"] = sha(fresh)
        original = fresh
    elif "write_backup_file" in receipt:
        original = (root / receipt["write_backup_file"]).read_bytes()
        require(len(original) == capacity and sha(original) == receipt["write_backup_sha256"],
                "Pre-write backup checksum mismatch")
    # A restore preserves even data written by the application since the USB
    # installation. An interrupted write must still match its pre-write witness.
    phase = "restoring" if restore else "writing"
    settings = board.read(0x9000, OTADATA - 0x9000)
    if capacity > LAYOUT_SIZE:
        if receipt["state"] == "backed_up":
            # The original/fresh snapshot above was read in this same ROM session.
            upper_hash = sha(memoryview(original)[LAYOUT_SIZE:])
        else:
            upper_hash = sha(board.read(LAYOUT_SIZE, capacity - LAYOUT_SIZE))
        if receipt["state"] == phase and "before_upper_flash_sha256" in receipt:
            require(upper_hash == receipt["before_upper_flash_sha256"],
                    "Upper flash differs from the interrupted operation's pre-write witness")
        receipt["before_upper_flash_sha256"] = upper_hash
    if receipt["state"] == phase and "before_settings_sha256" in receipt:
        require(sha(settings) == receipt["before_settings_sha256"],
                "NVS or PHY differs from the interrupted operation's pre-write witness")
    receipt["before_settings_sha256"] = sha(settings)
    segments = [(FACTORY, padded(images[FACTORY])), (OTADATA, b'\xff' * (2 * SECTOR)),
                (KEY, padded(b'R6OTA001' + key)), (0, padded(images[0])), (TABLE, padded(images[TABLE]))]
    receipt["state"] = phase
    save_state(state_path, receipt)
    for offset, data in segments:
        if restore:
            data = original[offset:offset + len(data)]
        if board.read(offset, len(data)) != data:
            board.write(offset, data)
            require(board.read(offset, len(data)) == data, "Readback failed at 0x%x" % offset)
    require(board.read(0x9000, OTADATA - 0x9000) == settings, "NVS or PHY changed during bootstrap")
    if capacity > LAYOUT_SIZE:
        after = sha(board.read(LAYOUT_SIZE, capacity - LAYOUT_SIZE))
        require(after == receipt["before_upper_flash_sha256"], "Upper flash changed during bootstrap")
        receipt["preserved_upper_flash_sha256"] = after
    receipt["preserved_storage_sha256"] = sha(settings)
    receipt["factory_app_sha256"] = sha(original[FACTORY:FACTORY+len(images[FACTORY])]) if restore else sha(images[FACTORY])
    receipt["partition_table_sha256"] = sha(board.read(TABLE, SECTOR))
    receipt["preserved_nvs_sha256"] = sha(settings[:LEGACY["nvs"][3]])
    receipt["preserved_phy_sha256"] = sha(settings[LEGACY["nvs"][3]:])
    receipt["state"] = pending
    save_state(state_path, receipt)
    board.reset()
    receipt["state"] = final
    save_state(state_path, receipt)
    return receipt


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--port", required=True)
    cli.add_argument("--mac", required=True, type=str.lower)
    cli.add_argument("--package", required=True, type=Path)
    cli.add_argument("--manifest-sha256", required=True)
    cli.add_argument("--key-file", required=True, type=Path)
    cli.add_argument("--backup-dir", required=True, type=Path)
    cli.add_argument("--baud", type=int, default=460800)
    action = cli.add_mutually_exclusive_group()
    action.add_argument("--backup-only", action="store_true")
    action.add_argument("--restore", action="store_true", help="Restore the USB-written sectors from this backup")
    args = cli.parse_args()
    require(re.fullmatch(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", args.mac), "Expected six-byte eFuse MAC")
    images = load_release(args.package, args.manifest_sha256)
    args.backup_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(not args.backup_dir.is_symlink() and args.backup_dir.stat().st_mode & 0o077 == 0,
            "Use a private backup directory (mode 0700)")
    with (args.backup_dir / "bootstrap.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        # Restoring uses backup bytes including the original key sector, never a new credential.
        receipt_path = args.backup_dir / "receipt.json"
        previous = json.loads(receipt_path.read_text()) if receipt_path.exists() else {}
        # A completed command can be retried without resetting a live board again.
        if previous and previous["state"] == ("restored" if args.restore else "written"):
            require((previous["mac"], previous["release_manifest_sha256"]) == (args.mac, args.manifest_sha256),
                    "Backup directory belongs to another receiver or release")
            print(json.dumps(previous))
            return
        key = bytes(32)
        if not (args.backup_only or args.restore):
            key = enrollment(args.key_file, previous.get("state", "backed_up") == "backed_up")
        board = SerialFlash(args.port, args.mac, args.baud)
        try:
            result = migrate(board, images, key, args.backup_dir, args.mac, args.manifest_sha256,
                             args.backup_only, args.restore)
            print(json.dumps(result))
        except BaseException:
            if not board.needs_recovery and previous.get("state") not in ("writing", "restoring"):
                board.reset()
            raise
        finally:
            board.close()


if __name__ == "__main__":
    main()
