"""arch-niri-dux-launch-or-focus's choice of window over fake niri, xdg-mime, gtk-launch and dfiles."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'desktop/usr/bin/arch-niri-dux-launch-or-focus'
# xdg-mime answers $FAKE_DEFAULT and niri lists $FAKE_WINDOWS; the window
# focused, the app launched, or Dux Files asked to show lands in $FAKES/ran.
FAKES = {
    'xdg-mime': 'echo "$FAKE_DEFAULT"',
    'niri': '[[ $2 == --json ]] && exec printf "%s" "$FAKE_WINDOWS"; echo "focus ${!#}" >"$FAKES/ran"',
    'gtk-launch': 'echo "launch $1" >"$FAKES/ran"',
    'dfiles': 'echo "files $1" >"$FAKES/ran"',
}
BROWSER = 'chromium.desktop'


def window(window_id, title, floating=False, focused_at=0, app_id='chromium'):
    return {
        'id': window_id,
        'app_id': app_id,
        'title': title,
        'is_floating': floating,
        'focus_timestamp': {'secs': focused_at, 'nanos': 0},
    }


class LaunchOrFocusTest(unittest.TestCase):
    def run_chord(self, default, *windows):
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
                'FAKE_DEFAULT': default,
                'FAKE_WINDOWS': json.dumps(windows),
            }
            subprocess.run([sys.executable, str(SCRIPT), 'x-scheme-handler/https'], env=env, check=True, timeout=10)
            return tuple((directory / 'ran').read_text().split())

    def test_focuses_a_floated_window_whatever_its_title(self):
        for title in ('Example', 'OpenAI', 'Save the date'):
            with self.subTest(title=title):
                self.assertEqual(self.run_chord(BROWSER, window(4, title, floating=True)), ('focus', '4'))

    def test_focuses_the_most_recent_of_several_windows(self):
        windows = (window(4, 'A', focused_at=2), window(6, 'B', focused_at=9), window(5, 'C'))
        self.assertEqual(self.run_chord(BROWSER, *windows), ('focus', '6'))

    def test_launches_without_a_window_of_the_app(self):
        ran = self.run_chord(BROWSER, window(3, 'Home', app_id='dev.duxlabs.files'))
        self.assertEqual(ran, ('launch', BROWSER))

    def test_dux_files_picks_its_own_main_window(self):
        # Its file dialogs look like main windows to niri; a floated main
        # window named "Open Source" once launched a second window.
        files = window(4, 'Open Source', floating=True, app_id='dev.duxlabs.files')
        self.assertEqual(self.run_chord('dev.duxlabs.files.desktop', files), ('files', 'show'))


if __name__ == '__main__':
    unittest.main()
