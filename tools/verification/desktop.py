"""Desktop acceptance behavior."""

from tools.verification.constants import PASSWORD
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
    # Dux's first-run window must not cover the document/camera UI. Escape
    # dismisses it for good; Dux only listens while the window has focus.
    probe(vm, 'desktop', 'onboarding-screen')
    probe(vm, 'desktop', 'focus-first-run')
    vm.chord('esc')
    probe(vm, 'desktop', 'first-run-closed')
    probe(vm, 'desktop', 'wallpaper', timeout=90)
    passed('Bloom material wallpaper is the fresh-user default and rendered')
    probe(vm, 'desktop', 'account-seeded', timeout=180)
    passed('New account receives the seeded desktop defaults')


def verify_lock(vm, passed):
    probe(vm, 'desktop', 'lock')
    probe(vm, 'desktop', 'locked')
    vm.screenshot('03-locked')
    vm.type_graphical(PASSWORD)
    vm.chord('ret')
    probe(vm, 'desktop', 'unlocked', timeout=60)
    passed('Screen lock and password unlock')
