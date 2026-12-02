"""arch-niri-dux-capture's outcomes over fake picker, OCR, QR and clipboard commands."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CAPTURE = ROOT / 'desktop/usr/bin/arch-niri-dux-capture'
# Each fake reads its behavior from FAKE_* variables and leaves its effect in $FAKES.
FAKES = {
    'dms': """
if [[ $1 == notify ]]; then
    shift 6
    printf '%s\\n' "$1" >>"$FAKES/notifications"
else
    printf '%s' "${FAKE_REGION-0,0 100x100}"
fi
""",
    'grim': 'printf png >"${!#}"',
    'tesseract': 'printf "%s" "$FAKE_TEXT"; exit "${FAKE_TESSERACT_STATUS:-0}"',
    'zbarimg': 'printf "%s" "$FAKE_CODE"; exit "${FAKE_ZBAR_STATUS:-0}"',
    'wl-copy': '((${FAKE_COPY_STATUS:-0} == 0)) || exit "$FAKE_COPY_STATUS"; cat >"$FAKES/clipboard"',
}


class CaptureTest(unittest.TestCase):
    def capture(self, kind, **fake):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            for name, body in FAKES.items():
                path = directory / name
                path.write_text(f'#!/bin/bash\n{body}\n')
                path.chmod(0o755)
            env = {
                **os.environ,
                'PATH': f'{directory}{os.pathsep}{os.environ["PATH"]}',
                'XDG_RUNTIME_DIR': temporary,
                'FAKES': temporary,
                **{f'FAKE_{key.upper()}': str(value) for key, value in fake.items()},
            }
            result = subprocess.run(['bash', str(CAPTURE), kind], env=env, check=False, timeout=10)
            notifications = directory / 'notifications'
            clipboard = directory / 'clipboard'
            return (
                result.returncode,
                notifications.read_text().splitlines() if notifications.exists() else [],
                clipboard.read_text() if clipboard.exists() else None,
            )

    def test_text_is_copied_and_announced(self):
        status, notifications, clipboard = self.capture('text', text='Dux reads this')
        self.assertEqual((status, notifications, clipboard), (0, ['Text copied'], 'Dux reads this'))

    def test_failed_copy_is_not_announced_as_copied(self):
        for kind, fake in (('text', {'text': 'Dux reads this'}), ('qr', {'code': 'otpauth://x'})):
            with self.subTest(kind=kind):
                status, notifications, _ = self.capture(kind, copy_status=1, **fake)
                self.assertEqual(status, 1)
                self.assertEqual(len(notifications), 1)
                self.assertNotIn('copied', notifications[0])

    def test_decoder_failure_is_not_reported_as_nothing_found(self):
        for kind, fake, nothing in (
            ('text', {'tesseract_status': 1}, 'No text found'),
            ('qr', {'zbar_status': 1}, 'No QR code found'),
        ):
            with self.subTest(kind=kind):
                status, notifications, clipboard = self.capture(kind, **fake)
                self.assertEqual((status, clipboard), (1, None))
                self.assertEqual(len(notifications), 1)
                self.assertNotEqual(notifications[0], nothing)

    def test_no_qr_code_leaves_the_clipboard_alone(self):
        status, notifications, clipboard = self.capture('qr', zbar_status=4)
        self.assertEqual((status, notifications, clipboard), (1, ['No QR code found'], None))

    def test_cancelled_pick_does_nothing(self):
        status, notifications, clipboard = self.capture('qr', region='', code='otpauth://x')
        self.assertEqual((status, notifications, clipboard), (0, [], None))


if __name__ == '__main__':
    unittest.main()
