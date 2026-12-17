"""Desktop acceptance behavior."""

import json
import os
from pathlib import Path
import pwd
import re
import shlex
import shutil
import socket
import subprocess
import time
from . import dispatch
from .guest import record, wait_until, run, user_command, ipc, windows, screenshot
from tools.verification.images import png_dimensions, png_ready
from .browser import BROWSER_PAGE, browser_state


def greeter():
    account = pwd.getpwnam('greeter')
    runtime = Path(f'/run/user/{account.pw_uid}')
    socket = wait_until('Greeter compositor', lambda: next(runtime.glob('niri.*.sock'), None))
    path = Path('/tmp/dux-greeter-verification.png')
    path.unlink(missing_ok=True)
    run(
        'runuser',
        '-u',
        'greeter',
        '--',
        'env',
        f'XDG_RUNTIME_DIR={runtime}',
        f'NIRI_SOCKET={socket}',
        'niri',
        'msg',
        'action',
        'screenshot-screen',
        '--path',
        str(path),
    )
    wait_until('Rendered graphical greeter', lambda: png_ready(path), timeout=10)
    shutil.copyfile(path, '/run/verify/01-greeter.png')


def fonts():
    # Browsers resolve generic families before they know which glyphs to
    # draw. Adding a Latin charset here would hide a non-Latin default.
    for pattern, expected in (
        ('sans-serif', 'Noto Sans'),
        ('system-ui', 'Noto Sans'),
        # fc-match parses a bare hyphen as a size separator. Also exercise
        # the literal CSS family names that browsers pass to fontconfig.
        (r'sans\-serif', 'Noto Sans'),
        (r'system\-ui', 'Adwaita Sans'),
        ('sans-serif:lang=ar', 'Noto Naskh Arabic'),
        ('sans-serif:charset=0628', 'Noto Naskh Arabic'),
        ('Arial:charset=0627', 'Noto Naskh Arabic'),
        ('sans-serif:lang=ur:charset=0679', 'Noto Nastaliq Urdu'),
        ('Arial:charset=0041', 'Liberation Sans'),
        ('sans-serif:charset=0041', 'Noto Sans'),
        # CJK languages share code points but need their own glyph shapes.
        ('sans-serif:lang=ja', 'Noto Sans CJK JP'),
        ('sans-serif:lang=zh-cn', 'Noto Sans CJK SC'),
        ('sans-serif:lang=zh-tw', 'Noto Sans CJK TC'),
        ('sans-serif:lang=ko', 'Noto Sans CJK KR'),
    ):
        actual = run('fc-match', '-f', '%{family}', pattern, stdout=subprocess.PIPE).stdout
        assert actual == expected, (pattern, actual, expected)


def niri_overrides():
    bindings = Path('/home/tester/.config/niri/dms/binds.kdl')
    # Dux 2.1.2 retired the generated binds-next.kdl compatibility layer; the
    # keybinds sheet reads the native bindings directly.
    assert not bindings.with_name('binds-next.kdl').exists(), 'Retired compatibility bindings reappeared.'
    before = bindings.read_bytes()
    overrides = bindings.parent.parent / 'overrides.kdl'
    before_overrides = overrides.read_bytes() if overrides.exists() else None

    def current():
        sheet = json.loads(user_command('dms', 'keybinds', 'show', 'niri', capture=True).stdout)
        assert sheet['dmsStatus']['effective'], sheet['dmsStatus']
        return {bind['key']: bind for group in sheet['binds'].values() for bind in group}

    stock = current()
    assert stock['Alt+F4']['action'] == 'close-window', stock.get('Alt+F4')
    # Stow owns the per-user file, not the separately included system defaults.
    tracked = bindings.with_name('verification-tracked-binds.kdl')
    assert not bindings.is_symlink() and not tracked.exists()
    bindings.rename(tracked)
    bindings.symlink_to(tracked.name)
    try:
        fixture = 'recent-windows {\n    binds {\n        Alt+Tab { next-window scope="workspace"; }\n    }\n}\n'
        if before_overrides is None:
            overrides.write_text(fixture)
        else:
            text = before_overrides.decode()
            if text and not text.endswith('\n'):
                text += '\n'
            overrides.write_text(text + fixture)
        assert current()['Alt+Tab']['action'] == 'next-window scope="workspace"'
        result = json.loads(user_command('dms', 'keybinds', 'set', 'niri', 'Mod+Q', 'spawn true', capture=True).stdout)
        assert result['success'], result
        overridden = current()
        assert overridden['Mod+Q']['action'] == 'spawn true', overridden['Mod+Q']
        assert overridden['Mod+Return']['action'] == stock['Mod+Return']['action']
        assert overridden['Alt+F4']['action'] == 'close-window'
        assert bindings.is_symlink(), 'Dux replaced the tracked override link.'
        assert overridden['Alt+Tab']['action'] == 'next-window scope="workspace"'
        user_command('niri', 'validate')
        user_command('dms', 'keybinds', 'reset', 'niri', 'Mod+Q')
        assert current()['Mod+Q']['action'] == stock['Mod+Q']['action']
        assert current()['Alt+Tab']['action'] == 'next-window scope="workspace"'
    finally:
        tracked.write_bytes(before)
        bindings.unlink()
        tracked.rename(bindings)
        if before_overrides is None:
            overrides.unlink(missing_ok=True)
        else:
            overrides.write_bytes(before_overrides)
    record(
        'niri-overrides',
        {
            'stock_inherited': True,
            'override_effective': True,
            'reset_restores_stock': True,
            'overrides_mru_preserved': True,
            'compat_binds_next_retired': True,
            'alt_f4_inherited': True,
            'tracked_override_link_preserved': True,
        },
    )


