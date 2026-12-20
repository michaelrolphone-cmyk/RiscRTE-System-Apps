#!/usr/bin/env python3
"""Actual ELF regressions for a bounded shared foreground selection."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from assemble_shared_home_cohort import (
    add_home_symbol_evidence, fingerprint, inventory, overlay, read_home_package, run,
    validate_resident_authority_delta,
)
from check_resident_ui_cohort import check_cohort, load_symbol_evidence
from compose_shared_app_cohort import digest, encode, write_tree
from prepare_resident_app_delta import prepare_delta
import test_resident_ui_cohort as fixture
from test_resident_ui_cohort import cap


class ResidentAppDelta(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture.ResidentComposition.setUpClass()

    @classmethod
    def tearDownClass(cls):
        fixture.ResidentComposition.tearDownClass()

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='resident-app-delta-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cohort, self.home, self.packages = [self.root / x for x in ('cohort', 'home', 'packages')]
        self.f = fixture.ResidentComposition()
        self.plans, self.products, self.recipe = {}, {}, {
            'schema': 1, 'application': {'package': 'calculator', 'manifest_file': 'calculator.json',
                                       'elf_file': 'calculator.elf'}, 'products': {}}
        self.manifest = {'type': 'application', 'id': 'calculator', 'version': '0.2.0',
                         'architecture': 'xtensa-esp32s3', 'entry': 'app_main',
                         'file_name': 'calculator.elf', 'requires': [], 'optional': [cap('ui.scene')]}
        self.install_package(self.f.other_client)
        write_tree(self.packages, {'files-original.elf': self.f.client})
        for lane in ('watch', 'wave', 'x4'):
            product = self.f.fixture()
            entries, sd = product['before'], product['before_sd']
            boot = json.loads(entries['boot.json'])
            old = {'type': 'application', 'id': 'calculator', 'version': '0.1.0',
                   'architecture': 'xtensa-esp32s3', 'entry': 'app_main', 'icon': 'calculator-icon',
                   'file_name': 'calculator.elf', 'requires': [cap('display.output'), cap('storage.shared-data')]}
            entries['calculator.json'] = encode(old)
            entries['user-records.dat'] = b'owned data must survive capability retirement'
            boot['shared_data_namespaces'] = {'11': {'file': 'user-records.dat', 'owner': 'calculator'}}
            grants = [cap('display.output', 7), {**cap('storage.shared-data', 11), 'file': 'user-records.dat'}]
            row = {'manifest': 'calculator.json', 'grants': grants}
            route = {'storage': 'internal', 'path': 'calculator.elf'}
            old_elf = self.f.client if lane == 'x4' else self.f.legacy
            if lane == 'watch':
                entries['calculator.elf'] = old_elf
            else:
                route = {'storage': 'sd', 'path': 'Apps/calculator/calculator.elf'}
                row['image_source'] = {'volume_instance': 9, 'path': route['path']}
                if lane == 'x4':
                    row['catalog_authority'] = True
                sd[route['path']] = old_elf
                sd['Apps/calculator/manifest.json'] = entries['calculator.json']
            boot['app_capabilities'].append(row)
            old_role = 'foreground' if lane == 'x4' else 'legacy'
            boot['resident_shell'][old_role].append('calculator.elf')
            entries['boot.json'] = encode(boot)
            home_row = copy.deepcopy(boot['app_capabilities'][0])
            self.plans[lane] = {'inventory_sha256': fingerprint(inventory(entries, sd)),
                'aliases': [{'role': 'controller', 'manifest': 'default.json',
                             'route': {'storage': 'internal', 'path': 'default.elf'},
                             'original_policy_rows': [home_row], 'policy_rows': [copy.deepcopy(home_row)]}]}
            write_tree(self.cohort / lane / 'before', entries)
            write_tree(self.cohort / lane / 'after', entries)
            (self.cohort / lane / 'after-sd').mkdir(parents=True)
            write_tree(self.cohort / lane / 'after-sd', sd)
            self.products[lane] = (entries, sd)
            proposed = copy.deepcopy(row)
            proposed['grants'] = [cap('ui.scene', 0)]
            update = {'manifest': 'calculator.json', 'route': route,
                      'replace': {'manifest_sha256': digest(entries['calculator.json']), 'elf_sha256': digest(old_elf)},
                      'original_policy_rows': [copy.deepcopy(row)], 'policy_rows': [proposed],
                      'resident_authority_delta': {'retired': copy.deepcopy(grants), 'added': [cap('ui.scene', 0)]}}
            if lane != 'watch':
                update['external_manifest'] = {'path': 'Apps/calculator/manifest.json',
                                               'before_sha256': digest(entries['calculator.json'])}
            self.recipe['products'][lane] = {'inventory_sha256': fingerprint(inventory(entries, sd)),
                'resident_role': {'path': 'calculator.elf', 'before': old_role}, 'update': update}
        self.plans['resident_ui'] = {'symbol_evidence': {
            digest(self.f.client): {'path': 'files-original.elf', 'sha256': digest(self.f.client)}},
            'shared_apps': {'files': dict.fromkeys(('watch', 'wave', 'x4'), 'files.json')}}
        self.recipe['base_plan_sha256'] = fingerprint(self.plans)
        common = json.loads(self.products['watch'][0]['default.json'])
        write_tree(self.home, {'default.elf': self.f.host, 'default.json': encode(common),
            'debug/default.elf': self.f.host, 'build.json': encode({
                'shared_elf': digest(self.f.host), 'manifest_sha256': digest(encode(common)),
                'views': ['native-faces', 'overview-retained-desk'],
                'compaction': {'before_sha256': digest(self.f.host)}})})

    def install_package(self, data):
        build = {'id': self.manifest['id'], 'version': self.manifest['version'],
                 'file': self.manifest['file_name'], 'sha256': digest(data), 'size_bytes': len(data),
                 'defines': [], 'exports': ['app_main', 'risc_resident_app_descriptor_v1']}
        write_tree(self.packages, {'calculator/calculator.elf': data,
            'calculator/calculator.json': encode(self.manifest), 'calculator/build.json': encode(build)})
        self.recipe['application'].update(elf_sha256=digest(data), manifest_sha256=digest(encode(self.manifest)))
        self.recipe['original'] = {'path': 'calculator/calculator.elf', 'sha256': digest(data)}
        self.recipe['build_receipt'] = {'path': 'calculator/build.json', 'sha256': digest(encode(build))}

    def prepare(self):
        return prepare_delta(self.plans, self.cohort, self.home, self.packages, self.recipe)

    def with_storage(self):
        self.manifest['optional'].append(cap('storage.key-value'))
        self.install_package(self.f.other_client)
        for lane, (entries, sd) in self.products.items():
            boot = json.loads(entries['boot.json'])
            row = boot['app_capabilities'][-1]
            retained = [cap('storage.key-value', 2), cap('storage.key-value', 1)]
            if lane == 'watch':
                retained.append(cap('storage.key-value', 3))
            row['grants'].extend(copy.deepcopy(retained))
            old = json.loads(entries['calculator.json'])
            old['optional'] = [cap('storage.key-value')]
            entries['calculator.json'] = encode(old)
            entries['boot.json'] = encode(boot)
            entries['private-record-snapshot.dat'] = b'SW01 legacy bytes and SWU1 UTC bytes'
            item = self.recipe['products'][lane]
            update = item['update']
            update['replace']['manifest_sha256'] = digest(entries['calculator.json'])
            update['original_policy_rows'] = [copy.deepcopy(row)]
            update['policy_rows'][0]['grants'].extend(copy.deepcopy(retained))
            if lane != 'watch':
                sd['Apps/calculator/manifest.json'] = entries['calculator.json']
                update['external_manifest']['before_sha256'] = digest(entries['calculator.json'])
            write_tree(self.cohort/lane/'before', entries)
            write_tree(self.cohort/lane/'after', entries)
            write_tree(self.cohort/lane/'after-sd', sd)
            self.plans[lane]['inventory_sha256'] = fingerprint(inventory(entries, sd))
            item['inventory_sha256'] = fingerprint(inventory(entries, sd))
        self.recipe['base_plan_sha256'] = fingerprint(self.plans)
        proof = encode({'scope': 'Namespace guard unit fixture, not Stopwatch runtime evidence'})
        write_tree(self.packages, {'calculator/state-proof.json': proof})
        self.storage = {'schema': 1, 'application': 'calculator', 'elf_sha256': digest(self.f.other_client),
            'grants': [cap('storage.key-value', 2)],
            'records': [{'instance_id': 2, 'key': 'stopwatch', 'encoding': 'SW01', 'bytes': 20},
                        {'instance_id': 2, 'key': 'stopwatch_utc', 'encoding': 'SWU1', 'bytes': 20}],
            'evidence': [{'path': 'calculator/state-proof.json', 'sha256': digest(proof)}]}
        self.write_storage_contract()

    def write_storage_contract(self):
        data = encode(self.storage)
        write_tree(self.packages, {'calculator/storage-contract.json': data})
        self.recipe['storage_contract'] = {'path': 'calculator/storage-contract.json', 'sha256': digest(data)}

    def test_existing_namespace_keys_extra_grants_and_bytes_are_preserved(self):
        self.with_storage()
        selected, receipt = self.prepare()
        products, _ = self.overlay_products(selected)
        for lane, product in products.items():
            self.assertEqual(product['before']['private-record-snapshot.dat'],
                             product['after']['private-record-snapshot.dat'])
            contract = receipt['products'][lane]['preserved_storage']
            self.assertEqual(contract['records'], self.storage['records'])
            self.assertEqual([g['instance_id'] for g in contract['all_existing_key_value_grants_preserved']],
                             [2, 1, 3] if lane == 'watch' else [2, 1])
            self.assertFalse(contract['namespace_migration'])
            self.assertFalse(contract['device_data_read_or_written'])

    def test_stateful_foreground_cannot_omit_owning_contract(self):
        self.with_storage(); del self.recipe['storage_contract']
        with self.assertRaisesRegex(ValueError, 'explicit existing storage contract'):
            self.prepare()

    def test_contract_must_name_an_existing_authorized_namespace(self):
        self.with_storage(); self.storage['grants'][0]['instance_id'] = 12
        for record in self.storage['records']: record['instance_id'] = 12
        self.write_storage_contract()
        with self.assertRaisesRegex(ValueError, 'namespace authority changed or was absent'):
            self.prepare()

    def test_contract_cannot_be_reused_for_another_binary(self):
        self.with_storage(); self.storage['elf_sha256'] = '0'*64; self.write_storage_contract()
        with self.assertRaisesRegex(ValueError, 'application or ELF differs'):
            self.prepare()

    def test_contract_record_keys_cannot_alias(self):
        self.with_storage(); self.storage['records'][1]['key'] = 'stopwatch'; self.write_storage_contract()
        with self.assertRaisesRegex(ValueError, 'Duplicate reviewed storage record'):
            self.prepare()

    def test_contract_requires_owning_behavior_evidence_bytes(self):
        self.with_storage(); self.storage['evidence'][0]['sha256'] = '0'*64; self.write_storage_contract()
        with self.assertRaisesRegex(ValueError, 'owning evidence: bytes differ'):
            self.prepare()

    def test_contract_cannot_silently_drop_extra_private_authority(self):
        self.with_storage()
        update = self.recipe['products']['watch']['update']
        grant = cap('storage.key-value', 3)
        update['policy_rows'][0]['grants'].remove(grant)
        update['resident_authority_delta']['retired'].append(grant)
        with self.assertRaisesRegex(ValueError, 'existing key-value namespace authority changed'):
            self.prepare()

    def test_preservation_contract_rejects_consistent_added_namespace_authority(self):
        self.with_storage()
        update = self.recipe['products']['watch']['update']
        grant = cap('storage.key-value', 99)
        update['policy_rows'][0]['grants'].append(grant)
        update['resident_authority_delta']['added'].append(grant)
        # The ledger is consistent, but neither preserving layer may admit
        # a new namespace, even with an available storage provider.
        with self.assertRaisesRegex(ValueError, 'New persistent storage authority needs an owning migration'):
            validate_resident_authority_delta(update['original_policy_rows'][0]['grants'],
                update['policy_rows'][0]['grants'], update['resident_authority_delta'], self.manifest,
                {('ui.scene', 1, 0): 'scene.json', ('storage.key-value', 1, 99): 'kv99.json'},
                self.f.other_client)
        with self.assertRaisesRegex(ValueError, 'existing key-value namespace authority changed'):
            self.prepare()

    def test_existing_namespace_order_does_not_change_authority(self):
        self.with_storage()
        for product in self.recipe['products'].values():
            product['update']['policy_rows'][0]['grants'].reverse()
        _, receipt = self.prepare()
        self.assertFalse(receipt['products']['watch']['preserved_storage']['namespace_migration'])

    def overlay_products(self, selected):
        elf, common, build = read_home_package(self.home)
        products = {}
        for lane, (before, sd) in self.products.items():
            after, after_sd, _ = overlay(before, sd, selected[lane], elf, common, self.packages)
            products[lane] = {'before': before, 'before_sd': sd, 'after': after, 'after_sd': after_sd}
        originals = add_home_symbol_evidence(self.home, build, elf,
            load_symbol_evidence(selected['resident_ui']['symbol_evidence'], self.packages))
        return products, originals

    def test_actual_roles_shared_bytes_and_exact_preservation(self):
        original = copy.deepcopy(self.plans)
        selected, receipt = self.prepare()
        self.assertEqual(self.plans, original)
        self.assertTrue(receipt['complete_cohort_gate_required'])
        self.assertFalse(receipt['product_admission'])
        products, originals = self.overlay_products(selected)
        checked = check_cohort(products, selected['resident_ui']['shared_apps'], originals)
        self.assertEqual(checked['shared_binaries']['calculator']['sha256'], digest(self.f.other_client))
        for lane, product in products.items():
            before, after = product['before'], product['after']
            self.assertEqual(after['user-records.dat'], before['user-records.dat'])
            self.assertEqual(after['gameboy.elf'], before['gameboy.elf'])
            self.assertEqual(after['files.elf'], before['files.elf'])
            b, a = json.loads(before['boot.json']), json.loads(after['boot.json'])
            self.assertEqual(b['shared_data_namespaces'], a['shared_data_namespaces'])
            self.assertEqual(b['drivers'], a['drivers'])
            self.assertEqual(checked['products'][lane]['foreground_count'], 2)
            self.assertEqual(checked['products'][lane]['legacy_exceptions'], ['gameboy.elf'])
            self.assertEqual(json.loads(after['calculator.json'])['icon'], 'calculator-icon')
            if lane != 'watch':
                self.assertEqual(product['after_sd']['Apps/calculator/manifest.json'], after['calculator.json'])
                self.assertEqual(b['app_capabilities'][-1]['image_source'], a['app_capabilities'][-1]['image_source'])
            if lane == 'x4':
                self.assertTrue(a['app_capabilities'][-1]['catalog_authority'])

    def test_base_plan_change_is_refused(self):
        self.plans['watch']['future-selection'] = True
        with self.assertRaisesRegex(ValueError, 'base plan differs'):
            self.prepare()

    def test_exact_inventory_change_is_refused(self):
        self.recipe['products']['wave']['inventory_sha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'delta inventory differs'):
            self.prepare()

    def test_expected_previous_role_is_not_inferred(self):
        self.recipe['products']['watch']['resident_role']['before'] = 'foreground'
        with self.assertRaisesRegex(ValueError, 'application role differs'):
            self.prepare()

    def test_legacy_binary_cannot_be_relabelled(self):
        self.install_package(self.f.legacy)
        with self.assertRaisesRegex(ValueError, 'resident descriptor'):
            self.prepare()

    def test_host_cannot_receive_foreground_authority(self):
        self.install_package(self.f.host)
        with self.assertRaisesRegex(ValueError, 'foreground descriptor'):
            self.prepare()

    def test_compiled_quick_in_foreground_is_refused(self):
        self.install_package(self.f.quick_client)
        with self.assertRaisesRegex(ValueError, 'compiled Quick'):
            self.prepare()

    def test_compacted_original_is_not_inferred(self):
        self.install_package(self.f.compacted)
        with self.assertRaisesRegex(ValueError, 'local symbols were discarded'):
            self.prepare()

    def test_build_receipt_cannot_claim_another_image(self):
        path = self.packages / 'calculator/build.json'
        build = json.loads(path.read_text())
        build['sha256'] = '0' * 64
        path.write_bytes(encode(build))
        self.recipe['build_receipt']['sha256'] = digest(path.read_bytes())
        with self.assertRaisesRegex(ValueError, 'build receipt differs'):
            self.prepare()

    def test_retired_authority_must_be_complete(self):
        self.recipe['products']['watch']['update']['resident_authority_delta']['retired'].pop()
        with self.assertRaisesRegex(ValueError, 'exact grant delta'):
            self.prepare()

    def test_retired_authority_cannot_invent_an_old_grant(self):
        self.recipe['products']['watch']['update']['resident_authority_delta']['retired'].append(cap('radio.iq', 5))
        with self.assertRaisesRegex(ValueError, 'exact grant delta'):
            self.prepare()

    def test_retained_declaration_cannot_lose_authority(self):
        self.manifest['optional'].append(cap('display.output'))
        self.install_package(self.f.other_client)
        with self.assertRaisesRegex(ValueError, 'still-declared capability'):
            self.prepare()

    def test_added_grant_needs_exact_provider(self):
        item = self.recipe['products']['watch']['update']
        item['policy_rows'][0]['grants'][0]['instance_id'] = 999
        item['resident_authority_delta']['added'][0]['instance_id'] = 999
        with self.assertRaisesRegex(ValueError, 'provider absent'):
            self.prepare()

    def test_new_namespace_authority_is_not_invented(self):
        grant = {**cap('storage.shared-data', 12), 'file': 'new.dat'}
        with self.assertRaisesRegex(ValueError, 'namespace-bearing'):
            validate_resident_authority_delta([], [grant], {'retired': [], 'added': [grant]},
                {'optional': [cap('storage.shared-data')]}, {}, self.f.client)

    def test_added_grant_must_be_declared(self):
        grant = cap('display.output', 7)
        with self.assertRaisesRegex(ValueError, 'not declared'):
            validate_resident_authority_delta([], [grant], {'retired': [], 'added': [grant]},
                self.manifest, {('display.output', 1, 7): 'display/manifest.json'}, self.f.client)

    def test_ordinary_home_overlay_cannot_use_authority_delta(self):
        plan = copy.deepcopy(self.plans['watch'])
        plan['aliases'][0]['resident_authority_delta'] = {'retired': [], 'added': []}
        before, sd = self.products['watch']
        with self.assertRaisesRegex(ValueError, 'independent application update'):
            overlay(before, sd, plan, self.f.host, json.loads(before['default.json']), self.packages)

    def test_external_manifest_is_mandatory_for_this_sd_selection(self):
        del self.recipe['products']['wave']['update']['external_manifest']
        with self.assertRaisesRegex(ValueError, 'explicit manifest update'):
            self.prepare()

    def test_external_manifest_must_match_installed_declaration(self):
        entries, sd = self.products['wave']
        sd['Apps/calculator/manifest.json'] = encode({**json.loads(entries['calculator.json']), 'id': 'other'})
        write_tree(self.cohort / 'wave/after-sd', sd)
        self.plans['wave']['inventory_sha256'] = fingerprint(inventory(entries, sd))
        self.recipe['base_plan_sha256'] = fingerprint(self.plans)
        self.recipe['products']['wave']['inventory_sha256'] = fingerprint(inventory(entries, sd))
        self.recipe['products']['wave']['update']['external_manifest']['before_sha256'] = digest(sd['Apps/calculator/manifest.json'])
        with self.assertRaisesRegex(ValueError, 'differs from installed declaration'):
            self.prepare()

    def test_external_manifest_cannot_overwrite_another_directory(self):
        self.recipe['products']['wave']['update']['external_manifest']['path'] = 'Apps/files/manifest.json'
        with self.assertRaisesRegex(ValueError, 'outside its selected directory'):
            self.prepare()

    def test_unrelated_authority_field_cannot_change(self):
        self.recipe['products']['x4']['update']['policy_rows'][0]['catalog_authority'] = False
        with self.assertRaisesRegex(ValueError, 'Only explicit grant'):
            self.prepare()

    def test_complete_gate_still_requires_other_app_originals(self):
        del self.plans['resident_ui']['symbol_evidence'][digest(self.f.client)]
        self.recipe['base_plan_sha256'] = fingerprint(self.plans)
        selected, receipt = self.prepare()
        self.assertFalse(receipt['product_admission'])
        path = self.root / 'selected.json'
        path.write_bytes(encode(selected))
        output = self.root / 'complete-candidate'
        with self.assertRaisesRegex(ValueError, 'files.elf.*missing explicit original'):
            run(self.cohort, path, self.home, self.packages, output)
        self.assertFalse(output.exists())


if __name__ == '__main__':
    unittest.main()
