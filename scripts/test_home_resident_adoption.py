#!/usr/bin/env python3
"""First-adoption regressions using real compiled ELF fixtures, no hardware."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from assemble_shared_home_cohort import fingerprint, inventory, overlay, run
from compose_shared_app_cohort import digest, encode, write_tree
from prepare_home_resident_adoption import prepare_first_adoption
import test_resident_ui_cohort as resident_fixture
import test_shared_home_cohort as overlay_fixture
from test_resident_ui_cohort import cap


class FirstAdoption(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        resident_fixture.ResidentComposition.setUpClass()

    @classmethod
    def tearDownClass(cls):
        resident_fixture.ResidentComposition.tearDownClass()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='home-first-adoption-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.cohort, self.packages, self.home = [self.root / name for name in ('cohort', 'packages', 'home')]
        self.packages.mkdir()
        self.f = resident_fixture.ResidentComposition()
        self.plans, self.products = {}, {}
        self.baseline = {'schema': 1, 'scope': 'synthetic test only', 'products': {},
                         'shared_apps': {name: dict.fromkeys(('watch', 'wave', 'x4'), name + '.json')
                                         for name in ('files', 'contexts', 'lists')}}
        self.evidence = {digest(self.f.client): {'path': 'client-original.elf', 'sha256': digest(self.f.client)}}
        write_tree(self.packages, {'client-original.elf': self.f.client})
        for lane in ('watch', 'wave', 'x4'):
            entries = self.f.fixture()['before']
            boot = json.loads(entries['boot.json'])
            for name in ('contexts', 'lists'):
                manifest = json.loads(entries['files.json'])
                manifest.update(id=name, file_name=name + '.elf')
                entries[name + '.json'] = encode(manifest)
                entries[name + '.elf'] = self.f.client
                boot['app_capabilities'].append({'manifest': name + '.json', 'grants': [cap('ui.scene', 0)]})
            policy = {'api': 1, 'host': 'default.elf',
                      'foreground': ['files.elf', 'contexts.elf', 'lists.elf'], 'legacy': ['gameboy.elf']}
            boot['resident_shell'] = copy.deepcopy(policy)
            plan = {'aliases': [{'role': 'controller', 'manifest': 'default.json',
                                 'route': {'storage': 'internal', 'path': 'default.elf'},
                                 'original_policy_rows': [copy.deepcopy(boot['app_capabilities'][0])],
                                 'policy_rows': [copy.deepcopy(boot['app_capabilities'][0])]}], 'providers': []}
            expected = {}
            if lane != 'x4':
                del boot['resident_shell']
                fixture_root = self.root / ('native-fixture-' + lane)
                fixture_root.mkdir()
                native_entries, spec, native = overlay_fixture.Overlay().native_fixture(fixture_root)
                (fixture_root / 'native').rename(self.packages / ('native-' + lane))
                spec['package'] = 'native-' + lane
                entries.update(native_entries)
                plan['native_metadata'] = spec
                expected.update(resident_policy=policy, native_descriptor_sha256=spec['descriptor_sha256'],
                                runtime_revision=native['runtime_revision'], runtime_version=native['runtime_version'])
            entries['boot.json'] = encode(boot)
            plan['inventory_sha256'] = fingerprint(inventory(entries, {}))
            expected['inventory_sha256'] = plan['inventory_sha256']
            self.baseline['products'][lane] = expected
            self.plans[lane] = plan
            self.products[lane] = entries
            write_tree(self.cohort / lane / 'after', entries)
            (self.cohort / lane / 'after-sd').mkdir(parents=True)
        common = json.loads(self.products['watch']['default.json'])
        write_tree(self.home, {'default.elf': self.f.host, 'default.json': encode(common),
                              'debug/default.elf': self.f.host,
                              'build.json': encode({'shared_elf': digest(self.f.host),
                                  'views': ['native-faces', 'overview-retained-desk'],
                                  'manifest_sha256': digest(encode(common)),
                                  'compaction': {'before_sha256': digest(self.f.host)}})})

    def prepare(self):
        return prepare_first_adoption(self.plans, self.cohort, self.packages, self.home,
                                      self.evidence, self.baseline)

    def replace(self, lane, path, data, rebind=False):
        self.products[lane][path] = data
        write_tree(self.cohort / lane / 'after', {path: data})
        if rebind:
            value = fingerprint(inventory(self.products[lane], {}))
            self.baseline['products'][lane]['inventory_sha256'] = value
            self.plans[lane]['inventory_sha256'] = value

    def test_explicit_partial_adoption_preserves_legacy_and_authority(self):
        original = copy.deepcopy(self.plans)
        selected, result = self.prepare()
        self.assertEqual(self.plans, original)
        self.assertEqual(selected['x4'], original['x4'])
        self.assertEqual(result['qualified_lanes'], ['watch', 'wave'])
        self.assertEqual(result['unqualified_lanes'], ['x4'])
        self.assertFalse(result['all_applications_resident'])
        self.assertFalse(result['product_admission'])
        self.assertTrue(result['complete_cohort_gate_required'])
        self.assertEqual(set(result['shared_binaries']), {'base_ui', 'files', 'contexts', 'lists'})
        common = json.loads((self.home / 'default.json').read_text())
        for lane in ('watch', 'wave'):
            after, sd, _ = overlay(self.products[lane], {}, selected[lane], self.f.host, common, self.packages)
            before_boot = json.loads(self.products[lane]['boot.json'])
            after_boot = json.loads(after['boot.json'])
            self.assertEqual(before_boot['app_capabilities'], after_boot['app_capabilities'])
            self.assertEqual(before_boot['drivers'], after_boot['drivers'])
            self.assertEqual(after['gameboy.elf'], self.products[lane]['gameboy.elf'])
            self.assertEqual(after['gameboy.json'], self.products[lane]['gameboy.json'])
            self.assertEqual(sd, {})
            self.assertEqual(result['products'][lane]['legacy_exceptions'], ['gameboy.elf'])
            self.assertEqual(result['products'][lane]['foreground_count'], 3)
            self.assertEqual(result['shared_identity_coverage'][lane]['unclaimed_foreground_manifests'], [])

    def test_different_product_inventory_is_refused(self):
        self.replace('watch', 'saved.data', b'current user data')
        with self.assertRaisesRegex(ValueError, 'inventory differs'):
            self.prepare()

    def test_plan_inventory_cannot_move_independently(self):
        self.plans['wave']['inventory_sha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'plan inventory differs'):
            self.prepare()

    def test_existing_resident_policy_is_not_a_first_adoption(self):
        boot = json.loads(self.products['watch']['boot.json'])
        boot['resident_shell'] = self.baseline['products']['watch']['resident_policy']
        self.replace('watch', 'boot.json', encode(boot), True)
        with self.assertRaisesRegex(ValueError, 'unselected baseline'):
            self.prepare()

    def test_compiled_foreground_cannot_be_called_legacy(self):
        self.replace('watch', 'gameboy.elf', self.f.client, True)
        with self.assertRaisesRegex(ValueError, 'cannot reclassify'):
            self.prepare()

    def test_legacy_cannot_be_called_foreground(self):
        self.replace('watch', 'files.elf', self.f.legacy, True)
        with self.assertRaisesRegex(ValueError, 'resident descriptor'):
            self.prepare()

    def test_original_symbol_evidence_is_required(self):
        self.evidence = {}
        with self.assertRaisesRegex(ValueError, 'missing explicit original symbol evidence'):
            self.prepare()

    def test_foreground_with_compiled_quick_is_refused(self):
        self.replace('watch', 'files.elf', self.f.quick_client, True)
        write_tree(self.packages, {'quick-client.elf': self.f.quick_client})
        self.evidence[digest(self.f.quick_client)] = {'path': 'quick-client.elf', 'sha256': digest(self.f.quick_client)}
        with self.assertRaisesRegex(ValueError, 'foreground contains compiled Quick'):
            self.prepare()

    def test_unqualified_native_descriptor_is_refused(self):
        self.plans['watch']['native_metadata']['descriptor_sha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'native descriptor differs'):
            self.prepare()

    def test_wrong_runtime_is_refused(self):
        self.baseline['products']['watch']['runtime_revision'] = 'c' * 40
        with self.assertRaisesRegex(ValueError, 'resident Runtime differs'):
            self.prepare()

    def test_x4_policy_cannot_be_replaced(self):
        self.plans['x4']['resident_policy'] = {'before': None, 'after': {}}
        with self.assertRaisesRegex(ValueError, 'cannot change the existing resident policy'):
            self.prepare()

    def test_complete_assembler_still_checks_unqualified_x4_originals(self):
        self.replace('x4', 'files.elf', self.f.other_client, True)
        selected, result = self.prepare()
        self.assertEqual(result['qualified_lanes'], ['watch', 'wave'])
        path = self.root / 'plan.json'
        path.write_bytes(encode(selected))
        output = self.root / 'assembly'
        with self.assertRaisesRegex(ValueError, 'x4/files.elf internal: missing explicit original symbol evidence'):
            run(self.cohort, path, self.home, self.packages, output)
        self.assertFalse(output.exists())

    def test_cli_requires_the_complete_opt_in(self):
        script = Path(__file__).with_name('prepare_home_cohort_plan.py')
        common = [sys.executable, str(script), '--cohort', str(self.cohort),
                  '--packages', str(self.packages), '--output', str(self.root / 'unused.json')]
        for flags in (['--resident-first-adoption'], ['--home', str(self.home)]):
            result = subprocess.run(common + flags, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('requires --home, --resident-symbols and --resident-qualification together', result.stderr)
        self.assertFalse((self.root / 'unused.json').exists())


if __name__ == '__main__':
    unittest.main()
