"""Desktop acceptance behavior."""

import time
from tools.verification.constants import PASSWORD
from tools.verification.dux_update import screen_shows
from tools.verification.login import click_screen_text
from tools.verification.payload import probe


def verify(vm, passed):
    probe(vm, 'desktop', 'desktop', timeout=180)
    passed('Niri, Dux, terminal, Neovim and Chromium smoke checks')
    probe(vm, 'desktop', 'session-path', timeout=90)
    passed('Login shells, user services and Niri spawns resolve local user executables')
    probe(vm, 'desktop', 'dux-components', timeout=300)
    passed('GOP metrics, live file indexing, Calendar event create/read and Dux Files integration')
    probe(vm, 'desktop', 'file-manager-activation', timeout=180)
    passed('Cold FileManager1 activation reaches Dux Files with a clean journal')
    probe(vm, 'desktop', 'themes', timeout=300)
    passed('Live Dux light/dark changes reach Chromium, GTK settings, portals and Dux apps')
    # The native first-login welcome must not cover the document/camera UI.
    probe(vm, 'desktop', 'onboarding-screen')
    if click_screen_text(vm, vm.directory / '02-onboarding.png', 'Skip'):
        time.sleep(0.5)
    probe(vm, 'desktop', 'wallpaper', timeout=90)
    passed('Bloom material wallpaper is the fresh-user default and rendered')
    probe(vm, 'desktop', 'account-seeded', timeout=180)
    passed('New account receives the seeded desktop defaults')
    verify_desktop_menu(vm, passed)
    verify_menu_search(vm, passed)
    verify_emoji(vm, passed)


def verify_desktop_menu(vm, passed):
    # Press the real chord, not a Niri spawn: the bind and the second-press
    # close must both work while the launcher holds keyboard focus.
    probe(vm, 'desktop', 'desktop-menu-closed')
    vm.chord('meta_l', 'alt', 'spc')
    probe(vm, 'desktop', 'desktop-menu-open')
    vm.chord('meta_l', 'alt', 'spc')
    probe(vm, 'desktop', 'desktop-menu-closed')
    passed('Mod+Alt+Space shows the desktop menu and a second press closes it')


def verify_menu_search(vm, passed):
    # Typing a desktop menu row's name in the launcher finds the row, and Enter
    # runs the same action the menu runs.
    probe(vm, 'desktop', 'menu-search-start')
    # OCR can't read the selected row, so Enter's effect is the readiness
    # signal. Only the plugin row toggles Do not disturb; until the plugin has
    # listed, Enter runs Settings' row, which opens a page. A missing row fails
    # every attempt, and a slow first listing gets another one.
    for attempt in range(1, 4):
        vm.chord('meta_l', 'spc')
        probe(vm, 'desktop', 'launcher-open')
        vm.type_graphical('disturb')
        time.sleep(1)
        probe(vm, 'guest', 'screenshot', '02-menu-search.png')
        vm.chord('ret')
        try:
            probe(vm, 'desktop', 'menu-search-ran', timeout=60)
            break
        except RuntimeError:
            if attempt == 3:
                raise
            print(f'Launcher search attempt {attempt} missed the menu row; retrying.', flush=True)
            probe(vm, 'desktop', 'menu-search-missed')
    passed('Launcher search finds the desktop menu Do not disturb row and Enter runs it')


def verify_lock(vm, passed):
    probe(vm, 'desktop', 'lock')
    probe(vm, 'desktop', 'locked')
    vm.screenshot('03-locked')
    vm.type_graphical(PASSWORD)
    vm.chord('ret')
    vm.command(
        'for attempt in $(seq 1 30); do cd /run/verify && python -m tools.verification.probes.desktop unlocked && exit 0; sleep 1; done; exit 1',
        timeout=60,
    )
    passed('Screen lock and password unlock')


def wait_for_screen(vm, name, phrase, timeout=20):
    # The plugin parses its catalog on first use; wait for an unselected result
    # row (OCR skips the selected one) instead of guessing a delay.
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        probe(vm, 'guest', 'screenshot', name + '.png')
        if screen_shows(vm.directory / (name + '.png'), phrase):
            return
        time.sleep(0.5)
    raise TimeoutError(f'{phrase!r} never appeared on screen; see {name}.png')


def verify_emoji(vm, passed):
    # Omarchy's chord opens the launcher on the emoji plugin; Enter copies.
    probe(vm, 'desktop', 'emoji-start')
    vm.chord('meta_l', 'ctrl', 'e')
    probe(vm, 'desktop', 'launcher-open')
    # "grinning" alone ranks a cat first; the full name ranks this face first.
    vm.type_graphical('grinning')
    vm.chord('spc')
    vm.type_graphical('face')
    # The query itself reads "grinning face"; only result rows read further.
    wait_for_screen(vm, '02-emoji-search', 'grinning face with')
    vm.chord('ret')
    probe(vm, 'desktop', 'emoji-copied', timeout=60)
    passed('Mod+Ctrl+E emoji search copies the picked emoji to the clipboard')
