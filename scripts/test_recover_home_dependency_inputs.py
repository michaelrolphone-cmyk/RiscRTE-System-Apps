#!/usr/bin/env python3
"""Retained dependency custody, current-lock binding, and preservation tests."""
import copy
import json
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import call, patch
import warnings
import zipfile

from compose_shared_app_cohort import encode
import recover_home_dependency_inputs as recovery


def record(raw):
    return {'bytes': len(raw), 'sha256': recovery.digest(raw)}


class DependencyRecovery(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='retained-dependency-test-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.archive = self.root / 'retained.zip'
        self.output = self.root / 'restored'
        # These tests exercise proof custody/delegation. The real retained ZIPs
        # are also validated with the unchanged production proof verifier.
        verifier = patch.object(recovery, 'verify_archive')
        self.verifier = verifier.start()
        self.addCleanup(verifier.stop)
        self.use_family('x4-bridge')

    def use_family(self, family):
        self.family = family
        self.contracts = recovery.current_contracts()
        self.files = {name: ('original bytes: ' + name).encode() for name in recovery.expected_files(family)}
        if family == 'x4-bridge':
            self.files['x4/artifact-lock.json'] = encode(recovery.X4_LOCK)
            cases = ('enter-owner-deep', 'enter-owner-light', 'enter-owner-display', 'enter-owner-display-resume',
                     'enter-take-deep', 'enter-take-light', 'enter-take-display', 'enter-take-display-resume',
                     'enter-take-nested', 'enter-take-nested-unknown', 'enter-owner-display-unknown')
            receipt = {'source': recovery.X4_LOCK['source'], 'physical_hardware_tested': False,
                       'runs': [{'mode': mode, 'case': case} for mode in ('normal', 'sanitized') for case in cases],
                       'products': [], 'sha256': {}}
            for product, package in recovery.X4_PACKAGES.items():
                prefix = 'x4/packages/' + package + '/'
                receipt['products'].append({'id': product, **record(self.files[prefix + 'driver.elf'])})
                receipt['sha256']['minimal/drivers/' + product + '/manifest.json'] = record(
                    self.files[prefix + 'manifest.json'])['sha256']
            self.files['x4/receipt.json'] = encode(receipt)
            self.files['x4/source/x4.head'] = (recovery.X4_LOCK['source'] + '\n').encode()
        else:
            self.make_native()
        self.write_archive()

    def make_native(self):
        self.files['native/artifact-lock.json'] = encode(self.contracts['native'])
        for lane, item in self.contracts['native'].items():
            retained = 'native/receipts/' + lane + '/'
            firmware = b'firmware\x00RISC_RUNTIME_VERSION:' + item['runtime_version'].encode() + b'\x00original'
            self.files[retained + 'firmware.bin'] = firmware
            self.files['native/packages/native-' + lane + '/firmware.bin'] = firmware
            sources = {'product': {'revision': item['source_revision']},
                       'runtime': {'revision': item['runtime_revision']}}
            if lane == 'x4':
                qualification = {'sources': sources, 'factory_image': False, 'hardware_tested': False}
                keys = ('firmware_bin', 'firmware_elf', 'bootloader', 'partitions')
                for name in ('product', 'runtime'):
                    self.files[retained + name + '-identity.txt'] = (sources[name]['revision'] + ' tree\n').encode()
            else:
                qualification = {key: item[key] for key in ('source_revision', 'runtime_revision', 'runtime_version')}
                qualification.update(hardware_tested=False, product_composed=False, device_accessed=False,
                                     linked_capacity=recovery.CAPACITY, capacity_memory={'evidence': True},
                                     native={'evidence': True})
                self.files[retained + 'source-lock.json'] = encode({'sources': sources})
                keys = recovery.BINARIES
            qualification['artifacts'] = {key: record(self.files[retained + name])
                                           for name, key in zip(recovery.BINARIES, keys)}
            self.put_qualification(lane, qualification)
        receipts = []
        for item in self.contracts['owning']:
            run = {'id': item['run_id'], 'head_sha': item['head_sha'], 'name': item['workflow'],
                   'status': 'completed', 'conclusion': 'success', 'repository': {'full_name': item['repository']}}
            job_ids = {proof['job_id'] for proof in self.contracts['upgrade'].values()
                       if proof['run_id'] == item['run_id']} or {item['run_id'] * 10}
            jobs = [{'id': ident, 'run_id': item['run_id'], 'head_sha': item['head_sha'],
                     'status': 'completed', 'conclusion': 'success'} for ident in sorted(job_ids)]
            receipts.append({'expected': item, 'run': run, 'jobs': jobs})
        self.files['owning-ci.json'] = encode({'schema': 1, 'receipts': receipts})
        for mode, item in self.contracts['upgrade'].items():
            raw = ('original upgrade proof ' + mode).encode()
            self.files['upgrade/' + mode + '.zip'] = raw
            item['sha256'] = recovery.digest(raw)
        self.files['upgrade/receipt.json'] = encode({
            'schema': 1, 'status': 'owning-upgrade-proofs-verified', 'baseline_runtime': recovery.BASELINE,
            'decoder_runtime': recovery.RUNTIME, 'upgrade_order': recovery.UPGRADE_ORDER,
            'proofs': self.contracts['upgrade']})

    def put_qualification(self, lane, qualification):
        package, retained = 'native/packages/native-' + lane + '/', 'native/receipts/' + lane + '/'
        self.files[package + 'qualification.json'] = self.files[retained + 'qualification.json'] = encode(qualification)
        item = self.contracts['native'][lane]
        descriptor = {key: item[key] for key in ('source_revision', 'runtime_revision', 'runtime_version')}
        descriptor.update(artifact=item['artifact'],
                          firmware={'path': 'firmware.bin', **record(self.files[package + 'firmware.bin'])},
                          qualification={'path': 'qualification.json', **record(self.files[package + 'qualification.json'])})
        self.files[package + 'native.json'] = encode(descriptor)

    def write_archive(self, extra=()):
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', UserWarning)
            with zipfile.ZipFile(self.archive, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
                for name, raw in self.files.items():
                    archive.writestr(name, raw)
                for info, raw in extra:
                    archive.writestr(info, raw)
        self.lock = json.loads(recovery.DEFAULT_LOCK.read_bytes())
        selected = self.lock['families'][self.family]
        selected['artifact'].update(bytes=self.archive.stat().st_size, sha256=recovery.file_digest(self.archive))
        with zipfile.ZipFile(self.archive) as archive:
            infos = archive.infolist()
            selected['content'] = {'members': len(infos), 'expanded_bytes': sum(info.file_size for info in infos),
                                   'files': {info.filename: record(archive.read(info)) for info in infos if not info.is_dir()}}
        expected = selected['artifact']
        self.metadata = {'id': expected['id'], 'name': expected['name'], 'expired': False,
                         'size_in_bytes': expected['bytes'], 'digest': 'sha256:' + expected['sha256'],
                         'url': expected['artifact_url'],
                         'workflow_run': {'id': expected['run_id'], 'repository_id': expected['repository_id'],
                                          'head_repository_id': expected['repository_id'],
                                          'head_sha': expected['head_sha'], 'head_branch': expected['head_branch']}}
        self.run = {'id': expected['run_id'], 'workflow_id': expected['workflow_id'], 'path': expected['workflow_path'],
                    'head_sha': expected['head_sha'], 'head_branch': expected['head_branch'],
                    'status': 'completed', 'conclusion': 'success', 'repository': {'full_name': expected['repository']}}

    def restore(self):
        return recovery.recover(self.family, self.archive, self.output, self.lock, self.metadata, self.run,
                                contracts=self.contracts)

    def refused(self, message):
        with self.assertRaisesRegex(ValueError, message):
            self.restore()
        self.assertFalse(self.output.exists())

    def assert_preserved(self, receipt):
        expected = {('historical-owning-ci.json' if name == 'owning-ci.json' else name): raw
                    for name, raw in self.files.items()}
        actual = {path.relative_to(self.output).as_posix(): path.read_bytes()
                  for path in self.output.rglob('*') if path.is_file()}
        self.assertEqual(actual, expected)
        self.assertEqual(receipt['files_restored'], len(self.files))
        for key in ('current_source_qualified', 'current_owning_ci_verified', 'resident_ui_verified',
                    'native_dependency_closure_verified', 'target_execution'):
            self.assertIs(receipt[key], False)

    def test_x4_all_provider_manifest_and_source_bytes_preserved(self):
        self.assert_preserved(self.restore())
        self.verifier.assert_not_called()

    def test_native_all_bytes_preserved_and_historical_ci_separated(self):
        self.use_family('native')
        receipt = self.restore()
        self.assert_preserved(receipt)
        self.assertFalse((self.output / 'owning-ci.json').exists())
        self.assertEqual(receipt['historical_owning_ci']['sha256'], recovery.digest(self.files['owning-ci.json']))
        self.verifier.assert_has_calls([call(self.files['upgrade/' + mode + '.zip']) for mode in ('normal', 'sanitized')])

    def test_exact_artifact_family_expiration_and_successful_source_bound(self):
        for key, value in (('id', 15304716228), ('expired', True), ('digest', 'sha256:' + '0' * 64)):
            with self.subTest(key=key):
                self.write_archive()
                self.metadata[key] = value
                self.refused('artifact metadata differs')
        self.write_archive()
        self.run['head_sha'] = '0' * 40
        self.refused('not successful at the pinned source')

    def test_archive_and_individual_member_pins_are_both_enforced(self):
        self.archive.write_bytes(self.archive.read_bytes() + b'trailing changed bytes')
        self.refused('archive bytes differ')
        self.write_archive()
        original = copy.deepcopy(self.lock['families'][self.family]['content'])
        self.files['x4/source/runtime.tar.gz'] = b'replaced source'
        self.write_archive()
        self.lock['families'][self.family]['content'] = original
        self.refused('member inventory differs|payload bytes differ')

    def test_unsafe_zip_paths_are_refused_with_matching_outer_pin(self):
        for name in ('../outside', '/outside', 'C:/outside', 'x4\\escape', 'x4/./alias', 'x4//alias'):
            with self.subTest(name=name):
                self.write_archive([(name, b'unsafe')])
                self.refused('Unsafe ZIP path')

    def test_duplicate_collision_symlink_and_extra_files_are_refused(self):
        link = zipfile.ZipInfo('x4/link')
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        for info, message in (('x4/receipt.json', 'Duplicate ZIP path'), ('x4/source', 'file/directory collision'),
                              (link, 'Unsupported ZIP member'), ('unreviewed.bin', 'unexpected retained dependency')):
            with self.subTest(info=str(info)):
                self.write_archive([(info, b'other')])
                self.refused(message)

    def test_missing_source_or_native_receipt_cannot_be_replaced_by_new_pin(self):
        for family, name in (('x4-bridge', 'x4/source/reader.tar.gz'), ('native', 'native/receipts/x4/firmware.elf')):
            with self.subTest(family=family):
                self.use_family(family)
                del self.files[name]
                self.write_archive()
                self.refused('Incomplete or unexpected')

    def test_current_x4_lock_receipt_and_source_head_remain_authoritative(self):
        for name, value, error in (
            ('x4/artifact-lock.json', encode({**recovery.X4_LOCK, 'source': '0' * 40}), 'artifact lock differs'),
            ('x4/source/x4.head', b'wrong source', 'archived source differs')):
            with self.subTest(name=name):
                self.use_family('x4-bridge')
                self.files[name] = value
                self.write_archive()
                self.refused(error)
        self.use_family('x4-bridge')
        receipt = json.loads(self.files['x4/receipt.json'])
        receipt['source'] = '0' * 40
        self.files['x4/receipt.json'] = encode(receipt)
        self.write_archive()
        self.refused('source or qualification scope differs')

    def test_x4_receipt_binds_provider_and_manifest_bytes(self):
        for name, error in (('driver.elf', 'provider differs'), ('manifest.json', 'manifest differs')):
            with self.subTest(name=name):
                self.use_family('x4-bridge')
                self.files['x4/packages/x4-power/' + name] = b'changed payload'
                self.write_archive()
                self.refused(error)

    def test_x4_receipt_requires_both_modes_and_terminal_regressions(self):
        receipt = json.loads(self.files['x4/receipt.json'])
        receipt['runs'] = [row for row in receipt['runs'] if row['case'] != 'enter-take-nested-unknown']
        self.files['x4/receipt.json'] = encode(receipt)
        self.write_archive()
        self.refused('terminal custody regressions')

    def test_current_native_lock_and_descriptor_cannot_drift(self):
        self.use_family('native')
        self.contracts['native']['watch']['source_revision'] = '0' * 40
        self.refused('Current native artifact lock differs')
        self.use_family('native')
        descriptor = json.loads(self.files['native/packages/native-watch/native.json'])
        descriptor['firmware']['path'] = '../firmware.bin'
        self.files['native/packages/native-watch/native.json'] = encode(descriptor)
        self.write_archive()
        self.refused('native descriptor differs')

    def test_native_receipt_and_archived_source_identity_are_bound(self):
        self.use_family('native')
        self.files['native/receipts/watch/firmware.bin'] = b'other firmware'
        self.write_archive()
        self.refused('package/receipt bytes differ')
        self.use_family('native')
        sources = json.loads(self.files['native/receipts/watch/source-lock.json'])
        sources['sources']['runtime']['revision'] = '0' * 40
        self.files['native/receipts/watch/source-lock.json'] = encode(sources)
        self.write_archive()
        self.refused('native archived source differs')

    def test_native_qualification_scope_and_capacity_are_preserved(self):
        for key, value, error in (('hardware_tested', True, 'qualification scope differs'),
                                   ('linked_capacity', {}, 'capacity evidence differs')):
            with self.subTest(key=key):
                self.use_family('native')
                qualification = json.loads(self.files['native/packages/native-wave/qualification.json'])
                qualification[key] = value
                self.put_qualification('wave', qualification)
                self.write_archive()
                self.refused(error)

    def test_native_firmware_marker_checked_after_all_hashes_match(self):
        self.use_family('native')
        raw = b'firmware without Runtime identity'
        self.files['native/packages/native-x4/firmware.bin'] = self.files['native/receipts/x4/firmware.bin'] = raw
        qualification = json.loads(self.files['native/packages/native-x4/qualification.json'])
        qualification['artifacts']['firmware_bin'] = record(raw)
        self.put_qualification('x4', qualification)
        self.write_archive()
        self.refused('Runtime marker differs')

    def test_historical_ci_cannot_substitute_foreign_failed_or_unbound_jobs(self):
        for change in ('authority', 'repository', 'failure', 'job-run', 'job-head'):
            with self.subTest(change=change):
                self.use_family('native')
                historical = json.loads(self.files['owning-ci.json'])
                row = historical['receipts'][0]
                if change == 'authority':
                    row['expected']['head_sha'] = '0' * 40
                elif change == 'repository':
                    row['run']['repository']['full_name'] = 'other/repository'
                elif change == 'failure':
                    row['jobs'][0]['conclusion'] = 'failure'
                elif change == 'job-run':
                    row['jobs'][0]['run_id'] += 1
                else:
                    row['jobs'][0]['head_sha'] = '0' * 40
                self.files['owning-ci.json'] = encode(historical)
                self.write_archive()
                self.refused('Historical owning CI')

    def test_upgrade_current_pin_order_and_exact_job_are_enforced(self):
        self.use_family('native')
        self.files['upgrade/normal.zip'] = b'new proof substituted'
        self.write_archive()
        self.refused('upgrade archive bytes differ')
        self.use_family('native')
        receipt = json.loads(self.files['upgrade/receipt.json'])
        receipt['upgrade_order'].reverse()
        self.files['upgrade/receipt.json'] = encode(receipt)
        self.write_archive()
        self.refused('upgrade qualification differs')
        self.use_family('native')
        historical = json.loads(self.files['owning-ci.json'])
        for row in historical['receipts']:
            if row['run']['id'] == self.contracts['upgrade']['normal']['run_id']:
                row['jobs'] = [row['jobs'][0]]
        self.files['owning-ci.json'] = encode(historical)
        self.write_archive()
        self.refused('lacks exact historical owning job')

    def test_proof_verifier_failure_does_not_leave_output(self):
        self.use_family('native')
        self.verifier.side_effect = ValueError('Actual owning assertion missing')
        self.refused('Actual owning assertion missing')

    def test_existing_output_and_copy_failure_do_not_destroy_or_leave_partial_files(self):
        with patch.object(recovery.shutil, 'copyfileobj', side_effect=OSError('simulated copy failure')):
            with self.assertRaisesRegex(OSError, 'simulated copy failure'):
                self.restore()
        self.assertFalse(self.output.exists())
        self.assertFalse(list(self.root.glob('.restored-recovery-*')))
        self.output.mkdir()
        (self.output / 'keep').write_bytes(b'keep exact')
        with self.assertRaisesRegex(ValueError, 'Output already exists'):
            self.restore()
        self.assertEqual((self.output / 'keep').read_bytes(), b'keep exact')


if __name__ == '__main__':
    unittest.main()
