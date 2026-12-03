import hashlib
import json
import struct
import tempfile
import unittest
from pathlib import Path

import bootstrap_relay6ch_ota as ota
from test_upload_relay6ch_ota import application


def partition_table(parts):
    data = b"".join(struct.pack("<2sBBII16sI", b"\xaaP", *values, label.encode(), 0)
                    for label, values in parts.items())
    return (data + b'\xeb\xeb' + b'\xff'*14 + hashlib.md5(data).digest()).ljust(3072, b'\xff')


def image(marker):
    header = bytearray(24)
    header[0], header[12], header[23] = 0xe9, 9, 1
    data = header + bytes([marker]) * 280
    return data + hashlib.sha256(data).digest()


class Board:
    def __init__(self, flash_bytes=ota.LAYOUT_SIZE):
        self.flash_bytes = flash_bytes
        self.data = bytearray(b'\xff' * flash_bytes)
        table = partition_table(ota.LEGACY)
        self.data[ota.TABLE:ota.TABLE + len(table)] = table
        self.data[ota.FACTORY:ota.FACTORY+4096] = ota.padded(image(7))
        self.data[0x9000:ota.OTADATA] = b'X' * (ota.OTADATA-0x9000)
        self.writes = []
        self.resets = 0
        self.fail = None

    def read(self, start, size):
        return bytes(self.data[start:start+size])

    def write(self, start, data):
        self.writes.append(start)
        self.data[start:start+len(data)] = data
        if self.fail == start:
            self.fail = None
            raise OSError("interrupted")

    def reset(self):
        self.resets += 1


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.board = Board()
        self.old = bytes(self.board.data)
        self.images = {0: image(1), ota.FACTORY: application('2.2.0-usb'), ota.TABLE: partition_table(ota.TARGET)}
        self.args = (self.root, "30:ed:a0:d9:5f:24", "abcd")

    def run_install(self, **kwargs):
        return ota.migrate(self.board, self.images, b'K'*32, *self.args, **kwargs)

    def test_preserves_identity_and_changes_only_install_sectors(self):
        receipt = self.run_install()
        self.assertEqual(receipt["state"], "written")
        self.assertEqual(self.old, (self.root / "original-flash.bin").read_bytes())
        self.assertEqual(self.board.read(0x9000, ota.OTADATA-0x9000), self.old[0x9000:ota.OTADATA])
        self.assertEqual(self.board.read(ota.KEY, 40), b"R6OTA001"+b'K'*32)
        self.assertEqual(self.board.writes, [ota.FACTORY, ota.KEY, 0, ota.TABLE])
        self.assertEqual(ota.entries(self.board.read(ota.TABLE, 4096)), ota.TARGET)
        self.assertEqual(self.board.data[0x350000:], self.old[0x350000:])
        restored = self.run_install(restore=True)
        self.assertEqual(restored["state"], "restored")
        self.assertEqual(self.board.data, self.old)

    def test_interrupted_write_resumes_against_immutable_backup(self):
        self.board.fail = ota.KEY
        with self.assertRaises(OSError):
            self.run_install()
        self.assertEqual(self.board.resets, 0)
        self.run_install()
        self.assertEqual(self.board.resets, 1)
        self.assertEqual(self.board.writes.count(ota.KEY), 1)
        self.assertEqual(self.old, (self.root / "original-flash.bin").read_bytes())

    def test_crash_before_reset_recovers_without_rewrite(self):
        reset = self.board.reset
        self.board.reset = lambda: (_ for _ in ()).throw(OSError("lost reset"))
        with self.assertRaises(OSError):
            self.run_install()
        self.assertEqual(json.loads((self.root/"receipt.json").read_text())["state"], "reset_pending")
        self.board.reset = reset
        before = list(self.board.writes)
        self.assertEqual(self.run_install()["state"], "written")
        self.assertEqual(self.board.writes, before)
        self.assertEqual(self.board.resets, 1)

    def test_backup_only_takes_fresh_snapshot_if_live_nvs_changes(self):
        receipt = self.run_install(backup_only=True)
        self.assertEqual(receipt["state"], "backed_up")
        self.assertEqual(self.board.writes, [])
        self.board.data[0x9000] = 123
        self.run_install()
        self.assertEqual(self.board.data[0x9000], 123)
        self.assertEqual((self.root / "original-flash.bin").read_bytes(), self.old)
        self.assertEqual(next(self.root.glob("before-write-*")).stat().st_size, ota.LAYOUT_SIZE)

    def test_unknown_device_table_and_tampered_backup_refused(self):
        self.board.data[ota.TABLE] ^= 1
        with self.assertRaises(ValueError):
            self.run_install()
        self.assertFalse(self.board.writes)
        self.board.data[ota.TABLE] ^= 1
        self.run_install(backup_only=True)
        (self.root / "original-flash.bin").write_bytes(b"damage")
        with self.assertRaisesRegex(ValueError, "Backup checksum"):
            self.run_install()
        self.assertFalse(self.board.writes)

    def test_16_mib_board_is_fully_backed_up_preserved_on_resume_and_restore(self):
        self.board = Board(16 << 20)
        for offset in range(ota.LAYOUT_SIZE, self.board.flash_bytes, 127):
            self.board.data[offset] = offset % 251
        original = bytes(self.board.data)
        upper = ota.sha(original[ota.LAYOUT_SIZE:])
        self.board.fail = ota.KEY
        with self.assertRaises(OSError):
            self.run_install()
        self.assertEqual((self.root / "original-flash.bin").read_bytes(), original)
        for restore in (False, True):
            result = self.run_install(restore=restore)
            self.assertEqual(result["physical_flash_bytes"], 16 << 20)
            self.assertEqual(result["layout_flash_bytes"], 8 << 20)
            self.assertEqual(result["preserved_upper_flash_sha256"], upper)
            self.assertEqual(result["preserved_storage_sha256"], ota.sha(original[0x9000:ota.OTADATA]))
        self.assertEqual(self.board.data, original)
        self.assertTrue(all(offset < ota.LAYOUT_SIZE for offset in self.board.writes))

    def test_changed_upper_region_blocks_resume_before_additional_writes(self):
        self.board = Board(16 << 20)
        self.board.fail = ota.FACTORY
        with self.assertRaises(OSError):
            self.run_install()
        self.board.data[-1] = 123
        with self.assertRaisesRegex(ValueError, "Upper flash differs"):
            self.run_install()
        self.assertEqual(self.board.writes, [ota.FACTORY])
        self.assertEqual(self.board.resets, 0)

    def test_upper_change_during_write_prevents_16_mib_commit(self):
        self.board = Board(16 << 20)
        write = self.board.write
        def corrupt_upper(start, data):
            write(start, data)
            if start == ota.KEY:
                self.board.data[-1] = 0x11
        self.board.write = corrupt_upper
        with self.assertRaisesRegex(ValueError, "Upper flash changed"):
            self.run_install()
        self.assertEqual(json.loads((self.root/"receipt.json").read_text())["state"], "writing")
        self.assertEqual(self.board.resets, 0)

    def test_previous_8_mib_backup_receipt_resumes(self):
        record = self.run_install(backup_only=True)
        for field in ("physical_flash_bytes", "layout_flash_bytes", "upper_flash_bytes"):
            del record[field]
        (self.root/"receipt.json").write_text(json.dumps(record))
        self.assertEqual(self.run_install()["state"], "written")

    def test_backup_for_different_physical_size_cannot_authorize_writes(self):
        self.run_install(backup_only=True)
        self.board = Board(16 << 20)
        with self.assertRaisesRegex(ValueError, "Physical flash size differs"):
            self.run_install()
        self.assertFalse(self.board.writes)

    def test_serial_writer_enforces_bootstrap_only_ranges(self):
        writer = ota.SerialFlash.__new__(ota.SerialFlash)
        for offset, size in [(ota.LAYOUT_SIZE, ota.SECTOR), (0x9000, ota.SECTOR),
                             (0x350000, ota.SECTOR), (ota.KEY, 2 * ota.SECTOR), (ota.TABLE, 1)]:
            with self.subTest(offset=offset, size=size), self.assertRaisesRegex(ValueError, "outside"):
                writer.write(offset, bytes(size))

    def test_key_creation_is_private_and_repeatable(self):
        path = self.root / "key"
        key = ota.enrollment(path, True)
        self.assertEqual(len(key), 32)
        self.assertEqual(key, ota.enrollment(path, True))
        path.chmod(0o644)
        with self.assertRaises(ValueError):
            ota.enrollment(path, False)

    def test_release_pins_distinct_images_layout_and_checksums(self):
        components = []
        for pos, name in [(0, "boot.bin"), (ota.TABLE, "table.bin"), (ota.FACTORY, "usb.bin")]:
            data = self.images[pos]
            (self.root/name).write_bytes(data)
            components.append(dict(asset=name, size_bytes=len(data), sha256=ota.sha(data), offset=pos))
        usb = dict(components[-1], app_sha256=self.images[ota.FACTORY][-32:].hex(), version="2.2.0-usb")
        release = application()
        (self.root/"wifi.bin").write_bytes(release)
        wifi = dict(asset="wifi.bin", size_bytes=len(release), sha256=ota.sha(release),
                    app_sha256=release[-32:].hex(), version="2.2.0")
        manifest = dict(version="2.2.0", profile="waveshare-esp32-s3-relay-6ch", chip="esp32s3", flash_bytes=ota.LAYOUT_SIZE,
                        components=components, usb_bootstrap=usb, ota_application=wifi)
        content = json.dumps(manifest).encode()
        (self.root/"flash-manifest.json").write_bytes(content)
        self.assertEqual(ota.load_release(self.root, ota.sha(content)), self.images)
        for asset, version in ((usb, '2.2.0-usb'), (wifi, '2.2.0')):
            with self.subTest(component=version):
                binary = self.root/asset["asset"]
                original = binary.read_bytes()
                # A valid ESP application with matched packaging checksums still lacks the updater.
                old = application(version, updater=False)
                binary.write_bytes(old)
                fields = dict(sha256=ota.sha(old), app_sha256=old[-32:].hex(), size_bytes=len(old))
                clone = json.loads(content)
                if version.endswith("-usb"):
                    clone['usb_bootstrap'].update(fields)
                    clone['components'][-1].update(fields)
                else:
                    clone['ota_application'].update(fields)
                new_manifest = json.dumps(clone).encode()
                (self.root/"flash-manifest.json").write_bytes(new_manifest)
                with self.assertRaisesRegex(ValueError, 'lacks.*OTA updater'):
                    ota.load_release(self.root, ota.sha(new_manifest))
                self.assertEqual(self.board.writes, [])
                binary.write_bytes(original)
        (self.root/"flash-manifest.json").write_bytes(content)
        (self.root/"wifi.bin").write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "checksum"):
            ota.load_release(self.root, ota.sha(content))


if __name__ == "__main__":
    unittest.main()