def desktop_menu():
    sheet = json.loads(user_command('dms', 'keybinds', 'show', 'niri', capture=True).stdout)
    binds = {bind['key']: bind for group in sheet['binds'].values() for bind in group}
    assert binds['Mod+Alt+Space']['action'] == 'spawn arch-niri-dux-menu', binds.get('Mod+Alt+Space')

    def menu_processes():
        pattern = '^(/bin/bash /usr/bin/arch-niri-dux-menu|dms dmenu)'
        listed = subprocess.run(
            ['pgrep', '-u', 'tester', '-a', '-f', pattern], stdout=subprocess.PIPE, text=True, check=False
        )
        return listed.stdout.splitlines()

    user_command('niri', 'msg', 'action', 'spawn', '--', 'arch-niri-dux-menu')
    wait_until('Desktop menu waiting in dms dmenu', lambda: any('dms dmenu' in line for line in menu_processes()))
    # A second press closes the menu; a new dmenu session would otherwise strand
    # the first instance and its client.
    user_command('niri', 'msg', 'action', 'spawn', '--', 'arch-niri-dux-menu')
    wait_until('Second press closed the desktop menu', lambda: not menu_processes(), timeout=15)
    record('desktop-menu', {'bind': 'Mod+Alt+Space', 'opens': True, 'second_press_closes': True})


def screen_recording():
    videos = Path('/home/tester/Videos')
    before = set(videos.glob('*.mp4')) if videos.is_dir() else set()
    user_command('niri', 'msg', 'action', 'spawn', '--', 'arch-niri-dux-screenrecord', 'screen')
    wait_until('Screen recording running', lambda: user_command('arch-niri-dux-screenrecord', 'status').returncode == 0)
    time.sleep(3)
    user_command('arch-niri-dux-screenrecord', 'stop')
    new = set(videos.glob('*.mp4')) - before
    assert len(new) == 1, f'Expected one new recording in {videos}, found {sorted(new)}.'
    (recording,) = new
    probe = json.loads(
        run(
            'ffprobe',
            '-v',
            'error',
            '-show_entries',
            'format=duration:stream=codec_name',
            '-of',
            'json',
            str(recording),
            stdout=subprocess.PIPE,
        ).stdout
    )
    codecs = [stream['codec_name'] for stream in probe['streams']]
    assert codecs == ['h264'], probe
    assert float(probe['format']['duration']) > 1, probe
    record('screen-recording', {'file': recording.name, 'codecs': codecs, 'duration': probe['format']['duration']})


def do_not_disturb():
    return user_command('dms', 'ipc', 'call', 'notifications', 'getDoNotDisturb', capture=True).stdout.strip() == 'true'


def menu_search_start():
    record('menu-search', {'do_not_disturb_before': do_not_disturb()})


def menu_search_ran():
    before = json.loads(Path('/run/verify/menu-search.json').read_text())['do_not_disturb_before']
    wait_until('Launcher result toggled Do not disturb', lambda: do_not_disturb() != before, timeout=15)
    # Leave the desktop as the stage found it.
    user_command('dms', 'ipc', 'call', 'notifications', 'toggleDoNotDisturb')
    wait_until('Do not disturb restored', lambda: do_not_disturb() == before, timeout=15)
    record('menu-search', {'do_not_disturb_before': before, 'toggled_from_launcher': True})


def clipboard():
    return user_command('wl-paste', '--no-newline', '--type', 'text/plain', capture=True).stdout


def emoji_start():
    user_command('wl-copy', 'before-emoji-pick')
    wait_until('Clipboard holds the sentinel', lambda: clipboard() == 'before-emoji-pick', timeout=15)


def emoji_copied():
    wait_until('Emoji pick reached the clipboard', lambda: clipboard() == '\N{GRINNING FACE}', timeout=15)
    record('emoji-picker', {'chord': 'Mod+Ctrl+E', 'query': 'grinning face', 'clipboard': clipboard()})


