"""arch-niri-dux-launch-or-focus's choice of window over fake niri, xdg-mime and gtk-launch."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'desktop/usr/bin/arch-niri-dux-launch-or-focus'
# niri lists $FAKE_WINDOWS; the window focused or the app launched lands in $FAKES/ran.
FAKES = {
    'xdg-mime': 'echo dev.duxlabs.files.desktop',
    'niri': '[[ $2 == --json ]] && exec printf "%s" "$FAKE_WINDOWS"; echo "focus ${!#}" >"$FAKES/ran"',
    'gtk-launch': 'echo "launch $1" >"$FAKES/ran"',
}

FOCUS_4 = ('focus', '4')
LAUNCH = ('launch', 'dev.duxlabs.files.desktop')


def window(window_id, title, floating=False, focused_at=0, app_id='dev.duxlabs.files'):
    return {
        'id': window_id,
        'app_id': app_id,
        'title': title,
        'is_floating': floating,
        'focus_timestamp': {'secs': focused_at, 'nanos': 0},
    }


class LaunchOrFocusTest(unittest.TestCase):
    def run_chord(self, *windows):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            for name, body in FAKES.items():
                path = directory / name
                path.write_text(f'#!/bin/bash\n{body}\n')
                path.chmod(0o755)
            env = {
                **os.environ,
                'PATH': f'{directory}{os.pathsep}{os.environ["PATH"]}',
                'FAKES': temporary,
                'FAKE_WINDOWS': json.dumps(windows),
            }
            subprocess.run([sys.executable, str(SCRIPT), 'inode/directory'], env=env, check=True, timeout=10)
            return tuple((directory / 'ran').read_text().split())

    def test_focuses_a_floated_main_window(self):
        self.assertEqual(self.run_chord(window(4, 'Home', floating=True)), FOCUS_4)

    def test_skips_another_apps_file_dialog(self):
        ran = self.run_chord(window(4, 'Home', focused_at=1), window(5, 'Open File', floating=True, focused_at=2))
        self.assertEqual(ran, FOCUS_4)
        self.assertEqual(self.run_chord(window(5, 'Save As', floating=True)), LAUNCH)

    def test_focuses_the_most_recent_of_several_windows(self):
        ran = self.run_chord(window(4, 'Home', focused_at=2), window(6, 'Music', focused_at=9), window(5, 'Docs'))
        self.assertEqual(ran, ('focus', '6'))

    def test_launches_without_a_window_of_the_app(self):
        ran = self.run_chord(window(3, 'Home', app_id='chromium'))
        self.assertEqual(ran, LAUNCH)


if __name__ == '__main__':
    unittest.main()
