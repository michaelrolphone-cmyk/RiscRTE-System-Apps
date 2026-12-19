#!/usr/bin/env python3
"""Custody and preservation regressions for retained delivered-input recovery."""
import copy
import hashlib
import json
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch
import warnings
import zipfile

from compose_shared_app_cohort import encode
from prepare_delivered_app_cohort import ARTIFACTS
from recover_delivered_app_cohort import DEFAULT_LOCK, LANES, RECORDS, recover


def sha(data):
    return hashlib.sha256(data).hexdigest()


class RetainedRecovery(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='retained-cohort-test-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.archive = self.root / 'retained.zip'
        self.output = self.root / 'restored'
        self.files = {}
        inputs = {name: ('original-' + name).encode() for name in ('watch.zip', 'wave.zip', 'x4-store.bin')}
        self.files.update({'inputs/' + name: data for name, data in inputs.items()})
        replacement = patch('recover_delivered_app_cohort.INPUTS', {name: sha(data) for name, data in inputs.items()})
        replacement.start()
        self.addCleanup(replacement.stop)
        sources = [{'label': name, 'repository': repo, 'artifact_id': ident, 'sha256': digest}
                   for name, (repo, ident, digest) in ARTIFACTS.items()]
        self.files['sources.json'] = encode(sources)
        for lane in LANES:
            boot = {'board': lane, 'default_app': 'default.elf', 'drivers': [],
                    'app_capabilities': [{'manifest': 'default.json', 'grants': []}]}
            manifest = {'type': 'application', 'id': lane + '-home', 'file_name': 'default.elf'}
            for stage in ('before', 'after'):
                prefix = 'composed/' + lane + '/' + stage + '/'
                self.files[prefix + 'boot.json'] = encode(boot)
                self.files[prefix + 'default.json'] = encode(manifest)
                self.files[prefix + 'default.elf'] = (lane + '-' + stage).encode()
                self.files[prefix + 'private/saved.dat'] = b'\x00unchanged saved state\xff'
                self.files[prefix + 'cohort.json'] = b'{ "version" : "historical" }\n'
            if lane != 'watch':
                for stage in ('before-sd', 'after-sd'):
                    self.files['composed/' + lane + '/' + stage + '/Apps/legacy.elf'] = b'original SD object'
        self.records()
        self.write_archive()

    def file_map(self, lane, directory):
        prefix = 'composed/' + lane + '/' + directory + '/'
        return {name[len(prefix):]: sha(data) for name, data in self.files.items() if name.startswith(prefix)}

    def records(self):
        composition, authority, inventory = {}, {}, {}
        for lane in LANES:
            files, sd = self.file_map(lane, 'after'), self.file_map(lane, 'after-sd')
            prefix = 'composed/' + lane + '/after/'
            boot = json.loads(self.files[prefix + 'boot.json'])
            manifests = {row['manifest']: json.loads(self.files[prefix + row['manifest']])
                         for row in boot['drivers'] + boot['app_capabilities']}
            record = {'files': files, 'sd_files': sd, 'boot': boot, 'manifests': manifests,
                      'deployment_metadata': {'cohort.json': json.loads(self.files[prefix + 'cohort.json'])}}
            authority[lane] = {'inventory': record, 'sha256': sha(encode(record))}
            composition[lane] = {'files': files, 'sd_files': sd, 'sources': []}
            inventory[lane] = {'boot': boot, 'manifests': manifests}
        self.files['composed/composition.json'] = encode({'schema': 1, 'packed': False, 'products': composition})
        self.files['home-authority-inventory.json'] = encode(authority)
        self.files['inventory.json'] = json.dumps(inventory, indent=1).encode() + b'\n'
        self.files['baseline-inventory.json'] = b'{ "historical_baseline": true }\n'

    def write_archive(self, extra=()):
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', UserWarning)
            with zipfile.ZipFile(self.archive, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
                for name, data in self.files.items():
                    archive.writestr(name, data)
                for info, data in extra:
                    archive.writestr(info, data)
        self.lock = json.loads(DEFAULT_LOCK.read_bytes())
        self.lock['artifact']['sha256'] = sha(self.archive.read_bytes())
        self.lock['artifact']['bytes'] = self.archive.stat().st_size
        with zipfile.ZipFile(self.archive) as archive:
            infos = archive.infolist()
            hashes = {info.filename: sha(archive.read(info)) for info in infos if not info.is_dir()}
            self.lock['content'] = {'members': len(infos), 'expanded_bytes': sum(i.file_size for i in infos),
                                    'file_inventory_sha256': sha(encode(hashes)),
                                    'records': {name: hashes[name] for name in RECORDS if name in hashes}}
        expected = self.lock['artifact']
        self.metadata = {'id': expected['id'], 'name': expected['name'], 'expired': False,
                         'size_in_bytes': expected['bytes'], 'digest': 'sha256:' + expected['sha256'],
                         'url': expected['artifact_url'],
                         'workflow_run': {'id': expected['run_id'], 'repository_id': expected['repository_id'],
                                          'head_repository_id': expected['repository_id'],
                                          'head_sha': expected['head_sha'], 'head_branch': expected['head_branch']}}
        self.run = {'id': expected['run_id'], 'workflow_id': expected['workflow_id'],
                    'path': expected['workflow_path'], 'head_sha': expected['head_sha'],
                    'head_branch': expected['head_branch'], 'status': 'completed', 'conclusion': 'success',
                    'repository': {'full_name': expected['repository']}}

    def restore(self):
        return recover(self.archive, self.output, self.lock, self.metadata, self.run)

    def refused(self, message):
        with self.assertRaisesRegex(ValueError, message):
            self.restore()
        self.assertFalse(self.output.exists())

    def test_exact_files_and_empty_sd_directories_preserved(self):
        receipt = self.restore()
        actual = {p.relative_to(self.output).as_posix(): p.read_bytes()
                  for p in self.output.rglob('*') if p.is_file()}
        self.assertEqual(actual, self.files)
        self.assertTrue((self.output / 'composed/watch/before-sd').is_dir())
        self.assertTrue((self.output / 'composed/watch/after-sd').is_dir())
        self.assertEqual(receipt['files_restored'], len(self.files))
        for key in ('current_source_qualified', 'resident_ui_verified', 'native_dependency_closure_verified', 'target_execution'):
            self.assertIs(receipt[key], False)

    def test_changed_archive_bytes_rejected_before_output(self):
        data = bytearray(self.archive.read_bytes())
        data[50] ^= 1
        self.archive.write_bytes(data)
        self.refused('Retained archive bytes differ')

    def test_artifact_identity_and_expiration_bound(self):
        original = copy.deepcopy(self.metadata)
        for key, value in (('id', 1), ('name', 'another-cohort'), ('size_in_bytes', 1),
                           ('digest', 'sha256:' + '0' * 64), ('expired', True), ('url', 'https://example.invalid')):
            with self.subTest(key=key):
                self.metadata = copy.deepcopy(original)
                self.metadata[key] = value
                self.refused('artifact metadata differs')
        for key, value in (('id', 1), ('repository_id', 1), ('head_repository_id', 1),
                           ('head_sha', '0' * 40), ('head_branch', 'different')):
            with self.subTest(workflow_key=key):
                self.metadata = copy.deepcopy(original)
                self.metadata['workflow_run'][key] = value
                self.refused('owning run differs')

    def test_successful_run_at_exact_source_required(self):
        original = copy.deepcopy(self.run)
        for key, value in (('id', 1), ('workflow_id', 1), ('path', '.github/workflows/other.yml'),
                           ('head_sha', '0' * 40), ('status', 'queued'), ('conclusion', 'failure'),
                           ('repository', {'full_name': 'another/repository'})):
            with self.subTest(key=key):
                self.run = copy.deepcopy(original)
                self.run[key] = value
                self.refused('not successful at the pinned source')

    def test_original_qualification_lineage_not_replaced_by_new_archive_pin(self):
        sources = json.loads(self.files['sources.json'])
        sources[1]['artifact_id'] += 1
        self.files['sources.json'] = encode(sources)
        self.write_archive()
        self.refused('source lineage differs')

    def test_original_product_inputs_not_replaced_by_new_archive_pin(self):
        self.files['inputs/watch.zip'] = b'different product bytes'
        self.write_archive()
        self.refused('Original product input bytes differ')

    def test_complete_inventory_and_record_pins_checked(self):
        self.lock['content']['file_inventory_sha256'] = '0' * 64
        self.refused('complete file inventory differs')
        self.write_archive()
        self.lock['content']['records']['inventory.json'] = '0' * 64
        self.refused('inventory record bytes differ')

    def test_missing_before_boot_and_inputs_rejected(self):
        original = dict(self.files)
        for name, error in (('composed/watch/before/boot.json', 'Missing retained boot inventory'),
                            ('inputs/watch.zip', 'Incomplete retained cohort')):
            with self.subTest(name=name):
                self.files = {key: value for key, value in original.items() if key != name}
                self.write_archive()
                self.refused(error)

    def test_composition_and_authority_match_retained_bytes(self):
        self.files['composed/wave/after/default.elf'] = b'changed payload'
        self.write_archive()
        self.refused('composed file hashes differ')
        self.records()
        authority = json.loads(self.files['home-authority-inventory.json'])
        authority['wave']['inventory']['boot']['default_app'] = 'wrong.elf'
        self.files['home-authority-inventory.json'] = encode(authority)
        self.write_archive()
        self.refused('Home authority inventory differs')

    def test_unsafe_paths_refused_even_with_matching_archive_digest(self):
        for name in ('../escape', '/outside', 'C:/outside', 'composed\\watch\\after\\bad',
                     'composed/watch/after/../bad', 'composed/watch/after/./bad', 'composed/watch/after//bad'):
            with self.subTest(name=name):
                self.write_archive([(name, b'unsafe')])
                self.refused('Unsafe ZIP path')

    def test_duplicate_and_file_directory_aliases_refused(self):
        self.write_archive([('composed/watch/after/boot.json', b'duplicate')])
        self.refused('Duplicate ZIP path')
        self.write_archive([('composed/watch/after/private', b'file hides directory')])
        self.refused('file/directory collision')

    def test_symlinks_and_unexpected_members_refused(self):
        link = zipfile.ZipInfo('composed/watch/after/link')
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        self.write_archive([(link, b'/outside')])
        self.refused('Unsupported ZIP member')
        self.write_archive([('other-product.bin', b'unreviewed')])
        self.refused('Unexpected retained cohort member')

    def test_existing_output_and_failed_extraction_do_not_leave_partial_cohort(self):
        with patch('recover_delivered_app_cohort.shutil.copyfileobj', side_effect=OSError('simulated read failure')):
            with self.assertRaisesRegex(OSError, 'simulated read failure'):
                self.restore()
        self.assertFalse(self.output.exists())
        self.output.mkdir()
        marker = self.output / 'keep'
        marker.write_bytes(b'untouched')
        with self.assertRaisesRegex(ValueError, 'Output already exists'):
            self.restore()
        self.assertEqual(marker.read_bytes(), b'untouched')

    def test_historical_missing_route_is_preserved_without_qualification_claim(self):
        path = 'composed/watch/after/boot.json'
        boot = json.loads(self.files[path])
        boot['app_capabilities'][0]['image_source'] = {
            'volume_instance': 9, 'path': 'Apps/missing.elf', 'internal_fallback': True}
        self.files[path] = encode(boot)
        self.records()
        self.write_archive()
        receipt = self.restore()
        self.assertEqual((self.output / path).read_bytes(), self.files[path])
        self.assertFalse((self.output / 'composed/watch/after-sd/Apps/missing.elf').exists())
        self.assertIs(receipt['resident_ui_verified'], False)


if __name__ == '__main__':
    unittest.main()