def launch_or_focus():
    # Probes cannot press keys, so run what each chord is bound to in the
    # session's keybind sheet; a user rebind or a broken bind fails here.
    sheet = json.loads(user_command('dms', 'keybinds', 'show', 'niri', capture=True).stdout)
    binds = {bind['key']: bind['action'] for group in sheet['binds'].values() for bind in group}
    opened = {}
    for key in ('Mod+Shift+B', 'Mod+E'):
        verb, *command = binds[key].split()
        assert verb == 'spawn', (key, binds[key])
        before = {window['id'] for window in windows()}

        def new_windows():
            return [(window['id'], window['is_focused']) for window in windows() if window['id'] not in before]

        user_command('niri', 'msg', 'action', 'spawn', '--', *command)
        window_id = wait_until(f'{key} launched its app', lambda: next((new for new, _ in new_windows()), None))
        user_command('niri', 'msg', 'action', 'focus-workspace-down')
        wait_until(f'Left the window {key} launched', lambda: new_windows() == [(window_id, False)], timeout=10)
        user_command('niri', 'msg', 'action', 'spawn', '--', *command)
        # A second launch would add a window and take focus, so this never holds.
        wait_until(f'{key} focused its open window', lambda: new_windows() == [(window_id, True)], timeout=15)
        opened[key] = next(window['app_id'] for window in windows() if window['id'] == window_id)
        user_command('niri', 'msg', 'action', 'close-window', '--id', str(window_id))
        wait_until(f'Closed the window {key} launched', lambda: not new_windows(), timeout=15)
    record('launch-or-focus', {'app_ids': opened, 'launches_once': True, 'focuses_across_workspaces': True})


def desktop():
    versions = run('pacman', '-Q', 'arch-niri-dux', 'arch-niri-dux-baseline', stdout=subprocess.PIPE).stdout
    owned = [
        '/usr/share/arch-niri-dux/niri/defaults.kdl',
        '/etc/skel/.config/niri/config.kdl',
        '/usr/lib/environment.d/90-dux.conf',
        '/usr/lib/systemd/user/dux-application-themes.service',
        '/etc/xdg/mimeapps.list',
        '/etc/greetd/dux.toml',
        '/usr/share/pacman/keyrings/arch-niri-dux.gpg',
        '/etc/pacman.d/arch-niri-dux.conf',
        '/usr/lib/systemd/system/greetd.service.d/50-arch-niri-dux.conf',
    ]
    for path in owned:
        assert run('pacman', '-Qqo', path, stdout=subprocess.PIPE).stdout.strip() == 'arch-niri-dux', path
    assert run('pacman', '-Qqo', '/etc/greetd/config.toml', stdout=subprocess.PIPE).stdout.strip() == 'greetd'
    files = run('pacman', '-Qlq', 'arch-niri-dux', stdout=subprocess.PIPE).stdout.splitlines()
    assert not any(path.startswith('/home/') for path in files), 'Package owns personal settings.'
    public = run(
        'gpg',
        '--batch',
        '--with-colons',
        '--show-keys',
        '/usr/share/pacman/keyrings/arch-niri-dux.gpg',
        stdout=subprocess.PIPE,
    ).stdout
    fingerprint = next(line.split(':')[9] for line in public.splitlines() if line.startswith('fpr:'))
    trusted = run(
        'gpg',
        '--batch',
        '--homedir',
        '/etc/pacman.d/gnupg',
        '--with-colons',
        '--list-keys',
        fingerprint,
        stdout=subprocess.PIPE,
    ).stdout
    assert next(line.split(':')[1] for line in trusted.splitlines() if line.startswith('pub:')) in ('u', 'f')
    assert 'Include = /etc/pacman.d/arch-niri-dux.conf' in Path('/etc/pacman.conf').read_text()
    assert 'SigLevel = Required TrustedOnly' in Path('/etc/pacman.d/arch-niri-dux.conf').read_text()
    omarchy_section = Path('/etc/pacman.d/arch-niri-dux.conf').read_text().split('[omarchy]')[1]
    assert 'Usage = Install Sync' in omarchy_section, omarchy_section
    record(
        'integration-packages',
        {
            'versions': versions.splitlines(),
            'owned_paths': owned,
            'no_packaged_home_files': True,
            'release_key_fingerprint': fingerprint,
            'release_key_trusted': True,
            'signed_repository_enabled': True,
        },
    )
    fonts()
    # Before any window opens: later stages click fixed screen spots that
    # depend on how earlier windows settled.
    notification_keys()
    niri_overrides()
    desktop_menu()
    screen_recording()
    launch_or_focus()
    user_command('niri', 'validate')
    user_command('gh', '--version')
    user_command('git', '--version')
    user_command('fastfetch', '--logo', 'none', '--structure', 'OS:Kernel')
    user_command('test', '-w', '/home/tester/.config')
    assert user_command('xdg-terminal-exec', '--print-id', capture=True).stdout.strip() == 'Alacritty.desktop'
    assert Path('/home/tester/.config/xdg-terminals.list').read_text().strip() == 'Alacritty.desktop'
    outputs = json.loads(user_command('niri', 'msg', '--json', 'outputs', capture=True).stdout)
    assert any(output.get('current_mode') is not None for output in outputs.values())
    user_command('dms', 'ipc', 'call', 'lock', 'isLocked')
    user_command(
        'nvim',
        '--headless',
        '-u',
        'NONE',
        '-c',
        'call writefile(["editor works"], "/tmp/nvim-verified")',
        '-c',
        'qall!',
    )
    assert Path('/tmp/nvim-verified').read_text().strip() == 'editor works'
    marker = Path('/tmp/default-terminal-verified')
    marker.unlink(missing_ok=True)
    user_command(
        'niri',
        'msg',
        'action',
        'spawn',
        '--',
        'sh',
        '-c',
        'test "$TERMINAL" = xdg-terminal-exec && exec xdg-terminal-exec sh -c '
        '"echo terminal-works > /tmp/default-terminal-verified; sleep 15" '
        '>/tmp/default-terminal-verify.log 2>&1',
    )
    wait_until(
        'Default terminal launched by Niri',
        lambda: marker.is_file() and marker.read_text().strip() == 'terminal-works',
        timeout=30,
    )
    html = Path('/tmp/chromium-smoke.html')
    html.write_text(BROWSER_PAGE)
    user_command(
        'sh',
        '-c',
        'chromium --no-first-run --no-default-browser-check '
        '--user-data-dir=/tmp/chromium-verification --remote-debugging-port=9222 '
        'file:///tmp/chromium-smoke.html >/run/verify/chromium.log 2>&1 &',
    )
    # Read a DOM result from the real Wayland browser, not just a running PID.
    state = wait_until('Graphical Chromium verification page', browser_state)
    assert state['arabicNaskh'], 'Chromium system-ui Arabic rendering differs from Noto Naskh Arabic'
    user_command('wpctl', 'status')
    screenshot('02-desktop-apps.png')


