#!/usr/bin/env python3
"""Real local ELF fixtures for composition checks; no target/hardware claims."""
import copy
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import sys

from assemble_shared_home_cohort import fingerprint, inventory, run
from check_resident_ui_cohort import check_cohort, check_lane, load_symbol_evidence
from compose_shared_app_cohort import digest, encode, write_tree


def cap(name, instance=None):
    result = {'capability': name, 'api': 1}
    if instance is not None:
        result['instance_id'] = instance
    return result


class ResidentComposition(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which('cc') or not shutil.which('objcopy'):
            raise RuntimeError('Real ELF fixture tests require cc and objcopy')
        cls.temporary = tempfile.TemporaryDirectory(prefix='resident-ui-elf-')
        cls.root = Path(cls.temporary.name)
        cls.host = cls.compile('host', 1, ('home_faces_pqa_render', 'home_overview_pqa_render'))
        cls.other_host = cls.compile('other-host', 1, ('home_faces_pqa_render', 'home_overview_pqa_render'), salt=23)
        cls.client = cls.compile('client', 2)
        cls.other_client = cls.compile('other-client', 2, salt=23)
        cls.private_client = cls.compile('private-client', 2, hidden=True)
        cls.bad_abi = cls.compile('bad-abi', 2, api=9)
        cls.legacy = cls.compile('legacy', None, ('pqa_render',))
        cls.quick_client = cls.compile('quick-client', 2, ('home_faces_pqa_render',))
        cls.asset_client = cls.compile('asset-client', 2, title=True)
        cls.preference_client = cls.compile('preference-client', 2,
            ('pqa_preferences_valid', 'pqa_preference_load', 'pqa_preference_save', 'pqa_dnd_load', 'pqa_dnd_save'))
        cls.no_quick_host = cls.compile('no-quick-host', 1)
        cls.driver = cls.compile('driver', None)
        cls.compacted = cls.compact(cls.client, 'compacted')
        cls.compacted_host = cls.compact(cls.host, 'compacted-host')
        cls.originals = {digest(data): data for data in (
            cls.host, cls.other_host, cls.client, cls.other_client, cls.private_client,
            cls.bad_abi, cls.quick_client, cls.asset_client, cls.preference_client, cls.no_quick_host)}

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    @classmethod
    def compile(cls, name, role, renderers=(), hidden=False, api=1, salt=7, title=False):
        source = cls.root / (name + '.c')
        export = '' if hidden else '__attribute__((visibility("default")))'
        descriptor = '' if role is None else (
            f'{export} const unsigned int risc_resident_app_descriptor_v1[4] = {{{api},16,{role},0}};\n')
        functions = ''.join(f'__attribute__((noinline,used)) static int {r}(int n) {{return n+3;}}\n'
                            for r in renderers)
        calls = ''.join(f'value={r}(value);' for r in renderers)
        asset = '__attribute__((used)) static const char sheet_title[]="QUICK ACTIONS";\n' if title else ''
        source.write_text(descriptor + functions + asset +
            f'__attribute__((noinline)) static int view_controller(int n) {{return n+{salt};}}\n'
            '__attribute__((visibility("default"))) void app_main(void) {'
            'volatile int value=view_controller(1);' + calls + '(void)value;}\n')
        path = source.with_suffix('.elf')
        subprocess.run(['cc', '-std=c11', '-O1', '-g', '-fPIC', '-fvisibility=hidden',
                        '-shared', '-nostdlib', '-Wl,--hash-style=sysv', str(source), '-o', str(path)],
                       check=True, capture_output=True)
        return path.read_bytes()

    @classmethod
    def compact(cls, data, name):
        path = cls.root / (name + '.elf')
        path.write_bytes(data)
        subprocess.run(['objcopy', '--discard-all', str(path)], check=True, capture_output=True)
        return path.read_bytes()

    def fixture(self):
        files, rows, drivers = {}, [], []
        for name, data, requirements in (
                ('default', self.host, ['ui.home-presentation', 'ui.canvas.raster']),
                ('files', self.client, ['ui.scene']), ('gameboy', self.legacy, ['ui.scene'])):
            manifest = {'type': 'application', 'id': name, 'version': '1.0.0',
                        'file_name': name + '.elf', 'entry': 'app_main',
                        'requires': [cap(c) for c in requirements], 'optional': []}
            files[name + '.json'] = encode(manifest)
            files[name + '.elf'] = data
            rows.append({'manifest': name + '.json', 'grants': [cap(c, 0) for c in requirements]})
        for name, provided, instance, dependencies in (
                ('display', 'display.output', 7, []), ('volume', 'storage.volume', 9, []),
                ('profile', 'ui.presentation-profile', 0, []),
                ('presentation', 'ui.home-presentation', 0, []),
                ('raster', 'ui.canvas.raster', 0, [cap('display.output', 7), cap('ui.presentation-profile', 0)]),
                ('scene', 'ui.scene', 0, [cap('display.output', 7), cap('ui.presentation-profile', 0)])):
            manifest = {'type': 'driver', 'id': name, 'version': '1.0.0', 'file_name': 'driver.elf',
                        'provides': [cap(provided)],
                        'requires': [{k: v for k, v in d.items() if k != 'instance_id'} for d in dependencies]}
            path = name + '/manifest.json'
            files[path] = encode(manifest)
            files[name + '/driver.elf'] = self.driver
            row = {'manifest': path, 'instance_id': instance}
            if not instance:
                row['bindings'] = dependencies
            drivers.append(row)
        files['board.json'] = encode({'devices': [{'instance_id': 7, 'bindings': {}},
                                                 {'instance_id': 9, 'bindings': {}}]})
        boot = {'board': 'board.json', 'default_app': 'default.elf', 'drivers': drivers,
                'app_capabilities': rows,
                'resident_shell': {'api': 1, 'host': 'default.elf', 'foreground': ['files.elf'],
                                   'legacy': ['gameboy.elf']}}
        files['boot.json'] = encode(boot)
        return {'before': dict(files), 'before_sd': {}, 'after': dict(files), 'after_sd': {}}

    def boot(self, product, edit, baseline=False):
        key = 'before' if baseline else 'after'
        boot = json.loads(product[key]['boot.json'])
        edit(boot)
        product[key]['boot.json'] = encode(boot)

    def check(self, product, **kwargs):
        kwargs['symbol_evidence'] = {**self.originals, **kwargs.get('symbol_evidence', {})}
        return check_lane(**product, label='watch', **kwargs)

    def cohort(self, products, shared_apps=None):
        return check_cohort(products, shared_apps, self.originals)

    def products(self):
        return {name: self.fixture() for name in ('watch', 'wave', 'x4')}

    def external(self, product):
        for baseline in (False, True):
            self.boot(product, lambda b: b['app_capabilities'][1].update(image_source={
                'volume_instance': 9, 'path': 'apps/files.elf', 'internal_fallback': True}), baseline)
        product['before_sd']['apps/files.elf'] = self.client
        product['after_sd']['apps/files.elf'] = self.client

    def test_one_host_all_apps_and_explicit_legacy_exception(self):
        result = self.cohort(self.products(), {'files': dict.fromkeys(('watch', 'wave', 'x4'), 'files.json')})
        self.assertFalse(result['all_applications_resident'])
        self.assertEqual(result['shared_binaries']['base_ui']['sha256'], digest(self.host))
        self.assertEqual(result['shared_binaries']['files']['sha256'], digest(self.client))
        for coverage in result['shared_identity_coverage'].values():
            self.assertEqual(coverage['verified_foreground_manifests'], ['files.json'])
            self.assertEqual(coverage['unclaimed_foreground_manifests'], [])
        for lane in result['products'].values():
            self.assertEqual(lane['application_count'], 3)
            self.assertEqual(lane['foreground_count'], 1)
            self.assertEqual(lane['legacy_exceptions'], ['gameboy.elf'])
            self.assertEqual(len(lane['applications']['default.json']['routes'][0]['quick_renderers']), 2)
            self.assertFalse(lane['native_dependency_closure_verified'])
            self.assertFalse(lane['target_execution'])

    def test_missing_resident_selection(self):
        product = self.fixture()
        self.boot(product, lambda b: b.pop('resident_shell'))
        with self.assertRaisesRegex(ValueError, 'missing explicit resident_shell'):
            self.check(product)

    def test_no_legacy_claim_requires_no_legacy_inventory(self):
        product = self.fixture()
        for baseline in (False, True):
            self.boot(product, lambda b: b['app_capabilities'].pop(), baseline)
            self.boot(product, lambda b: b['resident_shell'].update(legacy=[]), baseline)
            entries = product['before' if baseline else 'after']
            del entries['gameboy.json']
            del entries['gameboy.elf']
        result = self.check(product)
        self.assertTrue(result['all_applications_resident'])
        self.assertEqual(result['application_count'], 2)

    def test_unclassified_app_refused(self):
        product = self.fixture()
        self.boot(product, lambda b: b['resident_shell'].update(legacy=[]))
        with self.assertRaisesRegex(ValueError, 'complete app inventory.*gameboy'):
            self.check(product)

    def test_host_must_be_default_and_roles_disjoint(self):
        for edit, error in ((lambda b: b.update(default_app='files.elf'), 'configured default'),
                            (lambda b: b['resident_shell']['legacy'].append('files.elf'), 'overlapping resident role')):
            product = self.fixture()
            self.boot(product, edit)
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                self.check(product)

    def test_resident_paths_use_runtime_alphabet(self):
        for path in ('default elf', '/default.elf', '../default.elf', 'a//default.elf', '\u00fc.elf', 'a' * 193):
            product = self.fixture()
            self.boot(product, lambda b: b['resident_shell'].update(host=path))
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, 'resident executable path|Unsafe path'):
                self.check(product)

    def test_inventory_cannot_hide_manifest_or_drop_app(self):
        product = self.fixture()
        product['after']['orphan.json'] = encode({'type': 'application', 'id': 'orphan', 'file_name': 'orphan.elf'})
        with self.assertRaisesRegex(ValueError, 'installed/admitted application inventories differ.*orphan'):
            self.check(product)
        product = self.fixture()
        self.boot(product, lambda b: b['app_capabilities'].pop())
        del product['after']['gameboy.json']
        del product['after']['gameboy.elf']
        with self.assertRaisesRegex(ValueError, 'complete installed application inventory changed'):
            self.check(product)

    def test_duplicate_installed_identity_refused(self):
        product = self.fixture()
        self.boot(product, lambda b: b['app_capabilities'].append(copy.deepcopy(b['app_capabilities'][1])))
        with self.assertRaisesRegex(ValueError, 'duplicate application path or ID'):
            self.check(product)

    def test_actual_dynamic_descriptor_required(self):
        for blob, message in ((self.private_client, 'missing or ambiguous exported'),
                              (self.bad_abi, 'descriptor ABI/role'), (self.host, 'compiled resident role')):
            product = self.fixture()
            product['after']['files.elf'] = blob
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                self.check(product)

    def test_no_quick_code_or_assets_in_foreground(self):
        for blob in (self.quick_client, self.asset_client):
            product = self.fixture()
            product['after']['files.elf'] = blob
            with self.subTest(sha256=digest(blob)), self.assertRaisesRegex(ValueError, 'foreground contains compiled Quick'):
                self.check(product)

    def test_shared_preferences_are_not_mistaken_for_quick_ui(self):
        product = self.fixture()
        product['after']['files.elf'] = self.preference_client
        result = self.check(product)
        self.assertEqual(result['applications']['files.json']['routes'][0]['quick_renderers'], [])

    def test_host_requires_renderer_evidence(self):
        product = self.fixture()
        product['after']['default.elf'] = self.no_quick_host
        with self.assertRaisesRegex(ValueError, 'base UI host has no Quick renderer evidence'):
            self.check(product)

    def test_compacted_images_require_exact_original_symbol_evidence(self):
        product = self.fixture()
        product['after']['files.elf'] = self.compacted
        with self.assertRaisesRegex(ValueError, 'original symbol evidence'):
            self.check(product)
        result = self.check(product, symbol_evidence={digest(self.compacted): self.client})
        self.assertEqual(result['applications']['files.json']['routes'][0]['symbol_evidence_sha256'], digest(self.client))
        with self.assertRaisesRegex(ValueError, 'symbol evidence changes loaded ELF semantics'):
            self.check(product, symbol_evidence={digest(self.compacted): self.other_client})

    def test_no_original_evidence_is_never_inferred_from_remaining_symbols(self):
        with self.assertRaisesRegex(ValueError, 'missing explicit original symbol evidence'):
            check_lane(**self.fixture(), label='watch')
        # Selective stripping can retain both file and unrelated local symbols.
        # It must not silently become a claim that the client has no renderer.
        path = self.root / 'partially-stripped.elf'
        path.write_bytes(self.quick_client)
        subprocess.run(['objcopy', '--strip-symbol=home_faces_pqa_render', str(path)], check=True, capture_output=True)
        product = self.fixture()
        product['after']['files.elf'] = path.read_bytes()
        with self.assertRaisesRegex(ValueError, 'missing explicit original symbol evidence'):
            self.check(product)
        with self.assertRaisesRegex(ValueError, 'foreground contains compiled Quick'):
            self.check(product, symbol_evidence={digest(path.read_bytes()): self.quick_client})

    def test_compaction_does_not_hide_foreground_quick(self):
        product = self.fixture()
        compacted = self.compact(self.quick_client, 'compacted-quick')
        product['after']['files.elf'] = compacted
        with self.assertRaisesRegex(ValueError, 'foreground contains compiled Quick'):
            self.check(product, symbol_evidence={digest(compacted): self.quick_client})

    def test_legacy_bytes_and_authority_preserved(self):
        for change in ('image', 'manifest', 'grant'):
            product = self.fixture()
            if change == 'image':
                product['after']['gameboy.elf'] = self.driver
            elif change == 'manifest':
                manifest = json.loads(product['after']['gameboy.json'])
                manifest['version'] = '2.0.0'
                product['after']['gameboy.json'] = encode(manifest)
            else:
                self.boot(product, lambda b: b['app_capabilities'][2]['grants'][0].update(instance_id=1))
            expected = 'missing or ambiguous provider binding' if change == 'grant' else 'legacy exception was not preserved exactly'
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, expected):
                self.check(product)

    def test_legacy_cannot_hide_second_host(self):
        product = self.fixture()
        product['before']['gameboy.elf'] = product['after']['gameboy.elf'] = self.host
        with self.assertRaisesRegex(ValueError, 'compiled resident role differs'):
            self.check(product)

    def test_previously_resident_app_cannot_be_reclassified_as_legacy(self):
        product = self.fixture()
        self.boot(product, lambda b: b['resident_shell'].update(
            foreground=['files.elf', 'gameboy.elf'], legacy=[]), baseline=True)
        product['before']['gameboy.elf'] = product['after']['gameboy.elf'] = self.client
        with self.assertRaisesRegex(ValueError, 'legacy membership grew or a resident application was demoted'):
            self.check(product)

    def test_actual_provider_or_unique_ui_binding_required(self):
        product = self.fixture()
        self.boot(product, lambda b: b['drivers'].pop())
        with self.assertRaisesRegex(ValueError, 'missing or ambiguous provider binding.*ui.scene'):
            self.check(product)
        product = self.fixture()
        self.boot(product, lambda b: b['drivers'][-1].update(bindings=[cap('display.output', 7)]))
        self.boot(product, lambda b: b['drivers'].append({'manifest': 'profile/manifest.json', 'instance_id': 8}))
        with self.assertRaisesRegex(ValueError, 'missing or ambiguous provider binding.*ui.presentation-profile'):
            self.check(product)

    def test_absent_software_binding_resolves_only_the_unique_provider(self):
        product = self.fixture()
        self.boot(product, lambda b: b['drivers'][-1].update(bindings=[]))
        result = self.check(product)
        edges = [row for row in result['checked_ui_bindings'] if row['manifest'] == 'scene/manifest.json']
        self.assertEqual({row['selection'] for row in edges}, {'unique'})
        self.assertEqual({row['capability']: row['provider_instance_id'] for row in edges},
                         {'display.output': 7, 'ui.presentation-profile': 0})

    def test_missing_required_grant_not_inferred(self):
        product = self.fixture()
        self.boot(product, lambda b: b['app_capabilities'][0]['grants'].pop())
        with self.assertRaisesRegex(ValueError, 'missing required app grant.*ui.canvas.raster'):
            self.check(product)

    def test_ambiguous_ui_provider_not_selected_implicitly(self):
        product = self.fixture()
        # The second provider is hardware-bound in this fixture.
        board = json.loads(product['after']['board.json'])
        board['devices'].append({'instance_id': 8, 'bindings': {
            'display.output': 7, 'ui.presentation-profile': 6}})
        product['after']['board.json'] = encode(board)
        self.boot(product, lambda b: b['drivers'].append({'manifest': 'profile/manifest.json', 'instance_id': 6}))
        self.boot(product, lambda b: b['drivers'].append({
            'manifest': 'scene/manifest.json', 'instance_id': 8}))
        with self.assertRaisesRegex(ValueError, 'missing or ambiguous provider binding.*ui.scene'):
            self.check(product)

    def test_hardware_ui_dependency_uses_board_binding(self):
        product = self.fixture()
        manifest = json.loads(product['after']['display/manifest.json'])
        manifest['requires'] = [cap('display.frontlight')]
        product['after']['display/manifest.json'] = encode(manifest)
        product['after']['light/manifest.json'] = encode({'type': 'driver', 'id': 'light',
            'file_name': 'driver.elf', 'provides': [cap('display.frontlight')], 'requires': []})
        product['after']['light/driver.elf'] = self.driver
        self.boot(product, lambda b: b['drivers'].extend([
            {'manifest': 'light/manifest.json', 'instance_id': 11},
            {'manifest': 'light/manifest.json', 'instance_id': 12}]))
        board = json.loads(product['after']['board.json'])
        board['devices'][0]['bindings'] = {'display.frontlight': 12}
        board['devices'].extend([{'instance_id': 11}, {'instance_id': 12}])
        product['after']['board.json'] = encode(board)
        result = self.check(product)
        edge = next(row for row in result['checked_ui_bindings'] if row['manifest'] == 'display/manifest.json')
        self.assertEqual((edge['selection'], edge['provider_instance_id']), ('hardware', 12))
        board['devices'][0]['bindings'] = {}
        product['after']['board.json'] = encode(board)
        with self.assertRaisesRegex(ValueError, 'missing hardware UI binding'):
            self.check(product)

    def test_hardware_provider_cannot_carry_software_bindings_even_empty(self):
        product = self.fixture()
        self.boot(product, lambda b: b['drivers'][0].update(bindings=[]))
        with self.assertRaisesRegex(ValueError, 'hardware provider cannot carry software bindings'):
            self.check(product)

    def test_explicit_provider_binding_zero_is_exact(self):
        product = self.fixture()
        self.boot(product, lambda b: b['drivers'][-1]['bindings'][0].update(instance_id=0))
        with self.assertRaisesRegex(ValueError, 'missing or ambiguous provider binding.*display.output'):
            self.check(product)

    def test_app_grant_zero_retains_runtime_unique_provider_semantics(self):
        product = self.fixture()
        manifest = json.loads(product['after']['files.json'])
        manifest['requires'].append(cap('display.output'))
        product['after']['files.json'] = encode(manifest)
        self.boot(product, lambda b: b['app_capabilities'][1]['grants'].append(cap('display.output', 0)))
        self.check(product)

    def test_multiple_ui_grants_differing_only_by_instance_are_not_valid(self):
        product = self.fixture()
        manifest = json.loads(product['after']['files.json'])
        manifest['requires'].append(cap('input.button'))
        product['after']['files.json'] = encode(manifest)
        product['after']['button/manifest.json'] = encode({'type': 'driver', 'id': 'buttons',
            'file_name': 'driver.elf', 'provides': [cap('input.button')], 'requires': []})
        product['after']['button/driver.elf'] = self.driver
        def edit(boot):
            for instance in (11, 12):
                boot['app_capabilities'][1]['grants'].append(cap('input.button', instance))
                boot['drivers'].append({'manifest': 'button/manifest.json', 'instance_id': instance})
        self.boot(product, edit)
        with self.assertRaisesRegex(ValueError, 'multiple grants for one UI capability'):
            self.check(product)

    def test_provider_image_and_duplicate_binding_checked(self):
        product = self.fixture()
        del product['after']['scene/driver.elf']
        with self.assertRaisesRegex(ValueError, 'missing internal executable inventory'):
            self.check(product)
        product = self.fixture()
        self.boot(product, lambda b: b['drivers'][-1]['bindings'].append(cap('display.output', 7)))
        with self.assertRaisesRegex(ValueError, 'undeclared or duplicate provider binding'):
            self.check(product)

    def test_external_and_fallback_images_both_checked(self):
        product = self.fixture()
        self.external(product)
        result = self.check(product)
        self.assertEqual({r['storage'] for r in result['applications']['files.json']['routes']},
                         {'external', 'internal-fallback'})
        product['after']['files.elf'] = self.quick_client
        with self.assertRaisesRegex(ValueError, 'internal-fallback: foreground contains compiled Quick'):
            self.check(product)

    def test_missing_external_inventory_or_volume_binding_refused(self):
        product = self.fixture()
        self.external(product)
        product['after_sd'] = {}
        self.boot(product, lambda b: b['app_capabilities'][1]['image_source'].update(internal_fallback=False))
        with self.assertRaisesRegex(ValueError, 'missing external executable inventory'):
            self.check(product)
        product = self.fixture()
        self.external(product)
        self.boot(product, lambda b: b['app_capabilities'][1]['image_source'].update(volume_instance=99))
        with self.assertRaisesRegex(ValueError, 'missing or ambiguous provider binding.*storage.volume'):
            self.check(product)
        self.boot(product, lambda b: b['app_capabilities'][1]['image_source'].update(volume_instance=0))
        with self.assertRaisesRegex(ValueError, 'missing or ambiguous provider binding.*storage.volume'):
            self.check(product)

    def test_absent_preferred_app_is_inspected_through_admitted_fallback(self):
        product = self.fixture()
        self.external(product)
        product['after_sd'] = {}
        result = self.check(product)
        self.assertEqual([r['storage'] for r in result['applications']['files.json']['routes']], ['internal-fallback'])
        self.assertEqual(result['unavailable_preferred_images'][0]['admitted_internal_fallback'], 'files.elf')
        product['after']['files.elf'] = self.quick_client
        with self.assertRaisesRegex(ValueError, 'internal-fallback: foreground contains compiled Quick'):
            self.check(product)
        del product['after']['files.elf']
        with self.assertRaisesRegex(ValueError, 'missing internal executable inventory'):
            self.check(product)

    def test_absent_preferred_provider_with_fallback_is_recorded(self):
        product = self.fixture()
        path = 'Drivers/scene/image-' + digest(self.driver) + '.elf'
        self.boot(product, lambda b: b['drivers'][-1].update(image_source={
            'volume_instance': 9, 'path': path, 'internal_fallback': True}))
        result = self.check(product)
        self.assertEqual(result['unavailable_preferred_images'], [{
            'manifest': 'scene/manifest.json', 'path': path, 'capability': 'storage.volume',
            'volume_instance': 9, 'admitted_internal_fallback': 'scene/driver.elf'}])

    def test_external_storage_files_source_uses_exact_selected_instance(self):
        product = self.fixture()
        self.external(product)
        manifest = json.loads(product['after']['volume/manifest.json'])
        manifest['provides'] = [cap('storage.files')]
        product['after']['volume/manifest.json'] = encode(manifest)
        self.boot(product, lambda b: b['drivers'][1].update(instance_id=0))
        self.boot(product, lambda b: b['app_capabilities'][1]['image_source'].update(
            capability='storage.files', volume_instance=0))
        self.check(product)

    def test_shared_controller_bytes_and_complete_lane_mapping(self):
        products = self.products()
        mapping = {'files': dict.fromkeys(products, 'files.json')}
        products['x4']['after']['files.elf'] = self.other_client
        # Without an explicit group, the gate makes no all-app sharing claim.
        self.assertEqual(set(self.cohort(products)['shared_binaries']), {'base_ui'})
        with self.assertRaisesRegex(ValueError, 'files: controller/view ELF bytes differ'):
            self.cohort(products, mapping)
        with self.assertRaisesRegex(ValueError, 'must name every modality lane'):
            self.cohort(self.products(), {'files': {'watch': 'files.json', 'wave': 'files.json'}})

    def test_host_identity_always_checked(self):
        products = self.products()
        products['wave']['after']['default.elf'] = self.other_host
        with self.assertRaisesRegex(ValueError, 'base_ui: controller/view ELF bytes differ'):
            self.cohort(products)

    def test_complete_resident_roles_do_not_claim_unlisted_foreground_identity(self):
        products = self.products()
        for product in products.values():
            for baseline in (False, True):
                self.boot(product, lambda b: b['app_capabilities'].pop(), baseline)
                self.boot(product, lambda b: b['resident_shell'].update(legacy=[]), baseline)
                entries = product['before' if baseline else 'after']
                del entries['gameboy.json']
                del entries['gameboy.elf']
        products['x4']['after']['files.elf'] = self.other_client
        result = self.cohort(products)
        self.assertTrue(result['all_applications_resident'])
        self.assertEqual(set(result['shared_binaries']), {'base_ui'})
        for coverage in result['shared_identity_coverage'].values():
            self.assertEqual(coverage['verified_foreground_manifests'], [])
            self.assertEqual(coverage['unclaimed_foreground_manifests'], ['files.json'])

    def test_malformed_shared_mapping_not_treated_as_empty(self):
        with self.assertRaisesRegex(ValueError, 'Invalid shared_apps mapping'):
            self.cohort(self.products(), [])

    def test_shared_identity_checks_external_fallback_too(self):
        products = self.products()
        self.external(products['x4'])
        products['x4']['after']['files.elf'] = self.other_client
        with self.assertRaisesRegex(ValueError, 'controller/view ELF bytes differ across lanes or fallback'):
            self.cohort(products, {'files': dict.fromkeys(products, 'files.json')})

    def test_symbol_evidence_path_and_digest_bound(self):
        spec = {digest(self.compacted): {'path': 'client.elf', 'sha256': digest(self.client)}}
        self.assertEqual(load_symbol_evidence(spec, self.root), {digest(self.compacted): self.client})
        spec[digest(self.compacted)]['sha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'Original symbol evidence digest differs'):
            load_symbol_evidence(spec, self.root)
        spec[digest(self.compacted)]['path'] = '../client.elf'
        with self.assertRaises(ValueError):
            load_symbol_evidence(spec, self.root)

    def assembler_inputs(self, root, invalid=False, first_adoption=False):
        cohort, packages, home = root / 'cohort', root / 'packages', root / 'home'
        packages.mkdir()
        home.mkdir()
        (packages / 'files-original.elf').write_bytes(self.client)
        (packages / 'quick-original.elf').write_bytes(self.quick_client)
        plan = {'resident_ui': {'symbol_evidence': {
            digest(self.client): {'path': 'files-original.elf', 'sha256': digest(self.client)},
            digest(self.quick_client): {'path': 'quick-original.elf', 'sha256': digest(self.quick_client)}}}}
        for lane, product in self.products().items():
            selection = json.loads(product['after']['boot.json'])['resident_shell']
            if first_adoption:
                for baseline in (False, True):
                    self.boot(product, lambda b: b.pop('resident_shell'), baseline)
                    product['before' if baseline else 'after']['files.elf'] = self.legacy
            if invalid and lane == 'x4':
                product['after']['files.elf'] = self.quick_client
            for name in ('before', 'after'):
                write_tree(cohort / lane / name, product[name])
            (cohort / lane / 'after-sd').mkdir()
            boot = json.loads(product['after']['boot.json'])
            row = boot['app_capabilities'][0]
            plan[lane] = {'inventory_sha256': fingerprint(inventory(product['after'], {})),
                'providers': [], 'aliases': [{'role': 'controller', 'manifest': 'default.json',
                    'route': {'storage': 'internal', 'path': 'default.elf'},
                    'original_policy_rows': [row], 'policy_rows': [copy.deepcopy(row)]}]}
            if first_adoption:
                package = packages / ('converted-' + lane)
                package.mkdir()
                declaration = json.loads(product['after']['files.json'])
                declaration['version'] = '1.0.1'
                manifest_bytes = encode(declaration)
                (package / 'files.json').write_bytes(manifest_bytes)
                (package / 'files.elf').write_bytes(self.client)
                client_row = boot['app_capabilities'][1]
                plan[lane]['app_updates'] = [{'manifest': 'files.json', 'package': package.name,
                    'manifest_file': 'files.json', 'elf_file': 'files.elf',
                    'manifest_sha256': digest(manifest_bytes), 'elf_sha256': digest(self.client),
                    'replace': {'manifest_sha256': digest(product['after']['files.json']),
                                'elf_sha256': digest(self.legacy)},
                    'route': {'storage': 'internal', 'path': 'files.elf'},
                    'original_policy_rows': [client_row], 'policy_rows': [copy.deepcopy(client_row)]}]
                plan[lane]['resident_policy'] = {'before': None, 'after': selection}
        common = self.fixture()['after']['default.json']
        (home / 'default.elf').write_bytes(self.compacted_host)
        (home / 'default.json').write_bytes(common)
        (home / 'debug').mkdir()
        (home / 'debug/default.elf').write_bytes(self.host)
        (home / 'build.json').write_bytes(encode({'shared_elf': digest(self.compacted_host),
            'manifest_sha256': digest(common), 'views': ['native-faces', 'overview-retained-desk'],
            'compaction': {'before_sha256': digest(self.host)}}))
        plan_path = root / 'plan.json'
        plan_path.write_bytes(encode(plan))
        return cohort, plan_path, home, packages, root / 'candidate'

    def test_assembler_enforces_gate_and_records_scope(self):
        with tempfile.TemporaryDirectory(prefix='resident-ui-assembly-') as temporary:
            args = self.assembler_inputs(Path(temporary))
            run(*args)
            receipt = json.loads((args[-1] / 'assembly.json').read_bytes())
            self.assertFalse(receipt['resident_ui']['all_applications_resident'])
            self.assertEqual(receipt['resident_ui']['shared_binaries']['base_ui']['sha256'], digest(self.compacted_host))
            self.assertEqual(receipt['products']['watch']['resident_ui']['application_count'], 3)

    def test_assembler_preserves_replay_inputs_separate_from_cumulative_baseline(self):
        with tempfile.TemporaryDirectory(prefix='resident-ui-replay-') as temporary:
            args = self.assembler_inputs(Path(temporary))
            # An earlier independently composed delta can change original bytes.
            # The immediate pre-Home baseline must remain independently replayable.
            (args[0] / 'watch/before/gameboy.elf').write_bytes(self.driver)
            run(*args)
            output = args[-1]
            self.assertEqual((output / 'watch/before/gameboy.elf').read_bytes(), self.driver)
            self.assertEqual((output / 'watch/resident-baseline/gameboy.elf').read_bytes(), self.legacy)
            replay = output / 'replay.json'
            subprocess.run([sys.executable, str(Path(__file__).with_name('check_resident_ui_cohort.py')),
                '--cohort', str(output), '--plan', str(output / 'resident-ui-plan.json'),
                '--packages', str(output), '--output', str(replay)], check=True, capture_output=True)
            original = json.loads((output / 'assembly.json').read_bytes())
            checked = json.loads(replay.read_bytes())
            self.assertEqual(checked['shared_binaries'], original['resident_ui']['shared_binaries'])
            for lane in ('watch', 'wave', 'x4'):
                self.assertEqual(checked['products'][lane], original['products'][lane]['resident_ui'])
                self.assertTrue((output / lane / 'resident-baseline-sd').is_dir())
                self.assertTrue((output / lane / 'after-sd').is_dir())

    def test_assembler_refuses_all_candidate_writes_if_one_lane_fails(self):
        with tempfile.TemporaryDirectory(prefix='resident-ui-assembly-') as temporary:
            args = self.assembler_inputs(Path(temporary), invalid=True)
            with self.assertRaisesRegex(ValueError, 'x4/files.elf.*foreground contains compiled Quick'):
                run(*args)
            self.assertFalse(args[-1].exists())

    def test_assembler_first_adoption_requires_explicit_policy_and_converted_client_package(self):
        with tempfile.TemporaryDirectory(prefix='resident-ui-adoption-') as temporary:
            args = self.assembler_inputs(Path(temporary), first_adoption=True)
            run(*args)
            self.assertEqual((args[-1] / 'watch/after/files.elf').read_bytes(), self.client)
            receipt = json.loads((args[-1] / 'assembly.json').read_bytes())
            self.assertIsNone(receipt['products']['watch']['resident_policy']['before'])
            self.assertEqual(receipt['products']['watch']['resident_ui']['legacy_exceptions'], ['gameboy.elf'])

    def test_assembler_policy_edit_refuses_stale_baseline(self):
        with tempfile.TemporaryDirectory(prefix='resident-ui-policy-') as temporary:
            args = self.assembler_inputs(Path(temporary))
            plan = json.loads(args[1].read_bytes())
            selection = json.loads((args[0] / 'watch/after/boot.json').read_bytes())['resident_shell']
            plan['watch']['resident_policy'] = {'before': None, 'after': selection}
            args[1].write_bytes(encode(plan))
            with self.assertRaisesRegex(ValueError, 'Resident policy baseline differs'):
                run(*args)
            self.assertFalse(args[-1].exists())


if __name__ == '__main__':
    unittest.main()
