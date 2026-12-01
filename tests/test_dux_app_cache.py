"""Cached packages must match their build inputs and survive artifact validation."""

import copy
import hashlib
import http.server
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from tools.packages import dux_apps as apps
from tools.digest import digest
from tests.build_test import LocalServer


class AppCacheTests(unittest.TestCase):
    def test_each_build_input_invalidates_the_key(self):
        recipe = dict(
            name='sample',
            source_date_epoch=1,
            files={'PKGBUILD': 'recipe-hash', '.SRCINFO': 'metadata-and-source-hashes'},
        )
        provenance = dict(packages='makepkg 1', configs={'config': 'hash'}, driver='builder-hash')
        original = apps.cache_key(recipe, provenance)
        for changed in (
            dict(source_date_epoch=2),
            dict(files=recipe['files'] | {'PKGBUILD': 'new'}),
            dict(files=recipe['files'] | {'.SRCINFO': 'new-source-hashes'}),
        ):
            self.assertNotEqual(original, apps.cache_key(recipe | changed, provenance))
        for field in provenance:
            changed = copy.deepcopy(provenance)
            changed[field] = 'changed'
            self.assertNotEqual(original, apps.cache_key(recipe, changed))
        self.assertNotEqual(original, apps.cache_key(recipe, provenance | {'architecture': 'aarch64'}))

    def test_restore_rejects_damage_and_wrong_package_identity(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            entry = root / 'cache'
            entry.mkdir()
            source = root / 'recipe'
            source.mkdir()
            (source / '.SRCINFO').write_text('\tpkgver = 1\n\tpkgrel = 1\n')
            output = root / 'sample-1-1-x86_64.pkg.tar.zst'
            archive = entry / output.name
            recipe = dict(name='sample')
            for name in ('sample', 'impostor'):
                (source / '.PKGINFO').write_text(f'pkgname = {name}\npkgver = 1-1\narch = x86_64\n')
                subprocess.run(['bsdtar', '--zstd', '-cf', str(archive), '-C', str(source), '.PKGINFO'], check=True)
                (entry / 'sha256').write_text(digest(archive))
                self.assertEqual(apps.restore_cache(entry, output, recipe, source), name == 'sample')
                if name == 'sample':
                    self.assertEqual(digest(output), digest(archive))
                    archive.write_bytes(b'damaged archive')
                    self.assertFalse(apps.restore_cache(entry, output, recipe, source))
            archive.unlink()
            self.assertFalse(apps.restore_cache(entry, output, recipe, source))


class SourceCacheTests(unittest.TestCase):
    """Builds take recipe downloads from the shared cache and survive GitHub's HTTP 618."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.body = b'upstream release asset'
        # Each GET pops a status; an empty list means the asset is served.
        self.refusals = []
        self.requests = []
        test = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                test.requests.append(self.path)
                status = test.refusals.pop(0) if test.refusals else 200
                body = test.body if status == 200 else b'jwt:expired'
                self.send_response(status)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = LocalServer(Handler)
        url = server.__enter__()
        self.addCleanup(server.__exit__)
        self.root = self.directory / 'root'
        recipe = self.root / 'packages/dux-apps/sample'
        recipe.mkdir(parents=True)
        checksum = hashlib.sha256(self.body).hexdigest()
        (recipe / 'PKGBUILD').write_text('pkgname=sample\n')
        (recipe / '.SRCINFO').write_text(
            '\tpkgver = 1\n\tpkgrel = 1\n'
            f'\tsource = asset-1.gz::{url}\n\tsource = local.conf\n'
            f'\tsha256sums = {checksum}\n\tsha256sums = {"0" * 64}\n'
            f'\tsource_aarch64 = other-arch.gz::{url}/arm\n\tsha256sums_aarch64 = {"1" * 64}\n'
        )
        files = {name: digest(recipe / name) for name in ('PKGBUILD', '.SRCINFO')}
        (self.root / 'packages/dux-apps-recipes.json').write_text(
            json.dumps([dict(name='sample', source_date_epoch=1, files=files)])
        )
        self.downloads = self.directory / 'downloads'

    def fetch(self, name):
        destination = self.directory / name
        apps.fetch_sources(self.root, self.downloads, destination)
        return sorted(path.name for path in (destination / 'sample').iterdir()), destination / 'sample/asset-1.gz'

    def test_warm_cache_needs_no_network_and_damage_is_fetched_again(self):
        names, asset = self.fetch('first')
        self.assertEqual(names, ['asset-1.gz'])
        self.assertEqual(asset.read_bytes(), self.body)
        self.assertEqual(len(self.requests), 1)
        self.refusals = [618] * 10
        _, asset = self.fetch('warm')
        self.assertEqual(asset.read_bytes(), self.body)
        self.assertEqual(len(self.requests), 1)
        self.refusals = []
        for cached in self.downloads.iterdir():
            cached.write_bytes(b'damaged')
        _, asset = self.fetch('repaired')
        self.assertEqual(asset.read_bytes(), self.body)
        self.assertEqual(len(self.requests), 2)

    def test_refused_redirect_is_retried(self):
        self.refusals = [618]
        _, asset = self.fetch('retried')
        self.assertEqual(asset.read_bytes(), self.body)
        self.assertEqual(len(self.requests), 2)


if __name__ == '__main__':
    unittest.main()