def dux_components():
    for service in ('dms', 'dsearch', 'dcal', 'dfiles'):
        wait_until(
            f'{service} user service',
            lambda: user_command('systemctl', '--user', 'is-active', service, capture=True).stdout.strip() == 'active',
        )
    wait_until(
        'Upstream GTK theme initialization',
        lambda: Path('/home/tester/.local/state/arch-niri-dux/application-themes').is_file(),
        timeout=120,
    )
    mode = user_command('dms', 'ipc', 'call', 'theme', 'getMode', capture=True).stdout.strip()
    gtk_theme = user_command(
        'gsettings', 'get', 'org.gnome.desktop.interface', 'gtk-theme', capture=True
    ).stdout.strip()
    assert gtk_theme == ("'adw-gtk3-dark'" if mode == 'dark' else "'adw-gtk3'"), (mode, gtk_theme)
    listeners = user_command('ss', '-H', '-ltn', capture=True).stdout
    assert not re.search(r':43654\b', listeners), 'Fresh Search must use its socket without an HTTP listener.'
    versions = user_command(
        'pacman',
        '-Q',
        'dux-shell',
        'dux-gop',
        'dux-greeter-bin',
        'dux-search-bin',
        'dux-calendar-bin',
        'dux-files-bin',
        capture=True,
    ).stdout
    metrics = json.loads(user_command('dgop', 'memory', '--json', capture=True).stdout)
    assert metrics, 'GOP did not return memory metrics.'
    fixture = Path('/home/tester/dux-verification-document.txt')
    user_command('sh', '-c', f'printf "offline file preview works\\n" > {shlex.quote(str(fixture))}')
    wait_until(
        'Dux Search indexing',
        lambda: any(
            hit.get('id') == str(fixture)
            for hit in json.loads(
                user_command(
                    'dsearch', 'search', 'dux-verification-document', '--field', 'filename', '--json', capture=True
                ).stdout
            ).get('hits', [])
        ),
    )
    preview = ipc('dfiles', 'files.preview', f'path={fixture}')
    assert preview['text'] == 'offline file preview works\n', preview
    assert (
        user_command('xdg-mime', 'query', 'default', 'inode/directory', capture=True).stdout.strip()
        == 'dev.duxlabs.files.desktop'
    )
    file_manager = ipc('dfiles', 'system.fileManager.get')
    assert file_manager['owned'], file_manager
    portal = ipc('dfiles', 'system.portal.get')
    assert portal['active'] and portal['backend']['owned'], portal
    assert portal['config']['effective'] == 'dfiles', portal

    account = ipc('dcal', 'accounts.local.add', 'root=/home/tester/vm-calendar', 'displayName=VM verification')
    ipc('dcal', 'calendars.create', f'accountId={account["accountId"]}', 'name=Offline verification')
    calendars = ipc('dcal', 'calendars.list')
    calendar = next(
        item
        for item in calendars
        if item.get('accountId') == account['accountId'] and item['name'] == 'Offline verification'
    )
    event = ipc(
        'dcal',
        'events.create',
        f'calendarId={calendar["id"]}',
        'summary=VM offline event',
        'start=2030-01-01T10:00:00Z',
        'end=2030-01-01T11:00:00Z',
    )
    listed = ipc(
        'dcal', 'events.list', 'query=VM offline event', 'from=2030-01-01T00:00:00Z', 'to=2030-01-02T00:00:00Z'
    )
    assert any(item['id'] == event['id'] for item in listed['events']), listed
    for application, app_id in (('dcal', 'dev.duxlabs.calendar'), ('dfiles', 'dev.duxlabs.files')):
        ipc(application, 'ui.show')
        wait_until(
            f'{application} graphical window', lambda: any(window.get('app_id') == app_id for window in windows())
        )
        screenshot(f'02-{application}.png')
        ipc(application, 'ui.hide')
    ipc('dcal', 'accounts.delete', f'accountId={account["accountId"]}')
    record(
        'dux-components',
        {
            'gop_metrics': metrics,
            'file_manager': file_manager,
            'portal': portal,
            'calendar_event_created_and_read': event['id'],
            'indexed_file': str(fixture),
            'versions': versions.splitlines(),
            'gtk_theme': gtk_theme,
            'mode': mode,
            'search_http_listener_absent': True,
        },
    )


