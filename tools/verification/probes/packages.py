"""Package picker acceptance behavior.

The VM is offline, so a local repository serves one sample package, and
pacman.conf names only that repository while the stage runs.
"""

import json
from pathlib import Path
import shutil
import subprocess
import sys
from . import dispatch
from .guest import record, run, user_command, wait_until, windows

SAMPLE = 'verify-picker-sample'
DESCRIPTION = 'Picker sample package'
WORK = Path('/var/tmp/verify-picker')
CONFIG = Path('/etc/pacman.conf')
BACKUP = Path('/etc/pacman.conf.verify-picker')
SYNC = Path('/var/lib/pacman/sync/verify.db')
APP_ID = 'arch-niri-dux.floating'

PKGBUILD = f"""pkgname={SAMPLE}
pkgver=1
pkgrel=1
pkgdesc='{DESCRIPTION}'
arch=(any)
package() {{ install -Dm644 /dev/null "$pkgdir/usr/share/{SAMPLE}/marker"; }}
"""


def installed(name):
    return subprocess.run(['pacman', '-Q', name], stdout=subprocess.DEVNULL, check=False).returncode == 0


def prepare():
    restore()
    build = WORK / 'build'
    build.mkdir(parents=True)
    (build / 'PKGBUILD').write_text(PKGBUILD)
    shutil.chown(build, 'tester', 'tester')
    run('runuser', '-u', 'tester', '--', 'makepkg', '--nodeps', cwd=build)
    (package,) = build.glob(f'{SAMPLE}-*.pkg.tar.*')
    repo = WORK / 'repo'
    repo.mkdir()
    shutil.copy(package, repo)
    run('repo-add', str(repo / 'verify.db.tar.zst'), str(repo / package.name))
    if not BACKUP.exists():
        shutil.copy2(CONFIG, BACKUP)
    CONFIG.write_text(f'[options]\nArchitecture = auto\n\n[verify]\nSigLevel = Never\nServer = file://{repo}\n')
    # No sync database, as on a fresh install: the picker must fetch the lists.
    SYNC.unlink(missing_ok=True)
    assert not installed(SAMPLE), f'{SAMPLE} is already installed.'


def restore():
    # A failed step can leave the menu or a picker open. Menu shells go
    # before their dmenu clients, or they reopen the top level.
    subprocess.run(['pkill', '-u', 'tester', '-f', '^/bin/bash /usr/bin/arch-niri-dux-menu'], check=False)
    subprocess.run(['pkill', '-u', 'tester', '-f', f'^dms dmenu|^alacritty --class {APP_ID}'], check=False)
    wait_until('Picker processes gone', lambda: subprocess.run(['pgrep', '-x', 'pacman'], check=False).returncode)
    # A killed pacman leaves its lock behind.
    Path('/var/lib/pacman/db.lck').unlink(missing_ok=True)
    if BACKUP.exists():
        shutil.move(BACKUP, CONFIG)
    if installed(SAMPLE):
        run('pacman', '-R', '--noconfirm', SAMPLE)
    SYNC.unlink(missing_ok=True)
    shutil.rmtree(WORK, ignore_errors=True)
    # Each run rebuilds the sample; a cached copy from an earlier run fails its checksum.
    for cached in Path('/var/cache/pacman/pkg').glob(f'{SAMPLE}-*'):
        cached.unlink()


def open_menu():
    user_command('niri', 'msg', 'action', 'spawn', '--', 'arch-niri-dux-menu')


def menu_level(prompt):
    """Wait for the menu level PROMPT, drawn by Dux's launcher with the keyboard."""

    def shown():
        level = subprocess.run(
            ['pgrep', '-u', 'tester', '-f', f'^dms dmenu .* -p {prompt} '], stdout=subprocess.DEVNULL, check=False
        )
        layers = json.loads(user_command('niri', 'msg', '--json', 'layers', capture=True).stdout)
        launcher = [layer for layer in layers if layer['namespace'] == 'dms:spotlight']
        return level.returncode == 0 and launcher and launcher[0]['keyboard_interactivity'] == 'Exclusive'

    wait_until(f'Desktop menu level {prompt}', shown)


def picker_window():
    return next((window for window in windows() if window.get('app_id') == APP_ID), None)


def picker_ready():
    floating()
    wait_until(
        'fzf running', lambda: subprocess.run(['pgrep', '-u', 'tester', '-x', 'fzf'], check=False).returncode == 0
    )


def floating():
    window = wait_until('Package picker terminal', picker_window, timeout=30)
    assert window['is_floating'], window
    return window


def closed():
    wait_until('Package picker terminal closed', lambda: picker_window() is None, timeout=15)


def check_installed():
    window = floating()
    assert installed(SAMPLE), f'{SAMPLE} was not installed.'
    assert Path(f'/usr/share/{SAMPLE}/marker').is_file()
    record('package-picker-install', {'package': SAMPLE, 'window': window})


def check_removed():
    floating()
    assert not installed(SAMPLE), f'{SAMPLE} is still installed.'
    record('package-picker-remove', {'package': SAMPLE, 'removed': True})


def check_refused():
    floating()
    assert installed('alacritty'), 'The picker removed a package the baseline needs.'
    record('package-picker-refused', {'package': 'alacritty', 'still_installed': True})


def check_not_offered():
    # Enter on an empty match closes the picker; had the list offered the
    # integration package, pacman's refusal would keep the terminal open.
    closed()
    assert installed('arch-niri-dux')
    record('package-picker-not-offered', {'package': 'arch-niri-dux', 'offered': False})


if __name__ == '__main__':
    dispatch(
        'packages',
        {
            'prepare': prepare,
            'restore': restore,
            'open-menu': open_menu,
            'menu-level': lambda: menu_level(sys.argv[2]),
            'picker-ready': picker_ready,
            'closed': closed,
            'installed': check_installed,
            'removed': check_removed,
            'refused': check_refused,
            'not-offered': check_not_offered,
        },
    )
