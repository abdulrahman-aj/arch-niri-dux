"""Package picker acceptance: Install and Remove › Package from the desktop menu.

The host types into the real menu and terminal and reads the screen with
tesseract, so each step waits for what a user would see before answering it.
"""

import subprocess
import time
from tools.verification.constants import PASSWORD
from tools.verification.payload import probe

SAMPLE = 'verify-picker-sample'
DESCRIPTION = 'picker sample package'


def wait_screen(vm, name, check, timeout=60):
    deadline = time.monotonic() + timeout
    while True:
        path = vm.screenshot(name)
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
    probe(vm, 'packages', 'open-menu')
    wait_text(vm, f'packages-{row}-menu', 'learn', 'capture')
    vm.type_graphical(row)
    # The launcher filters as it reads keys; let it settle before Enter.
    time.sleep(1)
    vm.chord('ret')
    wait_text(vm, f'packages-{row}-submenu', 'package')
    vm.chord('ret')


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
    probe(vm, 'packages', 'prepare', timeout=240)
    try:
        open_picker(vm, 'install')
        # A fresh install has no package lists; the picker fetches them first.
        sudo(vm, 'packages-install-password')
        wait_text(vm, 'packages-install-picker', DESCRIPTION)
        vm.type_graphical(SAMPLE)
        vm.chord('ret')
        wait_text(vm, 'packages-install-confirm', 'proceed with installation')
        vm.chord('ret')
        close(vm, 'packages-install-done', 'installed')
        passed('Install › Package fetched the lists, picked and installed a package in a floating terminal')

        open_picker(vm, 'remove')
        vm.type_graphical(SAMPLE)
        wait_text(vm, 'packages-remove-picker', 'removes', DESCRIPTION)
        vm.chord('ret')
        sudo(vm, 'packages-remove-password')
        wait_text(vm, 'packages-remove-confirm', 'do you want to remove')
        vm.chord('ret')
        close(vm, 'packages-remove-done', 'removed')
        passed('Remove › Package previewed and removed the package')

        open_picker(vm, 'remove')
        vm.type_graphical('alacritty')
        wait_text(vm, 'packages-refuse-picker', 'pacman will refuse', 'arch-niri-dux-baseline')
        vm.chord('ret')
        sudo(vm, 'packages-refuse-password')
        close(vm, 'packages-refuse-done', 'refused')
        passed('Remove › Package showed and kept the refusal for a package the desktop baseline needs')

        open_picker(vm, 'remove')
        wait_text(vm, 'packages-integration-picker', 'removes')
        # fzf's exact-name query: ^arch-niri-dux$
        vm.chord('shift', '6')
        vm.type_graphical('arch-niri-dux')
        vm.chord('shift', '4')
        # The preview empties once nothing matches.
        wait_screen(vm, 'packages-integration-query', lambda text: 'removes' not in text)
        vm.chord('ret')
        probe(vm, 'packages', 'not-offered')
        passed('Remove › Package never offers the integration package')
    finally:
        probe(vm, 'packages', 'restore', timeout=120)