def notification_keys():
    # Probes cannot press keys, so run what each chord is bound to in the
    # session's keybind sheet; a user rebind or a broken bind fails here.
    sheet = json.loads(user_command('dms', 'keybinds', 'show', 'niri', capture=True).stdout)
    binds = {bind['key']: bind['action'] for group in sheet['binds'].values() for bind in group}

    def press(key):
        verb, *command = binds[key].split()
        assert verb == 'spawn', (key, binds[key])
        user_command('niri', 'msg', 'action', 'spawn', '--', *command)

    def popups():
        layers = json.loads(user_command('niri', 'msg', '--json', 'layers', capture=True).stdout)
        return sum(layer['namespace'] == 'dms:notification-popup' for layer in layers)

    def notify(name):
        # Dux keeps critical popups until they close. notify-send --wait prints
        # the invoked action; the subshell marks when the notification closed.
        # Its output goes only to the file, so a notification left open never
        # holds the probe's stdout. Dux drops a copy of a notification seen in
        # the last 5 s, so each body is unique.
        path = Path('/tmp', name)
        path.unlink(missing_ok=True)
        command = '(notify-send --wait --urgency=critical --action=default=Open "$1" "$2"; echo closed) >"$3" 2>&1 &'
        user_command('sh', '-c', command, 'sh', name, os.urandom(8).hex(), str(path))
        return path

    def outcome(path):
        return path.read_text().split() if path.is_file() else []

    user_command('dms', 'ipc', 'call', 'notifications', 'clearAll')
    wait_until('No notification popups', lambda: popups() == 0, timeout=15)
    dismissed = notify('notification-dismiss')
    # Dismiss acts on popups on screen, so wait for one before pressing.
    wait_until('Notification popup', lambda: popups() == 1, timeout=15)
    press('Mod+Alt+Comma')
    wait_until('Mod+Alt+Comma dismissed the notification', lambda: outcome(dismissed) == ['closed'], timeout=15)
    # A closed popup stays on screen while it animates out; let it go so the
    # next count only sees new popups.
    wait_until('No notification popups', lambda: popups() == 0, timeout=15)
    invoked = notify('notification-invoke')
    wait_until('Notification popup', lambda: popups() == 1, timeout=15)
    press('Mod+Ctrl+Comma')
    wait_until('Mod+Ctrl+Comma ran the default action', lambda: outcome(invoked) == ['default', 'closed'], timeout=15)
    wait_until('No notification popups', lambda: popups() == 0, timeout=15)
    cleared = [notify('notification-clear-1'), notify('notification-clear-2')]
    wait_until('Two notification popups', lambda: popups() == 2, timeout=15)
    press('Mod+Shift+Comma')
    wait_until(
        'Mod+Shift+Comma dismissed every notification',
        lambda: all(outcome(path) == ['closed'] for path in cleared),
        timeout=15,
    )
    record('notification-keys', {'dismiss': True, 'invoke_default_action': True, 'dismiss_all': True})


