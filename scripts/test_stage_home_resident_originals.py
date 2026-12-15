import hashlib
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile
from stage_home_resident_originals import stage, bind_x4, x4_evidence


def digest(data):
    return hashlib.sha256(data).hexdigest()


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


if __name__ == '__main__':
    unittest.main()
