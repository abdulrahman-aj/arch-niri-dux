"""Accepted verification fixture discovery and relocation."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from tools.workspace.state import ROOT, MARKER, cache_root, registered_paths


def accepted_fixtures(registry=None):
    """Accepted full-verify workspaces, newest first: ACCEPTANCE-PASSED plus a disk."""
    registry = Path(registry) if registry is not None else cache_root() / 'arch-niri-dux-states'
    entries = []
    for directory in registered_paths(registry):
        try:
            if (directory / 'ACCEPTANCE-PASSED').is_file() and (directory / 'disk.qcow2').is_file():
                entries.append((directory.stat().st_mtime, directory))
        except OSError:
            continue
    return [directory for _, directory in sorted(entries, reverse=True)]


def main_fixtures(registry=None, checkout=ROOT):
    """Accepted fixtures from clean commits on origin/main, newest first."""
    for directory in accepted_fixtures(registry):
        try:
            inputs = json.loads((directory / 'inputs.json').read_text())
        except (OSError, ValueError):
            inputs = {}
        recorded = inputs.get('checkout', {}) if isinstance(inputs, dict) else {}
        if not isinstance(recorded, dict):
            recorded = {}
        commit = recorded.get('commit')
        if not commit:
            reason = 'no recorded checkout commit'
        elif inputs.get('nvidia'):
            # Fast runs qualify the default install; this disk carries a forced driver.
            reason = 'installed with a forced NVIDIA driver'
        elif inputs.get('compositor') not in (None, 'niri'):
            reason = 'installed with a non-default compositor'
        elif recorded.get('dirty') is not False:
            reason = 'checkout is dirty or its clean state is unrecorded'
        else:
            result = subprocess.run(
                ['git', 'merge-base', '--is-ancestor', commit, 'origin/main'],
                cwd=checkout,
                check=False,
                capture_output=True,
            )
            if result.returncode == 0:
                print(f'Using fixture {directory} at commit {commit}.', file=sys.stderr)
                yield directory / 'disk.qcow2'
                continue
            reason = (
                f'{commit} is not an ancestor of origin/main'
                if result.returncode == 1
                else f'cannot check {commit} against origin/main'
            )
        print(f'Skipping fixture {directory}: {reason}.', file=sys.stderr)


def newest_accepted_fixture(registry=None, checkout=ROOT):
    """Newest accepted disk from a recorded clean commit on origin/main."""
    return next(main_fixtures(registry, checkout), None)


def move_fixture(src, dst, new_owner):
    """Move an accepted workspace and re-point its marker and registry at new_owner."""
    src = Path(src).resolve()
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    old_key = hashlib.sha256(os.fsencode(src)).hexdigest()
    shutil.move(str(src), str(dst))
    resolved = dst.resolve()
    (resolved / MARKER).write_text(str(Path(new_owner).resolve()) + '\n')
    registry = cache_root() / 'arch-niri-dux-states'
    registry.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(os.fsencode(resolved)).hexdigest()
    (registry / key).write_text(str(resolved) + '\n')
    (registry / old_key).unlink(missing_ok=True)
    return resolved