def file_manager_activation():
    # Dux Files must answer org.freedesktop.FileManager1 ("Show in folder").
    # The per-user activator links to dux-files-bin and the session bus prefers
    # it over Nautilus's system file of the same name; dbus-broker logs one
    # expected duplicate-name line for the shadowed file. No misnamed file may
    # remain. Cold activation is observable here, not just in packaging.
    home = Path(pwd.getpwnam('tester').pw_dir)
    link = home / '.local/share/dbus-1/services/org.freedesktop.FileManager1.service'
    assert link.is_symlink(), f'FileManager1 user activator is not a link: {link}'
    assert os.readlink(link) == '/usr/share/dfiles/org.freedesktop.FileManager1.service', os.readlink(link)
    assert not os.path.lexists(home / '.local/share/dbus-1/services/dev.duxlabs.files.FileManager1.service')
    assert not os.path.lexists(Path('/usr/share/dbus-1/services/dev.duxlabs.files.FileManager1.service'))
    nautilus_service = Path('/usr/share/dbus-1/services/org.freedesktop.FileManager1.service')
    assert nautilus_service.is_file() and not nautilus_service.is_symlink(), nautilus_service
    # Cold activation: stop the session service and any lingering owners, so a
    # running dfiles cannot mask a broken activator.
    user_command('systemctl', '--user', 'stop', 'dfiles')
    user_command('sh', '-c', 'pkill -x dfiles || true; pkill -x nautilus || true')

    def unowned():
        return (
            user_command(
                'busctl',
                '--user',
                '--no-pager',
                'call',
                'org.freedesktop.DBus',
                '/org/freedesktop/DBus',
                'org.freedesktop.DBus',
                'NameHasOwner',
                's',
                'org.freedesktop.FileManager1',
                capture=True,
            ).stdout.strip()
            == 'b false'
        )

    wait_until('FileManager1 without an owner', unowned, timeout=30)
    user_command(
        'busctl',
        '--user',
        '--no-pager',
        'call',
        'org.freedesktop.FileManager1',
        '/org/freedesktop/FileManager1',
        'org.freedesktop.FileManager1',
        'ShowFolders',
        'ass',
        '1',
        'file:///tmp',
        '',
        timeout=60,
    )

    def answered_by_dfiles():
        try:
            status = user_command(
                'busctl', '--user', '--no-pager', 'status', 'org.freedesktop.FileManager1', capture=True
            ).stdout
        except subprocess.CalledProcessError:
            return False
        return '/usr/bin/dfiles' in status and 'nautilus' not in status.lower()

    wait_until('FileManager1 activated by Dux Files', answered_by_dfiles, timeout=60)
    status = user_command(
        'busctl', '--user', '--no-pager', 'status', 'org.freedesktop.FileManager1', capture=True
    ).stdout
    assert '/usr/bin/dfiles' in status and 'nautilus' not in status.lower(), status
    ipc('dfiles', 'ui.hide')
    user_command('sh', '-c', 'pkill -x dfiles || true')
    user_command('systemctl', '--user', 'start', 'dfiles')
    wait_until(
        'Dux Files session service restored',
        lambda: user_command('systemctl', '--user', 'is-active', 'dfiles', capture=True).stdout.strip() == 'active',
        timeout=60,
    )
    wait_until(
        'Dux Files owns FileManager1 again', lambda: ipc('dfiles', 'system.fileManager.get')['owned'], timeout=60
    )
    journal = run('journalctl', '-b', '--no-pager', '-o', 'short', stdout=subprocess.PIPE).stdout
    # Nautilus's system file stays installed but the user directory wins, so
    # dbus-broker logs its designed precedence: one duplicate-name line per
    # load naming exactly the shadowed system file. Anything else about
    # FileManager1 is a bug: the misnamed-file warning or a duplicate naming
    # any other file.
    expected = (
        "Ignoring duplicate name 'org.freedesktop.FileManager1' in service file "
        "'/usr/share/dbus-1/services/org.freedesktop.FileManager1.service'"
    )
    duplicates = [line for line in journal.splitlines() if expected in line]
    bad = [
        line
        for line in journal.splitlines()
        if 'FileManager1' in line
        and ('not named after' in line or 'Ignoring duplicate' in line)
        and expected not in line
    ]
    assert not bad, bad
    assert duplicates, expected
    record(
        'file-manager-activation',
        {'activator': os.readlink(link), 'owner': 'dfiles', 'duplicate_lines': duplicates},
    )


def themes():
    evidence = []
    for mode in ('light', 'dark', 'light', 'dark'):
        before = browser_state()
        user_command('dms', 'ipc', 'call', 'theme', mode)

        def propagated():
            current = browser_state()
            if not current or current['scheme'] != mode:
                return False
            if before and before['scheme'] != mode and current['changes'] <= before['changes']:
                return False
            setting = user_command(
                'gsettings', 'get', 'org.gnome.desktop.interface', 'color-scheme', capture=True
            ).stdout.strip()
            allowed = {"'prefer-dark'"} if mode == 'dark' else {"'prefer-light'", "'default'"}
            if setting not in allowed:
                return False
            gtk_theme = user_command(
                'gsettings', 'get', 'org.gnome.desktop.interface', 'gtk-theme', capture=True
            ).stdout.strip()
            if gtk_theme != ("'adw-gtk3-dark'" if mode == 'dark' else "'adw-gtk3'"):
                return False
            portal_value = {"'default'": 0, "'prefer-dark'": 1, "'prefer-light'": 2}[setting]
            portal = user_command(
                'gdbus',
                'call',
                '--session',
                '--dest',
                'org.freedesktop.portal.Desktop',
                '--object-path',
                '/org/freedesktop/portal/desktop',
                '--method',
                'org.freedesktop.portal.Settings.Read',
                'org.freedesktop.appearance',
                'color-scheme',
                capture=True,
            ).stdout
            if not re.search(rf'\buint32 {portal_value}\b', portal):
                return False
            for application in ('dcal', 'dfiles'):
                state = ipc(application, 'system.colorScheme.get')
                if not state.get('available') or state.get('colorScheme') != portal_value:
                    return False
            return current

        evidence.append(wait_until(f'Dux {mode} mode reaching apps and portals', propagated))
        screenshot(f'02-theme-{len(evidence)}-{mode}.png')
    record('theme-evidence', evidence)


