#!/usr/bin/env python3
"""Exact six-input custody and frozen-recipe regressions."""
import ast
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import warnings
import zipfile

import recover_files_inputs as recovery


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Contract(unittest.TestCase):
    def test_original_hashes_and_frozen_recipe_are_preserved(self):
        lock = json.loads(recovery.DEFAULT_LOCK.read_bytes())
        self.assertEqual(set(lock['inputs']), {'watch.zip', 'wave.zip', 'watchrtc.zip',
                                             'wavertc.zip', 'x4-store.bin', 'x4-sd.zip'})
        self.assertEqual({name: item['sha256'] for name, item in lock['inputs'].items()}, recovery.INPUTS)
        tree = ast.parse((recovery.DEFAULT_LOCK.parents[1] / 'scripts/assemble_files_products.py').read_text())
        contracts = [ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign)
                     and any(isinstance(target, ast.Name) and target.id == 'expected' for target in node.targets)]
        self.assertEqual(contracts, [recovery.INPUTS])
        self.assertEqual(lock['source_heads']['System'], 'db47bebca498e1eb44559fdbf69002b935f42dac')
        self.assertEqual(lock['source_heads']['Utilities'], '8f690e51b8c5f2a1756066879c40636469023639')
        self.assertEqual(lock['source_heads']['CurrentSystem'], lock['artifact']['head_sha'])


