"""OCR and QR capture acceptance behavior.

A maximized window shows known text or a known QR code, the picker's saved
last region is seeded, and the host confirms the pick with Enter or Ctrl+C, as a
user would.
"""

import json
from pathlib import Path
import subprocess
import sys
import time
from . import dispatch
from .guest import record, screenshot, user_command, wait_until, windows

TEXT = 'Dux reads this sentence'
QR = 'https://example.com/dux-verify-qr'
APP_ID = 'verify-capture'
STATUS = Path('/tmp/verify-capture.status')
SENTINEL = 'verify-capture-clipboard-sentinel'
STATE = Path('/home/tester/.cache/dms/screenshot-state.json')
# The tester's own picker state is saved once, in their private runtime
# directory, and put back by close(). Only tester touches either file. A
# failed save stops the probe before the seed overwrites the state, and the
# saved marker goes only after a restore succeeds.
SAVE_STATE = (
    'set -e; cd "$XDG_RUNTIME_DIR"; [ -e verify-capture-saved ] && exit 0; rm -f verify-capture-state; '
    'if [ -e "$0" ]; then cp "$0" verify-capture-state; fi; touch verify-capture-saved'
)
RESTORE_STATE = (
    'set -e; cd "$XDG_RUNTIME_DIR"; [ -e verify-capture-saved ] || exit 0; '
    'if [ -e verify-capture-state ]; then mv verify-capture-state "$0"; else rm -f "$0"; fi; rm verify-capture-saved'
)
NOTIFY_LOG = Path('/tmp/verify-capture-notify.log')
NOTIFY_MATCH = "interface='org.freedesktop.Notifications',member='Notify'"


def output_size():
    output = json.loads(user_command('niri', 'msg', '--json', 'focused-output', capture=True).stdout)
    return output['logical']['width'], output['logical']['height']


def show(kind):
    """Show TEXT in a terminal, or QR in an image viewer, across the screen."""
    close()
    if kind == 'text':
        command = [
            'alacritty',
            '--class',
            APP_ID,
            '-o',
            'font.size=28',
            '-e',
            'sh',
            '-c',
            'echo "$0"; exec sleep infinity',
            TEXT,
        ]
        match = APP_ID
    else:
        image = Path('/tmp/verify-capture-qr.png')
        user_command('dms', 'qr', '--no-render', '--module-size', '12', '-o', str(image), QR)
        command = ['loupe', str(image)]
        match = 'org.gnome.Loupe'
    user_command('niri', 'msg', 'action', 'spawn', '--', *command)
    window = wait_until('Capture sample window', lambda: next((w for w in windows() if w.get('app_id') == match), None))
    user_command('niri', 'msg', 'action', 'focus-window', '--id', str(window['id']))
    # Maximized, not fullscreen: Niri draws a fullscreen window over Dux's notifications.
    user_command('niri', 'msg', 'action', 'maximize-column')
    width, _ = output_size()

    def wide():
        current = next((w for w in windows() if w['id'] == window['id']), None)
        assert current is not None, 'The capture sample window closed.'
        return current['layout']['window_size'][0] >= width * 0.9

    wait_until('Capture sample maximized', wide, timeout=15)
    # Let the resize animation finish before anything is captured.
    time.sleep(1.5)


def close():
    # Also a picker a failed step left open: it holds the keyboard.
    stop_monitor()
    pattern = f'^alacritty --class {APP_ID}|^loupe /tmp/verify-capture|arch-niri-dux-capture|^dms screenshot region'
    subprocess.run(['pkill', '-u', 'tester', '-f', pattern], check=False)
    user_command('sh', '-c', RESTORE_STATE, str(STATE))


def write_state(text):
    # As tester: the file sits in the user's own cache.
    user_command('sh', '-c', 'mkdir -p "${0%/*}" && printf %s "$1" >"$0"', str(STATE), text)


def picker_open():
    layers = json.loads(user_command('niri', 'msg', '--json', 'layers', capture=True).stdout)
    return any(layer['namespace'] == 'dms-screenshot' for layer in layers)


def start(kind, region):
    """Seed the picker's last region (whole screen, or a blank patch of the sample) and start a capture."""
    width, height = output_size()
    if region == 'all':
        box = {'x': 0, 'y': 0, 'width': width, 'height': height}
    else:
        # Inside the window, clear of its border and of notifications:
        # tesseract reads a stray border stroke as a letter.
        box = {'x': width // 2, 'y': height // 2, 'width': width // 4, 'height': height // 4}
    user_command('sh', '-c', SAVE_STATE, str(STATE))
    write_state(json.dumps({'last_region': box}))
    STATUS.unlink(missing_ok=True)
    capture = 'arch-niri-dux-capture "$0"; echo $? >"$1"'
    user_command('niri', 'msg', 'action', 'spawn', '--', 'sh', '-c', capture, kind, str(STATUS))
    # Enter reaches the picker only once its keyboard-exclusive layer is mapped.
    wait_until('Region picker open', picker_open)
    screenshot(f'capture-{kind}-{region}-region.png')
    # After the screenshot: Niri copies screenshots to the clipboard too.
    user_command('wl-copy', SENTINEL)
    # Notifications are read off the bus: popups come and go, and each probe
    # screenshot raises one of Niri's own.
    stop_monitor()
    NOTIFY_LOG.unlink(missing_ok=True)
    user_command('sh', '-c', 'dbus-monitor "$1" >"$0" 2>&1 &', str(NOTIFY_LOG), NOTIFY_MATCH)
    wait_until('Notification monitor listening', lambda: NOTIFY_LOG.is_file() and NOTIFY_LOG.stat().st_size > 0)


def stop_monitor():
    subprocess.run(
        ['pkill', '-u', 'tester', '-f', '^dbus-monitor interface=.org.freedesktop.Notifications'], check=False
    )


def finished(kind, expected, summary, key):
    status = int(wait_until('Capture finished', lambda: STATUS.is_file() and STATUS.read_text().strip(), timeout=60))
    wait_until(f'Notification {summary!r}', lambda: f'string "{summary}"' in NOTIFY_LOG.read_text(), timeout=10)
    stop_monitor()
    clipboard = user_command('wl-paste', '--no-newline', capture=True).stdout
    found = (TEXT if kind == 'text' else QR) in ' '.join(clipboard.split())
    if expected == 'found':
        assert status == 0 and found, (status, clipboard)
    else:
        assert status == 1 and clipboard == SENTINEL, (status, clipboard)
    record(f'capture-{kind}-{expected}-{key}', {'status': status, 'clipboard': clipboard, 'notification': summary})


if __name__ == '__main__':
    dispatch(
        'capture',
        {
            'show': lambda: show(sys.argv[2]),
            'close': close,
            'start': lambda: start(sys.argv[2], sys.argv[3]),
            'finished': lambda: finished(*sys.argv[2:6]),
        },
    )