def wallpaper():
    session = Path('/home/tester/.local/state/dms/session.json')
    assert session.is_file(), 'Dux first-session state is missing.'
    data = json.loads(session.read_text())
    preset = data.get('materialWallpapers', {}).get('', {}).get('shared', {}).get('preset')
    assert preset == 'bloom', f'First-session wallpaper must be bloom, found {preset!r}.'
    assert not data.get('wallpaperPath'), 'Material wallpaper must be active (empty wallpaperPath).'
    assert not data.get('monitorWallpapers'), 'Fresh user must not have per-monitor overrides.'
    screenshot('02-wallpaper-bloom.png')
    evidence = Path('/run/verify/02-wallpaper-bloom.png')
    width, height = png_dimensions(evidence)
    record(
        'wallpaper',
        {
            'preset': preset,
            'wallpaperPath': data.get('wallpaperPath', ''),
            'width': width,
            'height': height,
            'note': 'Parent visually confirms bloom vs dank in 02-wallpaper-bloom.png; '
            'settings plus a dimensioned render do not assert the visual match in code.',
        },
    )


def account_seeded():
    user = 'dux-seed-check'
    run('sh', '-c', f'userdel -r {shlex.quote(user)} 2>/dev/null || true')
    run('useradd', '-m', '-s', '/bin/bash', user)
    try:
        home = Path(f'/home/{user}')
        session = home / '.local/state/dms/session.json'
        assert json.loads(session.read_text())['materialWallpapers']['']['shared']['preset'] == 'bloom'
        run('runuser', '-u', user, '--', 'niri', 'validate', '--config', str(home / '.config/niri/config.kdl'))
        for name in ('00-arch-niri-dux-lock.json', '00-arch-niri-dux-updates.json'):
            assert (home / '.config/dms/config.d' / name).is_file(), name
        plugin = json.loads((home / '.config/dms/plugin_settings.json').read_text())
        assert plugin.get('archNiriDuxRelease', {}).get('enabled') is True, plugin
        record('account-seeded', {'user': user, 'fresh_account_initialized': True})
    finally:
        run('sh', '-c', f'userdel -r {shlex.quote(user)} 2>/dev/null || true')


BUNDLED_THEMES = {
    'Catppuccin',
    'Tokyo Night',
    'Gruvbox Material',
    'Everforest',
    'Kanagawa',
    'Nord',
    'Rosé Pine',
    'Flexoki',
}


