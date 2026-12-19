from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
from tools.packages import update_dux_apps as bump

REPOSITORY = 'https://github.com/duxlabs-dev/dux-example'
RECIPE = """pkgname=dux-example-bin
pkgver=2.1.0
pkgrel=3
source=("LICENSE-${pkgver}::https://raw.githubusercontent.com/duxlabs-dev/dux-example/v${pkgver}/LICENSE")
source_x86_64=("dex-${pkgver}.gz::https://github.com/duxlabs-dev/dux-example/releases/download/v${pkgver}/dex-linux-amd64.gz")
sha256sums=('aaaa'
            'bbbb')
sha256sums_x86_64=('cccc')
sha256sums_aarch64=('dddd')

package() {
  install -Dm755 dex "$pkgdir/usr/bin/dex"
}
"""


def evaluate(pkgbuild, expression):
    with tempfile.NamedTemporaryFile('w', suffix='PKGBUILD') as file:
        file.write(pkgbuild)
        file.flush()
        return subprocess.check_output(['bash', '-c', f'source "$1"; {expression}', 'bash', file.name], text=True)


class RecipeUpdateTests(unittest.TestCase):
    def test_new_version_resets_pkgrel_and_replaces_every_checksum_array(self):
        updated = bump.set_version(RECIPE, '2.2.0')
        updated = bump.set_checksums(
            updated, "sha256sums=('1111')\nsha256sums_x86_64=('2222')\nsha256sums_aarch64=('3333')\n"
        )
        values = evaluate(
            updated,
            'echo "$pkgver-$pkgrel ${sha256sums[*]} ${sha256sums_x86_64[*]} '
            '${sha256sums_aarch64[*]} ${source_x86_64[*]}"; declare -F package',
        )
        self.assertEqual(
            values.split(),
            [
                '2.2.0-1',
                '1111',
                '2222',
                '3333',
                'dex-2.2.0.gz::https://github.com/duxlabs-dev/dux-example/releases/download/v2.2.0/dex-linux-amd64.gz',
                'package',
            ],
        )

    def test_runtime_assets_follow_the_qt_version_each_release_was_built_against(self):
        recipe = 'pkgver=0.4.88\n_qtver_x86_64=6.12.1\n_qtver_aarch64=6.12.1\n'
        assets = [
            'dux-qt-runtime-0.4.89-qt6.13.0-x86_64.tar.zst',
            'dux-qt-runtime-0.4.89-qt6.13.0-x86_64.tar.zst.sha256',
            'dux-qt-runtime-0.4.89-qt6.12.2-aarch64.tar.zst',
        ]
        updated = bump.set_qt_versions(recipe, assets)
        self.assertEqual(evaluate(updated, 'echo "$_qtver_x86_64 $_qtver_aarch64"').split(), ['6.13.0', '6.12.2'])
        self.assertEqual(bump.set_qt_versions(RECIPE, assets), RECIPE)

    def test_runtime_release_without_one_qt_build_per_architecture_is_refused(self):
        recipe = '_qtver_x86_64=6.12.1\n'
        for assets in ([], ['r-qt6.12.1-x86_64.tar.zst', 'r-qt6.13.0-x86_64.tar.zst']):
            with self.subTest(assets=assets), self.assertRaisesRegex(ValueError, 'one Qt build for x86_64'):
                bump.set_qt_versions(recipe, assets)

    def test_recipe_without_a_literal_version_is_refused(self):
        with self.assertRaisesRegex(ValueError, 'pkgver'):
            bump.set_version(RECIPE.replace('pkgver=2.1.0\n', 'pkgver=$(date)\n'), '2.2.0')


class ReleaseDigestTests(unittest.TestCase):
    def setUp(self):
        self.release = dict(tag_name='v2.2.0', assets=[dict(name='dex-linux-amd64.gz', digest='sha256:' + 'c' * 64)])

    def fields(self, asset_sum='c' * 64, asset_url=f'{REPOSITORY}/releases/download/v2.2.0/dex-linux-amd64.gz'):
        return {
            'source': [
                'LICENSE::https://raw.githubusercontent.com/duxlabs-dev/dux-example/v2.2.0/LICENSE',
                'dsearch.service',
            ],
            'sha256sums': ['a' * 64, 'b' * 64],
            'source_x86_64': [f'dex.gz::{asset_url}'],
            'sha256sums_x86_64': [asset_sum],
        }

    def test_sources_matching_the_release_are_accepted(self):
        bump.check_sources(self.fields(), REPOSITORY, self.release)

    def test_asset_checksum_must_equal_the_published_digest(self):
        with self.assertRaisesRegex(ValueError, 'digest'):
            bump.check_sources(self.fields(asset_sum='e' * 64), REPOSITORY, self.release)

    def test_asset_without_a_published_digest_is_refused(self):
        self.release['assets'][0]['digest'] = None
        with self.assertRaisesRegex(ValueError, 'digest'):
            bump.check_sources(self.fields(), REPOSITORY, self.release)

    def test_source_from_another_release_or_host_is_refused(self):
        for url in (
            f'{REPOSITORY}/releases/download/v2.1.0/dex-linux-amd64.gz',
            'https://example.invalid/dex-linux-amd64.gz',
        ):
            with self.subTest(url=url), self.assertRaisesRegex(ValueError, 'not from the upstream release'):
                bump.check_sources(self.fields(asset_url=url), REPOSITORY, self.release)


class VendoredSourceTests(unittest.TestCase):
    def test_refresh_overwrites_local_policy_with_release_tag_content(self):
        from io import BytesIO
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            policy = work / 'dev.duxlabs.files.policy'
            policy.write_bytes(b'old policy')
            contents = {
                f'https://raw.githubusercontent.com/duxlabs-dev/dux-files/v2.2.0/{upstream}': filename.encode()
                for filename, upstream in bump.VENDORED_SOURCES['dux-files-bin'].items()
            }

            def download(url, timeout):
                self.assertEqual(timeout, 60)
                return BytesIO(contents[url])

            with patch.object(bump.urllib.request, 'urlopen', side_effect=download):
                bump.refresh_vendored(work, 'dux-files-bin', 'https://github.com/duxlabs-dev/dux-files', 'v2.2.0')
            self.assertEqual(policy.read_bytes(), b'dev.duxlabs.files.policy')
            self.assertEqual(len(list(work.iterdir())), len(contents))

    def test_local_search_service_is_not_refreshed(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            service = work / 'dsearch.service'
            service.write_bytes(b'local service override')
            bump.refresh_vendored(work, 'dux-search-bin', REPOSITORY, 'v2.2.0')
            self.assertEqual(service.read_bytes(), b'local service override')


if __name__ == '__main__':
    unittest.main()
