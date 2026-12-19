"""Recovery boundaries for the reviewed X4 symbol inputs, using synthetic bytes."""
import contextlib
import copy
import io
import json
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch
import warnings
from zipfile import ZipFile, ZipInfo

import recover_home_x4_originals as recovery


class OriginalRecovery(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.bundle = self.root / 'producer'
        self.output = self.root / 'recovered'
        direct = {'springboard', 'wifi_settings', 'daily_digest', 'obd_dashboard',
                  'obd_test', 'ota_update', 'app_store'}
        separate = {'ble_scanner', 'points_in_time', 'calculator', 'stopwatch',
                    'countdown', 'alarms', 'ble_touchpad', 'waterfall',
                    'usb_sd_transfer', 'timecard', 'ble_buttons', 'ebook_reader'}
        self.blobs, self.reviewed = {}, {}
        for name in sorted(direct | separate):
            original = b'\x7fELFsynthetic full producer output: ' + name.encode()
            selected = original if name in direct else b'selected compact image: ' + name.encode()
            member = 'originals/' + name + '.elf'
            self.blobs[member] = original
            self.reviewed[member] = {'bytes': len(original), 'sha256': recovery.digest(original),
                                     'selected_sha256': recovery.digest(selected)}
        self.write_source(self.bundle)

    def write_source(self, root):
        (root / 'originals').mkdir(parents=True)
        for name, data in self.blobs.items():
            (root / name).write_bytes(data)

    def mapping(self):
        return {row['selected_sha256']: {'path': name, 'sha256': row['sha256']}
                for name, row in self.reviewed.items()}

    def archive(self, *, changed=None, extra=(), omitted=()):
        members = {**self.blobs, 'symbol-evidence.json': json.dumps(self.mapping()).encode(),
                   'inputs.json': b'{"scope":"synthetic fixture"}', 'README.md': b'fixture'}
        members.update(changed or {})
        archive = self.root / 'originals.zip'
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', UserWarning)
            with ZipFile(archive, 'w') as source:
                for name, data in members.items():
                    if name not in omitted:
                        source.writestr(name, data)
                for name, data in extra:
                    source.writestr(name, data)
        pin = {'name': archive.name, 'bytes': archive.stat().st_size,
               'sha256': recovery.digest(archive.read_bytes())}
        return archive, pin

    def assert_no_output(self):
        self.assertFalse(self.output.exists())
        self.assertFalse(self.output.is_symlink())
        self.assertEqual(list(self.root.glob('.recovered-*')), [])

    def assert_recovered(self, receipt):
        self.assertEqual(receipt['original_count'], 19)
        self.assertEqual(receipt['originals'], self.reviewed)
        self.assertFalse(receipt['product_qualified'])
        self.assertFalse(receipt['hardware_tested'])
        self.assertEqual(receipt['unresolved_producers'], ['settings.elf', 'battery.elf'])
        self.assertEqual(json.loads((self.output / 'recovery.json').read_text()), receipt)
        actual_files = {path.relative_to(self.output).as_posix()
                        for path in self.output.rglob('*') if path.is_file()}
        self.assertEqual(actual_files, set(self.reviewed) | {'recovery.json'})
        for name, data in self.blobs.items():
            self.assertEqual((self.output / name).read_bytes(), data)

    def test_committed_catalog_and_custody_are_exactly_nineteen_originals(self):
        reviewed = recovery.reviewed_files()
        self.assertEqual(len(reviewed), 19)
        self.assertEqual(sum(row['sha256'] == row['selected_sha256']
                             for row in reviewed.values()), 7)
        self.assertTrue(all(type(row['bytes']) is int and row['bytes'] > 0
                            for row in reviewed.values()))
        self.assertFalse({'originals/settings.elf', 'originals/battery.elf'} & set(reviewed))

    def test_custody_join_rejects_reusing_one_original_for_two_reviewed_images(self):
        mapping = copy.deepcopy(recovery.x4_evidence())
        separate = [selected for selected, row in mapping.items() if selected != row['sha256']]
        mapping[separate[0]]['sha256'] = mapping[separate[1]]['sha256']
        with patch.object(recovery, 'x4_evidence', return_value=mapping):
            with self.assertRaisesRegex(ValueError, 'custody.*reviewed|reviewed.*custody'):
                recovery.reviewed_files()

    def test_directory_recovers_all_reviewed_bytes_with_no_product_claim(self):
        receipt = recovery.recover_directory(self.bundle, self.output, self.reviewed)
        self.assertEqual(receipt['source'], {'kind': 'owning-source-output'})
        self.assert_recovered(receipt)

    def test_archive_recovers_only_reviewed_elf_members_and_receipt(self):
        archive, pin = self.archive()
        receipt = recovery.recover_archive(archive, self.output, self.reviewed, pin)
        self.assertEqual(receipt['source'], {'kind': 'retained-archive', **pin})
        self.assert_recovered(receipt)

    def test_directory_missing_or_extra_original_is_not_a_complete_bundle(self):
        path = self.bundle / 'originals/ble_scanner.elf'
        data = path.read_bytes()
        path.unlink()
        with self.assertRaisesRegex(ValueError, 'Missing or unexpected'):
            recovery.recover_directory(self.bundle, self.output, self.reviewed)
        self.assert_no_output()
        path.write_bytes(data)
        (self.bundle / 'originals/settings.elf').write_bytes(b'unreviewed producer')
        with self.assertRaisesRegex(ValueError, 'Missing or unexpected'):
            recovery.recover_directory(self.bundle, self.output, self.reviewed)
        self.assert_no_output()

    def test_directory_refuses_resized_and_same_size_corrupt_originals(self):
        path = self.bundle / 'originals/ble_scanner.elf'
        data = path.read_bytes()
        for altered in (data + b'!', b'!' + data[1:]):
            with self.subTest(bytes=len(altered)):
                path.write_bytes(altered)
                with self.assertRaisesRegex(ValueError, 'original (size|bytes) differs|original bytes differ'):
                    recovery.recover_directory(self.bundle, self.output, self.reviewed)
                self.assert_no_output()

    def test_directory_refuses_symlinked_bundle_originals_and_files(self):
        for location in ('bundle', 'originals', 'file'):
            with self.subTest(location=location):
                base = self.root / location
                base.mkdir()
                bundle = base / 'bundle'
                self.write_source(bundle)
                target = (bundle if location == 'bundle' else bundle / 'originals'
                          if location == 'originals' else bundle / 'originals/ble_scanner.elf')
                retained = base / 'retained'
                target.rename(retained)
                target.symlink_to(retained, target_is_directory=retained.is_dir())
                with self.assertRaisesRegex(ValueError, 'symlinked|regular ELF files'):
                    recovery.recover_directory(bundle, self.output, self.reviewed)
                self.assert_no_output()

    def test_directory_rejects_nested_directory_instead_of_original(self):
        path = self.bundle / 'originals/ble_scanner.elf'
        path.unlink()
        path.mkdir()
        with self.assertRaisesRegex(ValueError, 'regular ELF files'):
            recovery.recover_directory(self.bundle, self.output, self.reviewed)
        self.assert_no_output()

    def test_archive_requires_both_pinned_size_and_digest(self):
        archive, pin = self.archive()
        for altered, error in (({**pin, 'bytes': pin['bytes'] + 1}, 'length'),
                               ({**pin, 'sha256': '0' * 64}, 'digest')):
            with self.subTest(field=error):
                with self.assertRaisesRegex(ValueError, 'archive ' + error + ' differs'):
                    recovery.recover_archive(archive, self.output, self.reviewed, altered)
                self.assert_no_output()

    def test_archive_refuses_a_symlink_source(self):
        archive, pin = self.archive()
        link = self.root / 'linked.zip'
        link.symlink_to(archive)
        with self.assertRaisesRegex(ValueError, 'Regular original archive required'):
            recovery.recover_archive(link, self.output, self.reviewed, pin)
        self.assert_no_output()

    def test_archive_rejects_missing_extra_and_duplicate_members(self):
        member = 'originals/ble_scanner.elf'
        variants = ({'omitted': [member]}, {'extra': [('originals/settings.elf', b'extra')]},
                    {'extra': [(member, self.blobs[member])]}, {'omitted': ['inputs.json']})
        for variant in variants:
            with self.subTest(variant=variant):
                archive, pin = self.archive(**variant)
                with self.assertRaisesRegex(ValueError, 'Missing, duplicate or unexpected'):
                    recovery.recover_archive(archive, self.output, self.reviewed, pin)
                self.assert_no_output()

    def test_archive_rejects_path_traversal_and_absolute_members(self):
        for name in ('../escape.elf', '/outside.elf', 'originals/../escape.elf',
                     'originals\\escape.elf', 'originals//ble_scanner.elf'):
            with self.subTest(name=name):
                archive, pin = self.archive(extra=[(name, b'not reviewed')])
                with self.assertRaisesRegex(ValueError, 'unexpected original archive member'):
                    recovery.recover_archive(archive, self.output, self.reviewed, pin)
                self.assert_no_output()
                self.assertFalse((self.root / 'escape.elf').exists())

    def test_archive_rejects_nonregular_members_even_with_matching_payload_hash(self):
        member = 'originals/ble_scanner.elf'
        for kind in (stat.S_IFLNK, stat.S_IFDIR, stat.S_IFIFO, stat.S_IFSOCK):
            with self.subTest(kind=kind):
                info = ZipInfo(member)
                info.create_system = 3
                info.external_attr = (kind | 0o644) << 16
                archive, pin = self.archive(omitted=[member], extra=[(info, self.blobs[member])])
                with self.assertRaisesRegex(ValueError, 'Nonregular original archive member'):
                    recovery.recover_archive(archive, self.output, self.reviewed, pin)
                self.assert_no_output()

    def test_archive_rejects_member_size_and_hash_mismatches_after_archive_pin_passes(self):
        member = 'originals/ble_scanner.elf'
        data = self.blobs[member]
        for altered, error in ((data + b'!', 'Resized'), (b'!' + data[1:], 'original bytes differ')):
            with self.subTest(error=error):
                archive, pin = self.archive(changed={member: altered})
                with self.assertRaisesRegex(ValueError, error):
                    recovery.recover_archive(archive, self.output, self.reviewed, pin)
                self.assert_no_output()

    def test_archive_map_cannot_change_selected_identity_original_hash_or_path(self):
        selected = next(iter(self.mapping()))
        for mutation in ('selected', 'hash', 'path', 'missing', 'extra'):
            with self.subTest(mutation=mutation):
                mapping = self.mapping()
                if mutation == 'selected':
                    mapping['0' * 64] = mapping.pop(selected)
                elif mutation == 'hash':
                    mapping[selected]['sha256'] = '0' * 64
                elif mutation == 'path':
                    mapping[selected]['path'] = 'originals/settings.elf'
                elif mutation == 'missing':
                    del mapping[selected]
                elif mutation == 'extra':
                    mapping['0' * 64] = {'path': 'originals/settings.elf', 'sha256': '0' * 64}
                archive, pin = self.archive(changed={'symbol-evidence.json': json.dumps(mapping).encode()})
                with self.assertRaisesRegex(ValueError, 'Archived original map differs'):
                    recovery.recover_archive(archive, self.output, self.reviewed, pin)
                self.assert_no_output()

    def test_reviewed_path_must_remain_a_canonical_originals_elf_path(self):
        for name in ('../escape.elf', '/originals/escape.elf', 'originals/../escape.elf',
                     './originals/escape.elf', 'originals//escape.elf', 'originals/escape.txt',
                     'originals\\escape.elf'):
            with self.subTest(name=name):
                data = b'fixture'
                reviewed = {name: {'bytes': len(data), 'sha256': recovery.digest(data),
                                   'selected_sha256': recovery.digest(b'selected')}}
                with self.assertRaisesRegex(ValueError, 'Unsafe reviewed original path'):
                    recovery.write_bundle(self.output, {name: data}, reviewed, {'kind': 'fixture'})
                self.assert_no_output()
                self.assertFalse((self.root / 'escape.elf').exists())

    def test_existing_output_files_directories_and_symlinks_are_never_overwritten(self):
        for kind in ('file', 'directory', 'symlink'):
            with self.subTest(kind=kind):
                output = self.root / ('occupied-' + kind)
                if kind == 'file':
                    output.write_bytes(b'keep this file')
                elif kind == 'directory':
                    output.mkdir()
                    (output / 'keep').write_bytes(b'keep this directory')
                else:
                    output.symlink_to(self.root / 'missing-target')
                with self.assertRaisesRegex(ValueError, 'Fresh recovery output required'):
                    recovery.recover_directory(self.bundle, output, self.reviewed)
                if kind == 'file':
                    self.assertEqual(output.read_bytes(), b'keep this file')
                elif kind == 'directory':
                    self.assertEqual(list(output.iterdir()), [output / 'keep'])
                else:
                    self.assertTrue(output.is_symlink())

    def test_write_failure_leaves_no_partial_bundle_or_temporary_directory(self):
        write_bytes = Path.write_bytes

        def failing_write(path, data):
            if path.name == 'ble_scanner.elf' and '.recovered-' in str(path):
                raise OSError('modeled storage failure')
            return write_bytes(path, data)

        with patch.object(Path, 'write_bytes', failing_write):
            with self.assertRaisesRegex(OSError, 'modeled storage failure'):
                recovery.recover_directory(self.bundle, self.output, self.reviewed)
        self.assert_no_output()

    def test_cli_requires_exactly_one_recovery_source(self):
        for flags in ([], ['--bundle', str(self.bundle), '--archive', 'unused.zip']):
            with self.subTest(flags=flags), contextlib.redirect_stderr(io.StringIO()), \
                 patch.object(recovery, 'recover_directory') as directory, \
                 patch.object(recovery, 'recover_archive') as archive:
                with self.assertRaises(SystemExit) as error:
                    recovery.main(['--output', str(self.output), *flags])
                self.assertEqual(error.exception.code, 2)
                directory.assert_not_called()
                archive.assert_not_called()
                self.assert_no_output()

    def test_cli_directory_outputs_the_actual_recovery_receipt(self):
        output = io.StringIO()
        with patch.object(recovery, 'reviewed_files', return_value=self.reviewed), \
             contextlib.redirect_stdout(output):
            recovery.main(['--bundle', str(self.bundle), '--output', str(self.output)])
        self.assert_recovered(json.loads(output.getvalue()))

    def test_cli_archive_outputs_the_actual_recovery_receipt(self):
        archive, pin = self.archive()
        output = io.StringIO()
        with patch.object(recovery, 'reviewed_files', return_value=self.reviewed), \
             patch.object(recovery, 'HISTORICAL_ARCHIVE', pin), contextlib.redirect_stdout(output):
            recovery.main(['--archive', str(archive), '--output', str(self.output)])
        self.assert_recovered(json.loads(output.getvalue()))


if __name__ == '__main__':
    unittest.main()
