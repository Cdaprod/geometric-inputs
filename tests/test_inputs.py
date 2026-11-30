import hashlib
from pathlib import Path
import tempfile
import unittest
from tooling.inputs import discover, InputError


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.base = self.root / 'inputs'
        self.base.mkdir()

    def test_image_only(self):
        folder = self.base / 'CABLEGUIDE'
        folder.mkdir()
        (folder / 'IMG_001.jpeg').write_bytes(b'fixture')
        [item] = discover(self.root)
        self.assertEqual(item['input'], 'CABLEGUIDE')
        self.assertEqual(item['inputs'][0]['sha256'], hashlib.sha256(b'fixture').hexdigest())
        self.assertEqual(item['outputs'], [])
        self.assertFalse((folder / 'output').exists())

    def test_arbitrary_length(self):
        for name in ('A', 'QUICKRELEASECABLESUPPORT'):
            (self.base / name).mkdir()
        self.assertEqual(len(discover(self.root)), 2)

    def test_invalid_names(self):
        for name in ('cable', 'CABLE_GUIDE', 'CABLE-GUIDE', 'CABLE2', 'CABLE GUIDE'):
            folder = self.base / name
            folder.mkdir()
            with self.assertRaises(InputError):
                discover(self.root)
            folder.rmdir()

    def test_output_and_inputs(self):
        folder = self.base / 'CLIP'
        (folder / 'output').mkdir(parents=True)
        (folder / 'notes.md').write_text('idea')
        (folder / 'output' / 'profile.dxf').write_bytes(b'fixture')
        [item] = discover(self.root)
        self.assertEqual([x['path'] for x in item['inputs']], ['notes.md'])
        self.assertEqual([x['path'] for x in item['outputs']], ['output/profile.dxf'])

    def test_output_file_rejected(self):
        folder = self.base / 'CLIP'
        folder.mkdir()
        (folder / 'output').write_text('not a directory')
        with self.assertRaises(InputError):
            discover(self.root)

    def test_symlink_rejected(self):
        folder = self.base / 'CLIP'
        folder.mkdir()
        (folder / 'ref.jpg').symlink_to(self.root / 'missing')
        with self.assertRaises(InputError):
            discover(self.root)

    def test_repeatable_inventory(self):
        folder = self.base / 'CLIP'
        folder.mkdir()
        (folder / 'ref.png').write_bytes(b'fixture')
        self.assertEqual(discover(self.root), discover(self.root))


if __name__ == '__main__':
    unittest.main()
