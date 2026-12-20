import hashlib
import io
import json
import re
import shlex
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile
import stage_home_resident_originals as originals
from stage_home_resident_originals import stage, bind_x4, x4_evidence


def digest(data):
    return hashlib.sha256(data).hexdigest()


def x4_fixture(root):
    """Model the reviewed 7 direct links and 12 distinct producer outputs."""
    direct = {'springboard', 'wifi_settings', 'daily_digest', 'obd_dashboard',
              'obd_test', 'ota_update', 'app_store'}
    compacted = {'ble_scanner', 'points_in_time', 'calculator', 'stopwatch',
                 'countdown', 'alarms', 'ble_touchpad', 'waterfall',
                 'usb_sd_transfer', 'timecard', 'ble_buttons', 'ebook_reader'}
    bundle = root / 'bundle'
    (bundle / 'originals').mkdir(parents=True)
    images, reviewed, full = {}, {}, {}
    for name in sorted(direct | compacted):
        producer = ('producer output: ' + name).encode()
        image = producer if name in direct else ('selected image: ' + name).encode()
        filename = name + '.elf'
        identity = digest(image)
        images[identity] = image
        reviewed[identity] = {'path': 'originals/' + filename, 'sha256': digest(producer)}
        full[filename] = producer
        (bundle / 'originals' / filename).write_bytes(producer)
    return bundle, images, reviewed, full