class Recovery(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.archive, self.output = self.root / 'retained.zip', self.root / 'inputs'
        self.lock = copy.deepcopy(json.loads(recovery.DEFAULT_LOCK.read_bytes()))
        originals = {name: ('original:' + name).encode() for name in recovery.INPUTS}
        self.inputs = {name: sha(data) for name, data in originals.items()}
        patched = patch.object(recovery, 'INPUTS', self.inputs)
        patched.start()
        self.addCleanup(patched.stop)
        self.files = {'inputs/' + name: data for name, data in originals.items()}
        self.lock['inputs'] = {name: {'member': 'inputs/' + name, 'bytes': len(data), 'sha256': sha(data)}
                              for name, data in originals.items()}
        self.files.update({'source/' + name + '.head': (revision + '\n').encode()
                           for name, revision in self.lock['source_heads'].items()})
        self.authority = {'provenance': {'inputs': self.inputs, 'bootfs_tools': recovery.TOOLS},
                          'results': {'record': {'payload': {'inline': {
                              'products': {'watch': {}, 'wave': {}, 'x4': {}}}}}}}
        self.record('original-product-authority.json', self.authority)
        self.record('products/assembly.json', {'watch': {}, 'wave': {}, 'x4': {}})
        self.record('target/link-receipt.json', {'historical': True})
        self.files['target/file_browser.elf'] = b'historical application is not an input'
        expected = self.lock['artifact']
        self.artifact = {'id': expected['id'], 'name': expected['name'], 'expired': False,
                         'url': expected['artifact_url'],
                         'workflow_run': {'id': expected['run_id'], 'repository_id': expected['repository_id'],
                                          'head_repository_id': expected['repository_id'],
                                          'head_sha': expected['head_sha'], 'head_branch': expected['head_branch']}}
        self.run = {'id': expected['run_id'], 'workflow_id': expected['workflow_id'],
                    'path': expected['workflow_path'], 'head_sha': expected['head_sha'],
                    'head_branch': expected['head_branch'], 'status': 'completed', 'conclusion': 'success',
                    'repository': {'full_name': expected['repository']}}
        self.repack()

    def record(self, name, value):
        data = json.dumps(value, sort_keys=True).encode()
        self.files[name] = data
        self.lock['records'][name] = sha(data)

    def repack(self, extra=()):
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', UserWarning)
            with zipfile.ZipFile(self.archive, 'w') as archive:
                for name, data in [*self.files.items(), *extra]:
                    archive.writestr(name, data)
        self.lock['artifact'].update(bytes=self.archive.stat().st_size, sha256=sha(self.archive.read_bytes()))
        self.artifact.update(size_in_bytes=self.archive.stat().st_size,
                             digest='sha256:' + self.lock['artifact']['sha256'])

    def recover(self):
        return recovery.recover(self.archive, self.output, self.lock, self.artifact, self.run)

    def reject(self, message):
        with self.assertRaisesRegex(ValueError, message):
            self.recover()
        self.assertFalse(self.output.exists())

    def test_restores_all_six_originals_and_no_historical_built_products(self):
        receipt = self.recover()
        self.assertEqual({path.name: sha(path.read_bytes()) for path in self.output.iterdir()}, self.inputs)
        self.assertFalse(receipt['current_source_qualified'])
        self.assertFalse(receipt['product_admission_verified'])

    def test_original_rtc_archives_are_both_mandatory(self):
        for name in ('watchrtc.zip', 'wavertc.zip'):
            with self.subTest(name=name):
                data = self.files.pop('inputs/' + name)
                self.repack()
                self.reject('Original input missing')
                self.files['inputs/' + name] = data

    def test_changed_rtc_input_rejected_even_with_rebound_archive(self):
        data = self.files['inputs/watchrtc.zip']
        self.files['inputs/watchrtc.zip'] = bytes([data[0] ^ 1]) + data[1:]
        self.repack()
        self.reject('Original input bytes differ')

    def test_archive_corruption_is_rejected(self):
        data = bytearray(self.archive.read_bytes())
        data[-1] ^= 1
        self.archive.write_bytes(data)
        self.reject('Retained archive bytes differ')

    def test_expired_or_different_owning_run_is_rejected(self):
        self.artifact['expired'] = True
        self.reject('metadata differs or is expired')
        self.artifact['expired'] = False
        self.run['conclusion'] = 'failure'
        self.reject('not successful at the pinned source')

    def test_frozen_source_must_not_be_replaced_by_current_source(self):
        self.files['source/System.head'] = self.files['source/CurrentSystem.head']
        self.repack()
        self.reject('Retained source head differs: System')

    def test_current_source_must_match_artifact_head(self):
        self.lock['source_heads']['CurrentSystem'] = self.lock['source_heads']['System']
        self.files['source/CurrentSystem.head'] = self.files['source/System.head']
        self.repack()
        self.reject('CurrentSystem source does not match owning run')

    def test_authority_record_binds_all_six_original_hashes(self):
        self.authority['provenance']['inputs'] = {**self.inputs, 'wave.zip': 'f' * 64}
        self.record('original-product-authority.json', self.authority)
        self.repack()
        self.reject('Original product authority lineage differs')

    def test_authority_record_binds_exact_bootfs_tools(self):
        self.authority['provenance']['bootfs_tools'] = {}
        self.record('original-product-authority.json', self.authority)
        self.repack()
        self.reject('Original product authority lineage differs')

    def test_record_bytes_cannot_drift(self):
        self.files['target/link-receipt.json'] += b'\n'
        self.repack()
        self.reject('Retained Files record bytes differ')

    def test_duplicate_and_unsafe_members_are_rejected(self):
        self.repack([('inputs/watch.zip', self.files['inputs/watch.zip'])])
        self.reject('Duplicate ZIP path')
        self.repack([('../escape', b'bad')])
        self.reject('Unsafe ZIP path')

    def test_existing_directory_is_not_overwritten(self):
        self.output.mkdir()
        sentinel = self.output / 'keep'
        sentinel.write_text('original')
        with self.assertRaisesRegex(ValueError, 'Output already exists'):
            self.recover()
        self.assertEqual(sentinel.read_text(), 'original')

    def test_product_lane_inventory_must_stay_complete(self):
        self.record('products/assembly.json', {'watch': {}, 'x4': {}})
        self.repack()
        self.reject('Retained product lane inventory differs')


if __name__ == '__main__':
    unittest.main()
