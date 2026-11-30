"""Package picker acceptance: Install and Remove › Package from the desktop menu.

The host types into the real menu and terminal and reads guest screenshots
with tesseract, so each step waits for what a user would see before answering it.
"""

import re
import subprocess
import time
from tools.verification.constants import PASSWORD
from tools.verification.payload import probe

SAMPLE = 'verify-picker-sample'
DESCRIPTION = 'picker sample'


def wait_screen(vm, name, check, timeout=60):
    deadline = time.monotonic() + timeout
    while True:
        # QMP screendumps have no surface under VirGL; Niri's own screenshot always works.
        probe(vm, 'guest', 'screenshot', f'{name}.png')
        path = vm.directory / f'{name}.png'
        text = subprocess.check_output(['tesseract', str(path), 'stdout'], text=True, stderr=subprocess.DEVNULL)
        text = ' '.join(text.lower().split())
        if check(text):
            path.with_suffix('.txt').write_text(text + '\n')
            return
        if time.monotonic() > deadline:
            raise TimeoutError(f'{name}: the screen never showed the expected state; it read: {text[-400:]!r}')
        time.sleep(0.5)


def wait_text(vm, name, *phrases, timeout=60):
    wait_screen(vm, name, lambda text: all(phrase in text for phrase in phrases), timeout)


def open_picker(vm, row):
    # tesseract misreads Dux's dark launcher, so the guest reports each menu level.
    probe(vm, 'packages', 'open-menu')
    probe(vm, 'packages', 'menu-level', 'Go')
    vm.type_graphical(row)
    # The launcher filters as it reads keys; let it settle before Enter.
    time.sleep(1)
    vm.chord('ret')
    probe(vm, 'packages', 'menu-level', row.capitalize())
    probe(vm, 'guest', 'screenshot', f'packages-{row}-submenu.png')
    vm.chord('ret')


def picker_ready(vm, name, *phrases):
    """Wait for fzf in the floating terminal, then for its preview label on screen."""
    probe(vm, 'packages', 'picker-ready')
    wait_text(vm, name, 'select more', *phrases)


def sudo(vm, name):
    wait_text(vm, name, 'password')
    vm.type_graphical(PASSWORD)
    vm.chord('ret')


def close(vm, name, check):
    wait_text(vm, name, 'press any key')
    probe(vm, 'packages', check)
    vm.chord('ret')
    probe(vm, 'packages', 'closed')


def verify(vm, passed):
    try:
        probe(vm, 'packages', 'prepare', timeout=240)
        open_picker(vm, 'install')
        # A fresh install has no package lists; the picker fetches them first.
        sudo(vm, 'packages-install-password')
        picker_ready(vm, 'packages-install-picker', DESCRIPTION)
        vm.type_graphical(SAMPLE)
        vm.chord('ret')
        wait_text(vm, 'packages-install-confirm', 'proceed with installation')
        vm.chord('ret')
        close(vm, 'packages-install-done', 'installed')
        passed('Install › Package fetched the lists, picked and installed a package in a floating terminal')

        open_picker(vm, 'remove')
        picker_ready(vm, 'packages-remove-picker')
        vm.type_graphical(SAMPLE)
        wait_text(vm, 'packages-remove-preview', 'removes', DESCRIPTION)
        vm.chord('ret')
        sudo(vm, 'packages-remove-password')
        wait_text(vm, 'packages-remove-confirm', 'these packages')
        vm.chord('ret')
        close(vm, 'packages-remove-done', 'removed')
        passed('Remove › Package previewed and removed the package')

        open_picker(vm, 'remove')
        picker_ready(vm, 'packages-refuse-picker')
        vm.type_graphical('alacritty')
        wait_text(
            vm, 'packages-refuse-preview', 'pacman will refuse', 'required by arch-niri-dux-baseline', 'name alacritty'
        )
        vm.chord('ret')
        sudo(vm, 'packages-refuse-password')
        close(vm, 'packages-refuse-done', 'refused')
        passed('Remove › Package showed and kept the refusal for a package the desktop baseline needs')

        open_picker(vm, 'remove')
        picker_ready(vm, 'packages-integration-picker')
        # Positive control: fzf's exact-name query works and finds the baseline.
        exact(vm, 'arch-niri-dux-baseline')
        wait_text(vm, 'packages-integration-baseline', 'removes', 'arch-niri-dux-baseline')
        vm.chord('ctrl', 'u')
        exact(vm, 'arch-niri-dux')
        # Enter must follow the whole query, and QEMU delivers queued keys
        # late. Wait for fzf's "0/N (0)" counter (tesseract reads the slash as
        # 7 or 1), but no more than 15 s: the verdict is whether the terminal
        # closes, so a misread counter must not fail the stage.
        try:
            wait_screen(
                vm, 'packages-integration-query', lambda text: re.search(r'(^|\s)0\S?\d+ \(0\)', text), timeout=15
            )
        except TimeoutError:
            pass
        vm.chord('ret')
        probe(vm, 'packages', 'not-offered')
        passed('Remove › Package never offers the integration package')
    finally:
        probe(vm, 'packages', 'restore', timeout=120)


def exact(vm, name):
    """Type fzf's exact-name query ^NAME$ (US layout, as the fixture uses)."""
    vm.chord('shift', '6')
    vm.type_graphical(name)
    vm.chord('shift', '4')
