#!/usr/bin/env python3
"""Settings addendum, real host ELFs and filtered transfer checks."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import reconstruct_home_x4_settings as settings
import stage_home_resident_originals as staging
import test_resident_ui_cohort as fixtures
from compose_shared_app_cohort import digest


class Settings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.elf = fixtures.ResidentComposition
        cls.elf.setUpClass()
        cls.addClassCleanup(cls.elf.tearDownClass)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.build = self.root / 'build'
        self.build.mkdir()
        self.target = self.root / 'resident-originals/x4/settings.elf'
        self.target.parent.parent.mkdir()
        self.pin(self.elf.compacted, self.elf.client)

    def pin(self, selected, original):
        self.image = digest(selected)
        self.images = {self.image: selected}
        pins = patch.multiple(settings, SELECTED=self.image, ORIGINAL=digest(original),
                              SELECTED_SIZE=len(selected), ORIGINAL_SIZE=len(original))
        pins.start()
        self.addCleanup(pins.stop)
        (self.build / 'settings-discard.elf').write_bytes(selected)
        (self.build / 'settings.elf').write_bytes(original)

    def bind(self):
        self.target.parent.mkdir(exist_ok=True)
        return settings.bind_settings(self.build, self.images, self.root)

    def test_exact_link_extends_strict_staging_without_mutating_cohort(self):
        inventory = {'settings': {'routes': [('internal', 'settings.elf', self.elf.compacted)]}}
        with patch('assemble_shared_home_cohort.read_lane', return_value=({}, {})), \
             patch('check_resident_ui_cohort.read_inventory', return_value=({}, inventory, {})):
            added, pending = staging.stage_x4(self.root, self.root, {}, require_complete=True,
                                              settings=self.build)
        self.assertFalse(pending)
        self.assertEqual(added, {self.image: {'path': 'resident-originals/x4/settings.elf',
                                              'sha256': digest(self.elf.client)}})
        self.assertEqual(self.target.read_bytes(), self.elf.client)
        self.assertEqual(inventory['settings']['routes'][0][-1], self.elf.compacted)
        with self.assertRaises(FileExistsError):
            self.bind()

    def test_unselected_settings_refused(self):
        self.images.clear()
        with self.assertRaisesRegex(ValueError, 'absent'):
            self.bind()

    def test_wrong_selected_bytes_refused(self):
        (self.build / 'settings-discard.elf').write_bytes(self.elf.other_client)
        with self.assertRaisesRegex(ValueError, 'differs from cohort'):
            self.bind()

    def test_changed_symbols_refused(self):
        (self.build / 'settings.elf').write_bytes(self.elf.other_client)
        with self.assertRaisesRegex(ValueError, 'original differs'):
            self.bind()
        self.assertFalse(self.target.exists())

    def test_compacted_symbols_cannot_pass_even_when_both_hashes_match(self):
        self.pin(self.elf.compacted, self.elf.compacted)
        with self.assertRaisesRegex(ValueError, 'symbols were discarded|missing original symbol'):
            self.bind()

    def test_loaded_semantics_gate(self):
        self.pin(self.elf.compacted, self.elf.other_client)
        with self.assertRaisesRegex(ValueError, 'semantics'):
            self.bind()

    def test_owning_quick_is_forbidden(self):
        self.pin(self.elf.quick_client, self.elf.quick_client)
        with self.assertRaisesRegex(ValueError, 'contains compiled Quick'):
            self.bind()

    def test_host_role_forbidden(self):
        self.pin(self.elf.compacted_host, self.elf.host)
        with self.assertRaisesRegex(ValueError, 'foreground client'):
            self.bind()

    def test_symlink_refused(self):
        link = self.build / 'settings.elf'
        link.rename(self.build / 'hidden')
        link.symlink_to('hidden')
        with self.assertRaisesRegex(ValueError, 'regular Settings'):
            self.bind()


class SourceAndTransfer(unittest.TestCase):
    def test_baseline_identities(self):
        baseline = settings.RECIPE.parent / 'current-source-access/x4-125-receipt.json'
        targets = json.loads(baseline.read_text())['target_payloads_in_referenced_baseline']
        self.assertEqual(targets['settings.elf'], {'bytes': settings.SELECTED_SIZE,
                                                   'sha256': settings.SELECTED})
        self.assertNotIn(settings.SELECTED, staging.x4_evidence())
        self.assertNotEqual(settings.SELECTED, settings.ORIGINAL)
        self.assertNotIn(targets['battery.elf']['sha256'], staging.x4_evidence())

    def test_stale_source_inputs(self):
        with self.assertRaisesRegex(ValueError, 'inventory changed'):
            settings.verify_inputs(Path('.'), {}, 258)
        with self.assertRaisesRegex(ValueError, 'Pinned public input differs'):
            settings.verify_inputs(Path('.'), {__file__: 'f'*64}, 1)

    def test_workflow_transfers_only_verified_assets(self):
        workflow = Path(__file__).resolve().parents[1] / '.github/workflows/shared-home-complete.yml'
        job = workflow.read_text().split('\n  product-assembly:\n')[1].split(
            '\n  legacy-metadata-measurement:')[0]
        self.assertIn('--work "$RUNNER_TEMP/x4-settings"', job)
        self.assertIn('--x4-settings "$RUNNER_TEMP/x4-settings/build"', job)
        self.assertIn('--stage-delivery verified-products', job)
        self.assertIn('path: verified-products/', job)
        self.assertNotIn('path: closure/\n', job)
        diagnostics = job.split('name: shared-home-original-staging-diagnostics-')[1]
        entries = diagnostics.split('path: |')[1].split('if-no-files-found:')[0].split()
        self.assertEqual(set(entries), {'closure/qualification/' + name + '.json' for name in (
            'x4-original-reconstruction', 'x4-original-recovery', 'x4-settings',
            'first-adoption-originals', 'watch-wave-resident')})


if __name__ == '__main__':
    unittest.main()
