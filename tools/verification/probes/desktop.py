"""Desktop acceptance behavior."""

import json
import os
from pathlib import Path
import pwd
import re
import shlex
import shutil
import subprocess
from . import dispatch, guest
from .guest import record, wait_until, run, user_command, ipc, windows, focus_window, screenshot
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
            'alt_f4_inherited': True,
            'tracked_override_link_preserved': True,
        },
    )


def keyboard_repeat():
    # Niri's own default (600 ms, 25/s) feels sluggish; Dux writes the seeded
    # values into dms/input.kdl at startup, so check what Dux loaded.
    expected = {'keyboardRepeatDelay': 250, 'keyboardRepeatRate': 40}

    def loaded():
        try:
            return {
                key: json.loads(
                    user_command('dms', 'ipc', 'call', 'settings', 'get', key, capture=True, timeout=2).stdout
                )
                for key in expected
            }
        except (subprocess.TimeoutExpired, json.JSONDecodeError):
            return None

    settings = wait_until('Dux keyboard settings loaded', loaded, timeout=60)
    assert settings == expected, settings

    # Dux loads settings and detects Niri asynchronously; check the values
    # reached the input config Niri reads, not only Dux's memory.
    def generated():
        try:
            text = Path('/home/tester/.config/niri/dms/input.kdl').read_text()
        except FileNotFoundError:
            return None
        values = dict(re.findall(r'^\s*(repeat-delay|repeat-rate)\s+(\d+)', text, re.MULTILINE))
        return values if values == {'repeat-delay': '250', 'repeat-rate': '40'} else None

    niri = wait_until('Niri input config with the seeded repeat', generated, timeout=60)
    record('keyboard-repeat', {'dux': settings, 'niri': niri})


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
    niri_overrides()
    keyboard_repeat()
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
        'dux-qt-runtime',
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
        for name in ('00-arch-niri-dux-lock.json', '00-arch-niri-dux-updates.json', '00-arch-niri-dux-keyboard.json'):
            assert (home / '.config/dms/config.d' / name).is_file(), name
        plugin = json.loads((home / '.config/dms/plugin_settings.json').read_text())
        assert plugin.get('archNiriDuxRelease', {}).get('enabled') is True, plugin
        record('account-seeded', {'user': user, 'fresh_account_initialized': True})
    finally:
        run('sh', '-c', f'userdel -r {shlex.quote(user)} 2>/dev/null || true')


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


# A new account usually gets Welcome, but Dux 2.2 writes settings.json while
# starting and sometimes before its first-launch check reads it; that check then
# takes the account for an upgraded one and shows What's New instead.
FIRST_RUN_TITLES = ('Welcome', "What's New")


def single_first_run_window():
    found = [
        window
        for window in windows()
        if window.get('app_id') == 'dev.duxlabs.shell' and window.get('title') in FIRST_RUN_TITLES
    ]
    return found[0] if len(found) == 1 else None


def focus_first_run():
    # Escape reaches whichever window has focus, so it must be this one.
    window = wait_until('One Dux first-run window', single_first_run_window, timeout=60)
    focus_window(window['id'])
    wait_until(
        'Dux first-run window focus',
        lambda: any(other['id'] == window['id'] and other['is_focused'] for other in windows()),
        timeout=10,
    )
    record('first-run-window', {'id': window['id'], 'title': window['title']})


def first_run_closed():
    window = json.loads((guest.EVIDENCE / 'first-run-window.json').read_text())
    wait_until(
        f'Dux {window["title"]} window closed',
        lambda: all(other['id'] != window['id'] for other in windows()),
        timeout=10,
    )


def wait_locked(locked):
    # Dux 2.2 animates the lock in and only then reports it; unlock also takes a moment.
    expected = str(locked).lower()
    wait_until(
        f'Dux lock state {expected}',
        lambda: user_command('dms', 'ipc', 'call', 'lock', 'isLocked', capture=True).stdout.strip().lower() == expected,
        timeout=30,
    )


if __name__ == '__main__':
    dispatch(
        'desktop',
        {
            'desktop': desktop,
            'niri-overrides': niri_overrides,
            'greeter': greeter,
            'fonts': fonts,
            'dux-components': dux_components,
            'file-manager-activation': file_manager_activation,
            'themes': themes,
            'wallpaper': wallpaper,
            'account-seeded': account_seeded,
            'session-path': session_path,
            'onboarding-screen': lambda: screenshot('02-onboarding.png'),
            'focus-first-run': focus_first_run,
            'first-run-closed': first_run_closed,
            'failure-screenshot': lambda: screenshot('failure.png'),
            'lock': lambda: user_command('dms', 'ipc', 'call', 'lock', 'lock'),
            'locked': lambda: wait_locked(True),
            'unlocked': lambda: wait_locked(False),
        },
    )
