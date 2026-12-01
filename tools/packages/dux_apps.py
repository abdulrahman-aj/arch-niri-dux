#!/usr/bin/env python3
"""Build the reviewed Dux app recipes and add them to an integration package directory."""

import argparse
import hashlib
import json
import os
import platform
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from tools.digest import digest
from tools.packages import inputs

ARCH = 'x86_64'


def validate_recipe(root, recipe):
    name = recipe['name']
    if not re.fullmatch(r'[a-z0-9][a-z0-9+_.-]*', name):
        raise ValueError('Invalid Dux app package name')
    source = root / 'packages/dux-apps' / name
    if not {'PKGBUILD', '.SRCINFO'}.issubset(recipe['files']):
        raise ValueError('Recipe is missing its build or dependency metadata')
    for filename, expected in recipe['files'].items():
        file = source / filename
        if not file.resolve().is_relative_to(source.resolve()) or digest(file) != expected:
            raise ValueError(f'Reviewed recipe changed: {file}')
    return source


def version_from_text(text, source='<srcinfo>'):
    """Parse pkgver-pkgrel from .SRCINFO text without running the recipe."""
    fields = dict(re.findall(r'^\t(pkgver|pkgrel|epoch) = (\S+)$', text, re.MULTILINE))
    if 'epoch' in fields or not all(
        re.fullmatch(r'[0-9]+(?:\.[0-9]+)*', fields.get(key, '')) for key in ('pkgver', 'pkgrel')
    ):
        raise ValueError(f'Expected a numeric pkgver/pkgrel without epoch: {source}')
    return f'{fields["pkgver"]}-{fields["pkgrel"]}'


def srcinfo(text):
    """Map each .SRCINFO key to its values in order (sources pair with checksums by index)."""
    fields = {}
    for key, value in re.findall(r'^\s*(\S+) = (.*)$', text, re.MULTILINE):
        fields.setdefault(key, []).append(value)
    return fields


def remote_sources(source):
    """Return (filename, url, sha256) for each download makepkg would make for this architecture."""
    fields = srcinfo((source / '.SRCINFO').read_text())
    result = []
    for suffix in ('', f'_{ARCH}'):
        sources, sums = fields.get('source' + suffix, []), fields.get('sha256sums' + suffix, [])
        if len(sources) != len(sums):
            raise ValueError(f'Every source needs a SHA-256 checksum: {source}')
        for entry, checksum in zip(sources, sums, strict=True):
            name, _, url = entry.rpartition('::')
            if '://' not in url:
                continue
            name = name or url.rsplit('/', 1)[-1]
            if Path(name).name != name or name.startswith('.'):
                raise ValueError(f'Unsafe recipe source: {entry}')
            if not re.fullmatch(r'[0-9a-f]{64}', checksum):
                raise ValueError(f'Recipe source has no SHA-256 pin: {entry}')
            result.append((name, url, checksum))
    return result


def fetch_sources(root, downloads, destination):
    """Place each recipe's pinned downloads in destination/<recipe> for makepkg's SRCDEST.

    GitHub's release-asset edge sometimes refuses a fresh signed redirect
    (HTTP 618, jwt:expired). Downloads therefore go through the shared host
    cache, keyed by their pinned digest, so a warm cache needs no network, and
    a miss is retried with a fresh redirect. makepkg still checks every
    checksum itself.
    """
    downloads.mkdir(parents=True, exist_ok=True)
    for recipe, source, _ in recipes(root):
        target = destination / recipe['name']
        target.mkdir(parents=True, exist_ok=True)
        for name, url, checksum in remote_sources(source):
            cached = downloads / checksum
            if not inputs.cache_matches(cached, checksum):
                print('Downloading', url, flush=True)
                inputs.download(url, cached, checksum)
            inputs.place_verified(cached, target / name)


def version(source):
    """Read the package version from the hash-pinned .SRCINFO without running the recipe."""
    return version_from_text((source / '.SRCINFO').read_text(), source)


def recipes(root):
    """Return the reviewed recipes with their validated source directory and package filename."""
    declared = json.loads((root / 'packages/dux-apps-recipes.json').read_text())
    if len({recipe['name'] for recipe in declared}) != len(declared):
        raise ValueError('Duplicate Dux app recipe.')
    result = []
    for recipe in declared:
        source = validate_recipe(root, recipe)
        result.append((recipe, source, f'{recipe["name"]}-{version(source)}-{ARCH}.pkg.tar.zst'))
    return result


MAKEPKG_OPTIONS = ['--nodeps', '--noconfirm', '--cleanbuild', '--force']
MAKEPKG_CONFIG = 'source /etc/makepkg.conf\nOPTIONS+=(!debug)\n'


def cache_key(recipe, provenance):
    inputs = dict(recipe=recipe, architecture=ARCH, options=MAKEPKG_OPTIONS, config=MAKEPKG_CONFIG, builder=provenance)
    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()


