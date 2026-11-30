import os
from pathlib import Path
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
from tools.packages import integration as builder


class IntegrationSourceTests(unittest.TestCase):
    def test_archive_is_reproducible_and_keeps_source_content(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'packages/integration').mkdir(parents=True)
            (root / 'desktop/usr/share').mkdir(parents=True)
            (root / 'packages/integration/PKGBUILD').write_text('pkgname=example\n')
            (root / 'packages/packages.target').write_text('base\nniri\n')
            (root / 'packages/omarchy-pin.json').write_text('[]\n')
            (root / 'packages/dux-apps-recipes.json').write_text('[]\n')
            (root / 'archiso').mkdir(parents=True, exist_ok=True)
            (root / 'archiso/packages.live').write_text('# fixture live list\n')
            asset = root / 'desktop/usr/share/default.kdl'
            asset.write_text('binds { Mod+Return { spawn "xdg-terminal-exec"; } }\n')
            one = root / 'one'
            two = root / 'two'
            one.mkdir()
            two.mkdir()
            first = builder.prepare_source(root, one, 1234)
            os.utime(asset, (9000, 9000))
            asset.chmod(0o755)
            second = builder.prepare_source(root, two, 1234)
            self.assertEqual(first.read_bytes(), second.read_bytes())
            with tarfile.open(first) as archive:
                self.assertEqual(archive.extractfile('desktop/usr/share/default.kdl').read(), asset.read_bytes())
                self.assertEqual(archive.extractfile('packages/packages.target').read(), b'base\nniri\n')
                self.assertEqual(archive.extractfile('packages/omarchy-pin.json').read(), b'[]\n')
                self.assertEqual(archive.extractfile('packages/dux-apps-recipes.json').read(), b'[]\n')
                self.assertEqual(archive.extractfile('archiso/packages.live').read(), b'# fixture live list\n')
                self.assertTrue(all(entry.uid == entry.gid == 0 and entry.mtime == 1234 for entry in archive))

    def test_archive_leaves_out_python_caches(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'packages/integration').mkdir(parents=True)
            (root / 'packages/integration/PKGBUILD').write_text('pkgname=example\n')
            (root / 'packages/packages.target').write_text('base\n')
            (root / 'packages/omarchy-pin.json').write_text('[]\n')
            (root / 'packages/dux-apps-recipes.json').write_text('[]\n')
            helper = root / 'desktop/usr/lib/arch-niri-dux/helper'
            (helper.parent / '__pycache__').mkdir(parents=True)
            helper.write_text('#!/usr/bin/env python3\n')
            (helper.parent / '__pycache__/helper.cpython-314.pyc').write_bytes(b'stale')
            (root / 'work').mkdir()
            with tarfile.open(builder.prepare_source(root, root / 'work', 1234)) as archive:
                names = {name for name in archive.getnames() if name.startswith('desktop/')}
            self.assertEqual(names, {'desktop/usr/lib/arch-niri-dux/helper'})

    def test_archive_refuses_linked_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'packages').mkdir()
            (root / 'packages/packages.target').write_text('base\n')
            (root / 'desktop').mkdir()
            (root / 'desktop/escape').symlink_to('/etc/passwd')
            with self.assertRaisesRegex(ValueError, 'source symlink'):
                builder.prepare_source(root, root, 1234)


if __name__ == '__main__':
    unittest.main()
