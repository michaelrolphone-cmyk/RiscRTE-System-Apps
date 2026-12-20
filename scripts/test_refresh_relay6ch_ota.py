import json
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

import bootstrap_relay6ch_ota as base
import refresh_relay6ch_ota as refresh
from test_bootstrap_relay6ch_ota import Board, image, partition_table
from test_upload_relay6ch_ota import application


class FactoryRefreshTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = {0: image(11), base.TABLE: partition_table(base.TARGET),
                       base.FACTORY: application('2.2.0-usb')}
        self.new = application('2.2.1-usb')
        self.key = bytes(range(32))
        self.board = Board(16 << 20)
        for pos, data in self.source.items():
            self.board.data[pos:pos+len(base.padded(data))] = base.padded(data)
        self.board.data[base.KEY:base.KEY+base.SECTOR] = base.padded(b'R6OTA001'+self.key)
        self.board.data[-3] = 19
        self.board.data[0x350000] = 0x12
        self.plan = {'capacity': self.board.flash_bytes, 'device': 'relay6ch.30eda0d95f24',
                     'source': refresh.image_info(self.source[base.FACTORY]),
                     'target': refresh.image_info(self.new)}
        self.initial = bytes(self.board.data)
        self.before = self.state('source', '1'*32)

    def state(self, image_kind, boot):
        info = self.plan[image_kind]
        return dict(device=self.plan['device'], partition='factory', trial='factory', enrolled=True,
                    boot_id=boot, app_sha256=info['app_sha256'], version=info['version'])

    def apply(self, restore=False):
        path = self.root/'receipt.json'
        receipt = json.loads(path.read_text()) if path.exists() else None
        return refresh.refresh(self.board, self.source, self.new, self.key, self.plan,
                               self.root, receipt, self.before, restore)

    def test_factory_only_write_keeps_entire_remaining_flash_then_confirms_distinct_boot(self):
        result = self.apply()
        self.assertEqual(self.board.writes, [base.FACTORY])
        self.assertEqual(self.initial, (self.root/'before-factory-refresh.bin').read_bytes())
        self.assertEqual(self.board.data[base.FACTORY:base.FACTORY+len(self.new)], self.new)
        self.assertEqual(result['outside_before_sha256'], result['outside_after_sha256'])
        self.assertEqual(result['state'], 'awaiting_boot')
        with patch.object(refresh, 'status', return_value=self.state('target', '1'*32)):
            self.assertFalse(refresh.confirm_once(result, 'board', 3233))
        with patch.object(refresh, 'status', return_value=self.state('target', '2'*32)):
            self.assertTrue(refresh.confirm_once(result, 'board', 3233))
        self.assertEqual(result['confirmed_boot']['partition'], 'factory')

    def test_source_application_bootloader_table_enrollment_and_slot_are_gated(self):
        for pos in [base.FACTORY+80, 11, base.TABLE+64, base.KEY+15, base.OTADATA+5]:
            with self.subTest(pos=pos):
                self.board.data[pos] ^= 1
                with self.assertRaises(ValueError):
                    self.apply()
                self.board.data[pos] ^= 1
        self.before = self.state('target', '5'*32)
        with self.assertRaises(ValueError):
            self.apply()
        self.assertEqual(self.board.writes, [])

    def test_interrupted_flash_verifies_or_recovers_from_private_backup(self):
        self.board.fail = base.FACTORY
        with self.assertRaises(OSError):
            self.apply()
        result = self.apply()
        self.assertEqual(result['state'], 'awaiting_boot')
        self.assertEqual(self.board.writes, [base.FACTORY])
        self.assertEqual(self.board.resets, 1)
        self.board.data[0x9100] ^= 4  # normal operational settings after reboot
        original_settings = self.board.data[0x9100]
        self.board.fail = base.FACTORY
        with self.assertRaises(OSError):
            self.apply(restore=True)
        restored = self.apply(restore=True)
        self.assertEqual(restored['state'], 'awaiting_restore_boot')
        self.assertEqual(restored['restore_outside_before_sha256'], restored['restore_outside_after_sha256'])
        self.assertEqual(self.board.data[0x9100], original_settings)
        self.assertEqual(self.board.data[base.FACTORY:], self.initial[base.FACTORY:])
        self.assertEqual(self.board.writes, [base.FACTORY, base.FACTORY])

    def test_unrelated_writes_detected_on_resume_and_during_actual_flash(self):
        self.board.fail = base.FACTORY
        with self.assertRaises(OSError):
            self.apply()
        self.board.data[-1] ^= 1
        with self.assertRaisesRegex(ValueError, 'outside factory'):
            self.apply()
        self.assertEqual(self.board.resets, 0)
        self.board.data[-1] ^= 1
        self.board.data[base.FACTORY] ^= 1
        orig_write = self.board.write
        def broken_write(start, data):
            orig_write(start, data)
            self.board.data[base.KEY] ^= 1
        self.board.write = broken_write
        with self.assertRaisesRegex(ValueError, 'Outside-factory'):
            self.apply()
        self.assertEqual(self.board.resets, 0)

    def test_does_not_restore_if_ota_has_become_active(self):
        self.apply()
        self.board.data[base.OTADATA] ^= 1
        with self.assertRaisesRegex(ValueError, 'OTA boot selection'):
            self.apply(restore=True)
        self.assertEqual(self.board.writes, [base.FACTORY])

    def test_corrupt_backup_and_other_plan_refused_on_retry(self):
        self.board.fail = base.FACTORY
        with self.assertRaises(OSError):
            self.apply()
        self.plan['device'] = 'relay6ch.000000000000'
        with self.assertRaisesRegex(ValueError, 'another board'):
            self.apply()
        self.plan['device'] = self.before['device']
        (self.root/'before-factory-refresh.bin').write_bytes(b'corrupt')
        with self.assertRaisesRegex(ValueError, 'pre-refresh flash backup'):
            self.apply()
        self.assertEqual(self.board.writes, [base.FACTORY])


if __name__ == "__main__":
    unittest.main()
