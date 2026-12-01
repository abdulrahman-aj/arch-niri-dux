"""verify-fast upgrades an accepted fixture that lacks a newly added baseline package.

A real pacman resolves against a fake installed system and a signed fake
archive served over file://, so the test covers resolution, download and the
signature check together.
"""

from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tools.packages import inputs

DATE = '2026/11/29'


def gpg(home, *args):
    return subprocess.run(
        ['gpg', '--homedir', str(home), '--batch', '--pinentry-mode', 'loopback', '--passphrase', '', *args],
        check=True,
        capture_output=True,
    ).stdout


def package(directory, name, depends=()):
    with tempfile.TemporaryDirectory() as temporary:
        info = Path(temporary) / '.PKGINFO'
        info.write_text(
            f'pkgname = {name}\npkgver = 1-1\npkgdesc = Fixture\nbuilddate = 1\npackager = Fixture\n'
            'size = 0\narch = any\n' + ''.join(f'depend = {dependency}\n' for dependency in depends)
        )
        path = directory / f'{name}-1-1-any.pkg.tar.zst'
        subprocess.run(['bsdtar', '--zstd', '-cf', str(path), '-C', temporary, '.PKGINFO'], check=True)
    return path


class FetchAdditionsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keys = tempfile.TemporaryDirectory(prefix='dux-additions-keys-')
        cls.homes = {}
        for role in ('trusted', 'stranger'):
            home = Path(cls.keys.name) / role
            home.mkdir(mode=0o700)
            gpg(home, '--quick-gen-key', f'Disposable {role} packager', 'ed25519', 'sign', '1d')
            cls.homes[role] = home
        cls.keyring = Path(cls.keys.name) / 'trusted.gpg'
        cls.keyring.write_bytes(gpg(cls.homes['trusted'], '--export'))

    @classmethod
    def tearDownClass(cls):
        for home in cls.homes.values():
            subprocess.run(['gpgconf', '--homedir', str(home), '--kill', 'all'], check=True)
        cls.keys.cleanup()

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='dux-additions-')
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.root = self.base / 'checkout'
        (self.root / 'packages').mkdir(parents=True)
        (self.root / 'packages/archive-date').write_text(DATE + '\n')
        self.archive = self.base / 'archive'
        self.downloads = self.base / 'downloads'
        self.dest = self.base / 'dest'
        # The fixture's installed system: bash and an older baseline, whose
        # files list pacman reads when it replaces the package.
        self.workdir = self.base / 'work'
        for name, version in (('bash', '1-1'), ('arch-niri-dux-baseline', '0-1')):
            self.install(name, version)
        (self.workdir / 'db/local/ALPM_DB_VERSION').write_text('9\n')
        self.built = package(self.base, 'arch-niri-dux-baseline', ['bash', 'zbar'])

    def install(self, name, version):
        entry = self.workdir / f'db/local/{name}-{version}'
        entry.mkdir(parents=True)
        (entry / 'desc').write_text(f'%NAME%\n{name}\n\n%VERSION%\n{version}\n\n%ARCH%\nany\n\n')
        (entry / 'files').write_text('%FILES%\n\n')

    def publish(self, signer='trusted'):
        """Publish core, extra and multilib for DATE; zbar lives in extra."""
        contents = {'core': ['filesystem'], 'extra': ['zbar'], 'multilib': ['lib32-glibc']}
        for repo, names in contents.items():
            directory = self.archive / DATE / repo / 'os/x86_64'
            directory.mkdir(parents=True, exist_ok=True)
            paths = [package(directory, name) for name in names]
            for path in paths:
                gpg(self.homes[signer], '--detach-sign', '--output', f'{path}.sig', str(path))
            subprocess.run(
                ['repo-add', '--quiet', '--include-sigs', str(directory / f'{repo}.db.tar.gz'), *map(str, paths)],
                check=True,
                capture_output=True,
            )

    def fetch(self):
        with patch.object(inputs, 'ARCHIVE', self.archive.as_uri()):
            return inputs.fetch_additions(
                self.root, self.workdir, [self.built], self.dest, self.downloads, self.keyring
            )

    def test_fetches_only_the_missing_package(self):
        self.publish()
        paths = self.fetch()
        self.assertEqual([path.name for path in paths], ['zbar-1-1-any.pkg.tar.zst'])
        self.assertTrue(paths[0].is_file())
        # The shared download cache keeps it for later runs and ISO builds.
        self.assertTrue((self.downloads / paths[0].name).is_file())

    def test_satisfied_system_needs_no_archive(self):
        self.install('zbar', '1-1')
        # No archive is published: touching the network would fail.
        self.assertEqual(self.fetch(), [])

    def test_untrusted_signer_is_rejected(self):
        self.publish(signer='stranger')
        with self.assertRaises(ValueError):
            self.fetch()
        self.assertFalse(self.dest.exists() and any(self.dest.iterdir()))

    def test_package_missing_from_the_archive_is_named(self):
        self.publish()
        self.built = package(self.base, 'arch-niri-dux-baseline', ['bash', 'not-in-arch'])
        with self.assertRaisesRegex(ValueError, 'not-in-arch'):
            self.fetch()


if __name__ == '__main__':
    unittest.main()