def builder_provenance():
    # Include the complete installed tool closure and makepkg configuration.
    configs = [Path('/etc/makepkg.conf'), *sorted(Path('/etc/makepkg.conf.d').glob('*.conf'))]
    return dict(
        packages=subprocess.check_output(['pacman', '-Q'], text=True),
        configs={str(path): digest(path) for path in configs},
        driver=digest(Path(__file__)),
        architecture=platform.machine(),
    )


def validate_package(package, recipe, source):
    info = subprocess.check_output(['bsdtar', '-xOf', str(package), '.PKGINFO'], text=True)
    fields = dict(line.split(' = ', 1) for line in info.splitlines() if ' = ' in line)
    expected = dict(pkgname=recipe['name'], pkgver=version(source), arch=ARCH)
    if any(fields.get(key) != value for key, value in expected.items()):
        raise ValueError(f'Unexpected package identity: {package}')
    subprocess.run(['bsdtar', '-tf', str(package)], check=True, stdout=subprocess.DEVNULL)


def restore_cache(entry, package, recipe, source):
    try:
        expected = (entry / 'sha256').read_text().strip()
        archive = entry / package.name
        if digest(archive) != expected:
            return False
        validate_package(archive, recipe, source)
        shutil.copyfile(archive, package)
        return True
    except (OSError, ValueError, subprocess.CalledProcessError):
        return False


def build(root, workspace, destination, sources, cache=None):
    manifest_path = destination / 'integration.manifest.json'
    manifest = json.loads(manifest_path.read_text())
    config = workspace / 'makepkg.conf'
    # Binary-only recipes do not need Arch's default split debug packages.
    config.write_text(MAKEPKG_CONFIG)
    provenance = builder_provenance() if cache else None
    apps = []
    for recipe, source, filename in recipes(root):
        package = destination / filename
        entry = cache / cache_key(recipe, provenance) if cache else None
        hit = entry is not None and restore_cache(entry, package, recipe, source)
        if hit:
            print(f'Dux app cache hit: {filename}', flush=True)
        else:
            build_recipe(recipe, source, filename, workspace, destination, config, sources / recipe['name'])
            validate_package(package, recipe, source)
            if entry is not None:
                cache.mkdir(parents=True, exist_ok=True)
                with tempfile.TemporaryDirectory(prefix='.publish-', dir=cache) as temporary:
                    staging = Path(temporary) / 'entry'
                    staging.mkdir()
                    shutil.copyfile(package, staging / filename)
                    (staging / 'sha256').write_text(digest(package) + '\n')
                    # One builder per state is locked by build-iso.
                    if entry.exists():
                        shutil.rmtree(entry)
                    staging.rename(entry)
        apps.append(
            dict(name=recipe['name'], version=version(source), filename=filename, sha256=digest(package), recipe=recipe)
        )
    manifest['apps'] = apps
    manifest_path.write_text(json.dumps(manifest, indent=2) + '\n')


def build_recipe(recipe, source, filename, workspace, destination, config, sources):
    work = workspace / recipe['name']
    work.mkdir()
    # Copy only reviewed files; never execute stray files from a working tree.
    for name in recipe['files']:
        shutil.copy2(source / name, work / name)
    # Do not let inherited makepkg overrides escape the cache key.
    environment = {key: os.environ[key] for key in ('PATH', 'HOME', 'USER', 'LOGNAME') if key in os.environ}
    environment.update(
        LANG='C.UTF-8',
        PKGDEST=str(destination),
        SRCDEST=str(sources),
        SOURCE_DATE_EPOCH=str(recipe['source_date_epoch']),
    )
    # These recipes only repackage pinned upstream binaries. Runtime deps are
    # resolved from the signed closure or offline repository at install time.
    subprocess.run(
        ['makepkg', '--config', str(config), *MAKEPKG_OPTIONS],
        cwd=work,
        env=environment,
        check=True,
    )
    package = destination / filename
    if not package.is_file():
        raise ValueError(f'Expected {filename} from the reviewed recipe')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    fetch_parser = commands.add_parser('fetch-sources', help="place the recipes' verified downloads")
    fetch_parser.add_argument('root', type=Path)
    fetch_parser.add_argument('downloads', type=Path, help='shared verified download cache')
    fetch_parser.add_argument('destination', type=Path, help='per-recipe makepkg SRCDEST directories')
    build_parser = commands.add_parser('build', help='build the recipes')
    build_parser.add_argument('--cache', type=Path)
    build_parser.add_argument('--sources', type=Path, required=True, help='output of fetch-sources')
    build_parser.add_argument('root', type=Path)
    build_parser.add_argument('workspace', type=Path)
    build_parser.add_argument('destination', type=Path, help='Output of tools.packages.integration')
    arguments = parser.parse_args()
    if arguments.command == 'fetch-sources':
        fetch_sources(arguments.root.resolve(), arguments.downloads, arguments.destination)
        return
    if os.geteuid() == 0:
        parser.error('Run package builds as an unprivileged user.')
    arguments.workspace.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='dux-apps-', dir=arguments.workspace) as directory:
        build(
            arguments.root.resolve(),
            Path(directory),
            arguments.destination.resolve(),
            arguments.sources.resolve(),
            arguments.cache.resolve() if arguments.cache else None,
        )


if __name__ == '__main__':
    main()