class ResidentOriginals(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.archive = self.root / 'fixture.zip'
        self.members = {'target/file_browser.elf': b'compact',
                        'target/file_browser.full.elf': b'original',
                        'target/link-receipt.json': b'proof'}
        with ZipFile(self.archive, 'w') as source:
            for name, data in self.members.items():
                source.writestr(name, data)
        self.receipt = {'archive_bytes': self.archive.stat().st_size,
                        'archive_sha256': digest(self.archive.read_bytes()),
                        'members': {k: {'bytes': len(v), 'sha256': digest(v)}
                                    for k, v in self.members.items()}}
        self.evidence = {digest(data): {'path': 'resident-originals/' + filename,
                                       'sha256': digest(original)}
                         for data, original, filename in [
                             (b'compact', b'original', 'file_browser.full.elf'),
                             (b'contexts', b'contexts', 'contexts.link.elf'),
                             (b'lists', b'lists', 'lists.owner-full.elf')]}

    def stage(self, contexts=b'contexts', lists=b'lists'):
        return stage(self.archive, contexts, lists, self.root, self.receipt, self.evidence)

    def test_reviewed_direct_links_only(self):
        pins = x4_evidence()
        self.assertEqual(len(pins), 19)
        self.assertEqual(sum(image == entry['sha256'] for image, entry in pins.items()), 7)
        self.stage()
        reviewed = {digest(b'full'): {'path':'originals/one.elf', 'sha256':digest(b'full')},
                    digest(b'small'): {'path':'originals/two.elf', 'sha256':digest(b'other')}}
        images = {digest(x):x for x in (b'full', b'small')}
        bound, pending = bind_x4(images, self.root, reviewed)
        self.assertEqual(set(bound), {digest(b'full')})
        self.assertEqual(pending, ['two.elf'])
        self.assertEqual((self.root / bound[digest(b'full')]['path']).read_bytes(), b'full')

    def test_supplied_original_needs_exact_hash(self):
        self.stage()
        folder = self.root / 'originals'
        folder.mkdir()
        pin = {digest(b'compact'): {'path':'originals/test.elf', 'sha256':digest(b'full')}}
        images = {digest(b'compact'):b'compact'}
        (folder/'test.elf').write_bytes(b'compact')
        with self.assertRaisesRegex(ValueError, 'digest differs'):
            bind_x4(images, self.root, pin, self.root)
        (folder/'test.elf').write_bytes(b'full')
        bound, pending = bind_x4(images, self.root, pin, self.root)
        self.assertFalse(pending)
        self.assertEqual((self.root / bound[digest(b'compact')]['path']).read_bytes(), b'full')

    def test_full_original_and_fresh_directory(self):
        self.stage()
        self.assertEqual((self.root/'resident-originals/file_browser.full.elf').read_bytes(), b'original')
        with self.assertRaises(FileExistsError):
            self.stage()

    def test_unrelated_or_renamed_inputs_do_not_stage(self):
        for kwargs in ({'contexts': b'changed'}, {'lists': b'changed'}):
            with self.assertRaises(ValueError):
                self.stage(**kwargs)
        self.evidence[digest(b'compact')]['path'] = '../escape'
        with self.assertRaises(ValueError):
            self.stage()
        self.assertFalse((self.root/'resident-originals').exists())

    def test_full_image_cannot_replace_compacted_identity(self):
        self.evidence[digest(b'original')] = self.evidence.pop(digest(b'compact'))
        with self.assertRaises(ValueError):
            self.stage()

    def test_archive_and_member_digest_are_both_required(self):
        self.receipt['members']['target/link-receipt.json']['sha256'] = '0'*64
        with self.assertRaisesRegex(ValueError, 'Files member'):
            self.stage()
        self.receipt['archive_sha256'] = '0'*64
        with self.assertRaisesRegex(ValueError, 'archive digest'):
            self.stage()

    def test_all_nineteen_reviewed_inputs_stage_with_strict_completion(self):
        self.stage()
        bundle, images, reviewed, full = x4_fixture(self.root)
        before = dict(images)
        bound, pending = bind_x4(images, self.root, reviewed, bundle, require_complete=True)
        self.assertFalse(pending)
        self.assertEqual(len(bound), 19)
        self.assertEqual(set(bound), set(images))
        self.assertEqual(images, before, 'Staging must not replace selected product images')
        self.assertEqual({entry.name for entry in (self.root / 'resident-originals/x4').iterdir()},
                         set(full))
        for image, record in bound.items():
            self.assertEqual(record['sha256'], reviewed[image]['sha256'])
            self.assertEqual((self.root / record['path']).read_bytes(),
                             full[Path(record['path']).name])
        self.assertFalse({'settings.elf', 'battery.elf'} & set(full))

    def test_strict_completion_rejects_missing_bundle_before_staging(self):
        self.stage()
        _, images, reviewed, _ = x4_fixture(self.root)
        with self.assertRaisesRegex(ValueError, 'ble_scanner.elf'):
            bind_x4(images, self.root, reviewed, require_complete=True)
        self.assertFalse((self.root / 'resident-originals/x4').exists())

    def test_strict_completion_rejects_partial_bundle_before_staging(self):
        self.stage()
        bundle, images, reviewed, _ = x4_fixture(self.root)
        (bundle / 'originals/ebook_reader.elf').unlink()
        with self.assertRaisesRegex(ValueError, 'ebook_reader.elf'):
            bind_x4(images, self.root, reviewed, bundle, require_complete=True)
        self.assertFalse((self.root / 'resident-originals/x4').exists())

    def test_strict_completion_rejects_corrupt_original_without_installed_fallback(self):
        self.stage()
        bundle, images, reviewed, _ = x4_fixture(self.root)
        selected = b'selected image: ble_scanner'
        (bundle / 'originals/ble_scanner.elf').write_bytes(selected)
        with self.assertRaisesRegex(ValueError, 'digest differs.*ble_scanner.elf'):
            bind_x4(images, self.root, reviewed, bundle, require_complete=True)
        self.assertFalse((self.root / 'resident-originals/x4').exists())

    def test_full_bundle_cannot_substitute_a_different_product_inventory(self):
        self.stage()
        bundle, images, reviewed, _ = x4_fixture(self.root)
        del images[digest(b'selected image: ble_scanner')]
        images[digest(b'new selected image')] = b'new selected image'
        with self.assertRaisesRegex(ValueError, 'differs from reviewed inventory.*ble_scanner.elf'):
            bind_x4(images, self.root, reviewed, bundle, require_complete=True)
        self.assertFalse((self.root / 'resident-originals/x4').exists())

    def test_missing_first_original_cannot_hide_duplicate_evidence_paths(self):
        self.stage()
        images = {digest(data): data for data in (b'first selected', b'second selected')}
        reviewed = {image: {'path': 'originals/duplicate.elf', 'sha256': digest(b'full')}
                    for image in images}
        with self.assertRaisesRegex(ValueError, 'duplicate X4 evidence path'):
            bind_x4(images, self.root, reviewed)
        self.assertFalse((self.root / 'resident-originals/x4').exists())

    def cli_fixture(self):
        pins = self.root / 'pins'
        pins.mkdir()
        (pins / 'files-retained-original-verification.json').write_text(json.dumps(self.receipt))
        (pins / 'original-symbols.json').write_text(json.dumps(self.evidence))
        (self.root / 'contexts').mkdir()
        (self.root / 'contexts/contexts.elf').write_bytes(b'contexts')
        lists = self.root / 'lists.elf'
        lists.write_bytes(b'lists')
        symbols = self.root / 'symbols.json'
        arguments = ['--archive', str(self.archive), '--lists', str(lists),
                     '--packages', str(self.root), '--cohort', str(self.root / 'cohort'),
                     '--symbols', str(symbols), '--require-complete-x4']
        return pins, symbols, arguments

    def test_cli_requires_explicit_bundle_for_hosted_completion(self):
        _, symbols, arguments = self.cli_fixture()
        with redirect_stderr(io.StringIO()), patch.object(originals, 'stage') as staged:
            with self.assertRaises(SystemExit) as error:
                originals.main(arguments)
        self.assertEqual(error.exception.code, 2)
        staged.assert_not_called()
        self.assertFalse(symbols.exists())

    def test_cli_publishes_complete_receipt_and_retains_unqualified_producers(self):
        pins, symbols, arguments = self.cli_fixture()
        bundle, images, reviewed, _ = x4_fixture(self.root)
        arguments.extend(['--x4-bundle', str(bundle)])
        output = io.StringIO()

        def bind_inventory(cohort, packages, selected, supplied_bundle=None, *, require_complete=False, settings=None, battery=None):
            self.assertIsNone(battery)
            self.assertIsNone(settings)
            self.assertEqual(cohort, self.root / 'cohort')
            self.assertEqual(supplied_bundle, bundle)
            self.assertTrue(require_complete)
            return bind_x4(images, packages, selected, supplied_bundle,
                           require_complete=require_complete)

        with patch.object(originals, 'PINS', pins), \
             patch.object(originals, 'x4_evidence', return_value=reviewed), \
             patch.object(originals, 'stage_x4', side_effect=bind_inventory), redirect_stdout(output):
            originals.main(arguments)
        receipt = json.loads(output.getvalue())
        self.assertEqual(receipt['x4_staged_count'], 19)
        self.assertEqual(receipt['x4_reviewed_but_not_staged'], [])
        self.assertEqual(receipt['x4_unresolved_producers'], ['settings.elf', 'battery.elf'])
        self.assertEqual(len(json.loads(symbols.read_text())), 22)
        self.assertEqual(json.loads(symbols.read_text()), receipt['symbol_evidence'])

    def test_cli_partial_bundle_never_publishes_symbol_receipt(self):
        pins, symbols, arguments = self.cli_fixture()
        bundle, images, reviewed, _ = x4_fixture(self.root)
        (bundle / 'originals/ble_scanner.elf').unlink()
        arguments.extend(['--x4-bundle', str(bundle)])

        def bind_inventory(cohort, packages, selected, supplied_bundle=None, *, require_complete=False, settings=None, battery=None):
            self.assertIsNone(battery)
            self.assertIsNone(settings)
            return bind_x4(images, packages, selected, supplied_bundle,
                           require_complete=require_complete)

        output = io.StringIO()
        with patch.object(originals, 'PINS', pins), \
             patch.object(originals, 'x4_evidence', return_value=reviewed), \
             patch.object(originals, 'stage_x4', side_effect=bind_inventory), redirect_stdout(output):
            with self.assertRaisesRegex(ValueError, 'ble_scanner.elf'):
                originals.main(arguments)
        self.assertFalse(symbols.exists())
        self.assertEqual(output.getvalue(), '')
        self.assertFalse((self.root / 'resident-originals/x4').exists())


class HostedStagingContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = (Path(__file__).resolve().parents[1] /
                  '.github/workflows/shared-home-complete.yml').read_text()
        cls.job = source.split('\n  product-assembly:\n', 1)[1].split(
            '\n  legacy-metadata-measurement:', 1)[0]
        cls.shell = re.sub(r'\\\s*\n\s*', ' ', cls.job)

    def command(self, name):
        matches = re.findall(r'^\s*python3 System/scripts/' + re.escape(name) + r' ([^\n]+)',
                             self.shell, re.MULTILINE)
        self.assertEqual(len(matches), 1, 'Exactly one hosted invocation is required for ' + name)
        return shlex.split(matches[0].split(' | ', 1)[0])

    def option(self, command, name):
        self.assertEqual(command.count(name), 1, 'Missing or duplicate hosted option ' + name)
        return command[command.index(name) + 1]

    def test_hosted_staging_consumes_the_recovered_bundle_in_strict_mode(self):
        staging = self.command('stage_home_resident_originals.py')
        self.assertIn('--require-complete-x4', staging)
        bundle = self.option(staging, '--x4-bundle')
        recovery = self.command('recover_home_x4_originals.py')
        self.assertEqual(bundle, self.option(recovery, '--output'))
        reconstruction = self.command('reconstruct_home_x4_originals.py')
        self.assertEqual(self.option(recovery, '--bundle'), self.option(reconstruction, '--output'))
        self.assertNotIn('--archive', recovery, 'Hosted recovery must use public owning source outputs')
        self.assertEqual(self.option(reconstruction, '--cohort'), self.option(staging, '--cohort'))
        self.assertLess(self.job.index('reconstruct_home_x4_originals.py'),
                        self.job.index('recover_home_x4_originals.py'))
        self.assertLess(self.job.index('recover_home_x4_originals.py'),
                        self.job.index('stage_home_resident_originals.py'))
        self.assertEqual(self.option(staging, '--cohort'), 'incoming/cohort/composed')

    def test_resident_and_admission_gates_follow_complete_staging(self):
        staging = self.command('stage_home_resident_originals.py')
        adoption = self.command('prepare_home_cohort_plan.py')
        self.assertIn('--resident-first-adoption', adoption)
        self.assertEqual(self.option(staging, '--symbols'), self.option(adoption, '--resident-symbols'))
        self.assertIn('--resident-qualification', adoption)
        sequence = ['stage_home_resident_originals.py', 'prepare_home_cohort_plan.py',
                    'assemble_shared_home_cohort.py', 'test_home_product_admission.py',
                    'build_home_delivery.py', 'publish_home_shared.py']
        positions = [self.job.index(name) for name in sequence]
        self.assertEqual(positions, sorted(positions))
        self.assertIn('for mode in normal sanitized;', self.job)
        self.assertIn('test_shared_home_power_graph.py', self.job)
        self.assertNotIn('continue-on-error:', self.job)
        self.assertNotIn('--publish', self.command('publish_home_shared.py'))

    def test_qualified_artifact_is_uploaded_only_after_success(self):
        upload = self.job.split('      - uses: actions/upload-artifact@v4\n')
        qualified = [step for step in upload[1:] if 'name: shared-home-qualified-products-' in step]
        self.assertEqual(len(qualified), 1)
        self.assertIn('if: ${{ success() }}', qualified[0])
        self.assertNotIn('if: always()', qualified[0])
        self.assertIn('if-no-files-found: error', qualified[0])
        needs = re.search(r'^    needs: \[([^\]]+)\]$', self.job, re.MULTILINE)
        self.assertIsNotNone(needs)
        self.assertTrue({'qualify', 'dependencies', 'published-dependencies', 'x4-bridge',
                         'native-dependencies', 'delivered-cohort', 'client-contracts',
                         'lists-source-reproduction'} <=
                        {value.strip() for value in needs.group(1).split(',')})


if __name__ == '__main__':
    unittest.main()
