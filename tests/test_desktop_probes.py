import base64
import socket
import subprocess
import tempfile
import types
from pathlib import Path
import io
import html
import json
import unittest
from unittest.mock import patch


from tools.verification.probes import browser as guest
from tools.verification.probes import desktop
from tools.verification.probes import guest as shared


class DesktopProbeTests(unittest.TestCase):
    def captured_frame(self, state):
        with patch.object(guest.urllib.request, 'urlopen', return_value=self.page(state)):
            return guest.captured_frame()

    def page(self, state):
        return io.StringIO(
            json.dumps(
                [
                    {
                        'url': 'file:///tmp/chromium-smoke.html',
                        'title': 'DUX-VERIFY ' + json.dumps(state),
                    }
                ]
            )
        )

    def test_video_dimensions_and_a_decoded_black_frame_cannot_pass_screen_sharing(self):
        state = {
            'capture': 'passed',
            'frames': 3,
            'width': 1280,
            'height': 800,
            'pixels': {'nonBlack': 0, 'minimum': 0, 'maximum': 0, 'colors': 1},
        }
        self.assertFalse(self.captured_frame(state))
        state['pixels'] = {'nonBlack': 240, 'minimum': 765, 'maximum': 765, 'colors': 1}
        self.assertFalse(self.captured_frame(state))
        state['pixels'] = {'nonBlack': 40, 'minimum': 6, 'maximum': 600, 'colors': 24}
        self.assertEqual(self.captured_frame(state), state)

    def test_chromium_html_escaped_title_is_decoded_before_reading_dom_state(self):
        state = {'scheme': 'dark', 'changes': 2, 'capture': 'idle'}
        response = io.StringIO(
            json.dumps(
                [
                    {
                        'url': 'file:///tmp/chromium-smoke.html',
                        'title': html.escape('DUX-VERIFY ' + json.dumps(state)),
                    }
                ]
            )
        )
        with patch.object(guest.urllib.request, 'urlopen', return_value=response):
            self.assertEqual(guest.browser_state(), state)

    def test_file_dialog_waits_for_the_page_and_floating_chooser_before_screenshot(self):
        pages = iter([io.StringIO('[]'), self.page({'file': 'pending'})])
        listings = iter(
            [
                [],
                [{'app_id': 'dev.duxlabs.files', 'title': 'Open file', 'is_floating': True}],
                [{'app_id': 'dev.duxlabs.files.chooser', 'title': 'Open file', 'is_floating': False}],
                [{'app_id': 'dev.duxlabs.files.chooser', 'title': 'Open file', 'is_floating': True}],
            ]
        )
        image = base64.b64decode(
            'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/a9sAAAAASUVORK5CYII='
        )

        def run(argv, **_kwargs):
            if argv[-1] == 'windows':
                return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(next(listings)))
            Path(argv[-1]).write_bytes(image)
            return subprocess.CompletedProcess(argv, 0)

        with tempfile.TemporaryDirectory() as directory, socket.socket(socket.AF_UNIX) as wayland:
            runtime = Path(directory)
            wayland.bind(str(runtime / 'wayland-0'))
            (runtime / 'niri.test.sock').touch()
            user = types.SimpleNamespace(pw_uid=1000, pw_dir=directory)
            with (
                patch.object(guest.urllib.request, 'urlopen', side_effect=lambda *a, **kw: next(pages)),
                patch.object(shared.time, 'sleep'),
                patch.object(shared.subprocess, 'run', side_effect=run),
                patch.object(shared.pwd, 'getpwnam', return_value=user),
                patch.object(shared, 'Path', return_value=runtime),
                patch.object(shared, 'EVIDENCE', runtime),
            ):
                guest.file_chooser()
            self.assertTrue(shared.png_ready(runtime / '02-file-chooser.png'))
        self.assertEqual(list(pages), [])
        self.assertEqual(list(listings), [])

    def test_file_dialog_cancellation_retries_a_transient_missing_page(self):
        responses = iter([io.StringIO('[]'), self.page({'file': 'pending'}), self.page({'file': 'cancelled'})])
        with (
            patch.object(guest.urllib.request, 'urlopen', side_effect=lambda *a, **kw: next(responses)),
            patch.object(shared.time, 'sleep'),
        ):
            guest.file_chooser_cancelled()
        self.assertEqual(list(responses), [])


if __name__ == '__main__':
    unittest.main()


class FirstRunWindowTests(unittest.TestCase):
    """The Escape that dismisses Dux's first-run window must reach that window."""

    def niri(self, *extra):
        # A tiny Niri: focus moves to the named window; tests remove windows to close them.
        chromium = {'id': 4, 'app_id': 'chromium', 'title': 'DUX-VERIFY - Chromium', 'is_focused': True}
        self.listing = [chromium, *(dict(window, is_focused=False) for window in extra)]
        self.focused = []

        def focus(window_id):
            self.focused.append(window_id)
            for window in self.listing:
                window['is_focused'] = window['id'] == window_id

        clock = iter(range(10_000))
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        for patcher in (
            patch.object(desktop, 'windows', side_effect=lambda: [dict(window) for window in self.listing]),
            patch.object(desktop, 'focus_window', side_effect=focus),
            patch.object(shared.time, 'sleep'),
            patch.object(shared.time, 'monotonic', side_effect=lambda: next(clock)),
            patch.object(shared, 'EVIDENCE', Path(directory.name)),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def dux(self, title, window_id=19):
        return {'id': window_id, 'app_id': 'dev.duxlabs.shell', 'title': title}

    def test_each_first_run_window_is_focused_then_must_close(self):
        for title in ('Welcome', "What's New"):
            with self.subTest(title=title):
                self.niri(self.dux(title))
                desktop.focus_first_run()
                self.assertEqual(self.focused, [19])
                with self.assertRaises(TimeoutError):
                    desktop.first_run_closed()
                self.listing = [window for window in self.listing if window['id'] != 19]
                desktop.first_run_closed()

    def test_no_first_run_window_fails_without_moving_focus(self):
        self.niri()
        with self.assertRaises(TimeoutError):
            desktop.focus_first_run()
        self.assertEqual(self.focused, [])

    def test_unrecognised_dux_window_fails_without_moving_focus(self):
        self.niri(self.dux('Welcome to Dux'))
        with self.assertRaises(TimeoutError):
            desktop.focus_first_run()
        self.assertEqual(self.focused, [])

    def test_two_first_run_windows_fail(self):
        self.niri(self.dux('Welcome'), self.dux("What's New", window_id=20))
        with self.assertRaises(TimeoutError):
            desktop.focus_first_run()

    def test_window_that_never_takes_focus_fails(self):
        self.niri(self.dux('Welcome'))
        desktop.focus_window.side_effect = None
        with self.assertRaises(TimeoutError):
            desktop.focus_first_run()

    def test_closed_check_needs_a_focused_first_run_window(self):
        self.niri()
        with self.assertRaises(FileNotFoundError):
            desktop.first_run_closed()