def installed_dux_themes(user):
    """Names Dux's own server lists as installed for an account, with no network."""
    home = Path(f'/home/{user}')
    # Private runtime and temp dirs: the server puts its socket in the first and
    # its registry clone in the second, which the tester may already own in /tmp.
    runtime, tmp = home / '.probe-runtime', home / '.probe-tmp'
    for directory in (runtime, tmp):
        directory.mkdir(mode=0o700)
        shutil.chown(directory, user, user)
    # A fresh network namespace has only a down loopback, so a registry fetch
    # cannot succeed. setpriv, unlike runuser, opens no PAM session, so no user
    # manager outlives the server and blocks userdel.
    server = subprocess.Popen(
        [
            'unshare',
            '--net',
            '--',
            'setpriv',
            f'--reuid={user}',
            f'--regid={user}',
            '--init-groups',
            'env',
            '-i',
            f'HOME={home}',
            f'USER={user}',
            f'XDG_RUNTIME_DIR={runtime}',
            f'TMPDIR={tmp}',
            # No session bus: otherwise the server autolaunches one, which then
            # starts portals under this throwaway account.
            'DBUS_SESSION_BUS_ADDRESS=unix:path=/nonexistent',
            'PATH=/usr/bin',
            'dms',
            'debug-srv',
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        sockets = wait_until(
            'Dux server socket for the new account', lambda: sorted(runtime.rglob('*.sock')), timeout=30
        )
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(60)
            client.connect(str(sockets[0]))
            client.sendall(json.dumps({'id': 1, 'method': 'themes.listInstalled'}).encode() + b'\n')
            stream = client.makefile('r', encoding='utf-8')
            for line in stream:
                reply = json.loads(line)
                if reply.get('id') == 1:
                    break
            else:
                raise AssertionError('Dux server closed without answering themes.listInstalled')
        assert 'error' not in reply, reply
        return sorted(theme['name'] for theme in reply['result'] or [])
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()
        subprocess.run(['pkill', '-KILL', '-u', user], check=False)
        wait_until(
            f'No processes left for {user}',
            lambda: subprocess.run(['pgrep', '-u', user], stdout=subprocess.DEVNULL, check=False).returncode == 1,
        )


def bundled_themes():
    # Negative control: an account made from an empty skel must list none of
    # them, so our skel is what puts them there.
    empty = Path('/tmp/dux-empty-skel')
    empty.mkdir(exist_ok=True)
    accounts = {'dux-theme-check': [], 'dux-theme-control': ['-k', str(empty)]}
    # accounts-daemon logs an export clash (failing the journal gate) when a
    # uid freed moments ago is reused. So both accounts exist at once, and as
    # system accounts (-r, still seeded from skel by -m) they stay clear of the
    # uid account-seeded just freed.
    for user, skel in accounts.items():
        run('sh', '-c', f'userdel -r {shlex.quote(user)} 2>/dev/null || true')
        run('useradd', '-r', '-m', *skel, '-s', '/bin/bash', user)
    try:
        listed = installed_dux_themes('dux-theme-check')
        control = installed_dux_themes('dux-theme-control')
    finally:
        for user in accounts:
            run('userdel', '-r', user)
        empty.rmdir()
    assert set(listed) >= BUNDLED_THEMES, f'Dux lists {listed}, missing {sorted(BUNDLED_THEMES - set(listed))}'
    assert not BUNDLED_THEMES & set(control), f'Control account unexpectedly lists {control}'
    wallpapers = sorted(p.name for p in Path('/usr/share/backgrounds/arch-niri-dux').glob('*.jpg'))
    assert len(wallpapers) == len(BUNDLED_THEMES), wallpapers
    record('bundled-themes', {'offline_listed': listed, 'control_listed': control, 'wallpapers': wallpapers})


def session_path():
    # Exercise compositor command lookup with a disposable local executable.
    account = pwd.getpwnam('tester')
    home = Path(account.pw_dir)
    bindir = home / '.local/bin'
    bindir.mkdir(parents=True, exist_ok=True)
    probe = bindir / 'dux-path-probe'
    probe.write_text('#!/bin/sh\nprintf probe-ok > /tmp/dux-path-probe-marker\n')
    probe.chmod(0o755)
    run('chown', f'{account.pw_name}:{account.pw_gid}', str(bindir), str(probe))
    marker = Path('/tmp/dux-path-probe-marker')
    if marker.is_file():
        marker.unlink()
    try:
        environment = user_command('systemctl', '--user', 'show-environment', capture=True).stdout
        service_path = next(line.removeprefix('PATH=') for line in environment.splitlines() if line.startswith('PATH='))
        assert str(bindir) in service_path.split(':'), f'systemd user PATH lacks {bindir}: {service_path}'
        user_command('bash', '-lc', 'command -v dux-path-probe')
        user_command('niri', 'msg', 'action', 'spawn', '--', 'dux-path-probe')
        wait_until(
            'Niri-spawned ~/.local/bin wrapper',
            lambda: marker.is_file() and marker.read_text() == 'probe-ok',
            timeout=30,
        )
        record(
            'session-path',
            {
                'wrapper': str(probe),
                'systemd_user_path': service_path,
                'niri_spawn_marker': marker.read_text(),
            },
        )
    finally:
        probe.unlink(missing_ok=True)
        marker.unlink(missing_ok=True)


def assert_locked(locked):
    state = user_command('dms', 'ipc', 'call', 'lock', 'isLocked', capture=True).stdout.lower()
    assert str(locked).lower() in state


if __name__ == '__main__':
    dispatch(
        'desktop',
        {
            'desktop': desktop,
            'niri-overrides': niri_overrides,
            'desktop-menu': desktop_menu,
            'screen-recording': screen_recording,
            'menu-search-start': menu_search_start,
            'menu-search-ran': menu_search_ran,
            'emoji-start': emoji_start,
            'emoji-copied': emoji_copied,
            'launch-or-focus': launch_or_focus,
            'greeter': greeter,
            'fonts': fonts,
            'dux-components': dux_components,
            'notification-keys': notification_keys,
            'file-manager-activation': file_manager_activation,
            'themes': themes,
            'wallpaper': wallpaper,
            'account-seeded': account_seeded,
            'bundled-themes': bundled_themes,
            'session-path': session_path,
            'onboarding-screen': lambda: screenshot('02-onboarding.png'),
            'failure-screenshot': lambda: screenshot('failure.png'),
            'lock': lambda: user_command('dms', 'ipc', 'call', 'lock', 'lock'),
            'locked': lambda: assert_locked(True),
            'unlocked': lambda: assert_locked(False),
        },
    )
