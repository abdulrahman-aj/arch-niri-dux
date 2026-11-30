"""OCR and QR capture acceptance: Capture › Text from region and Scan QR code.

Each read has a negative control: a region with no text, and text with no QR code.
"""

import subprocess
import time
from tools.verification.payload import probe


def wait_text(vm, name, phrase, timeout=30):
    deadline = time.monotonic() + timeout
    while True:
        # QMP screendumps have no surface under VirGL; Niri's own screenshot always works.
        probe(vm, 'guest', 'screenshot', f'{name}.png')
        path = vm.directory / f'{name}.png'
        text = subprocess.check_output(['tesseract', str(path), 'stdout'], text=True, stderr=subprocess.DEVNULL)
        text = ' '.join(text.lower().split())
        if phrase in text:
            path.with_suffix('.txt').write_text(text + '\n')
            return
        if time.monotonic() > deadline:
            raise TimeoutError(f'{name}: {phrase!r} never showed on screen; it read: {text[-400:]!r}')
        time.sleep(0.5)


def capture(vm, kind, region, expected, notice):
    probe(vm, 'capture', 'start', kind, region)
    vm.chord('ret')
    probe(vm, 'capture', 'finished', kind, expected)
    wait_text(vm, f'capture-{kind}-{expected}', notice)


def verify(vm, passed):
    try:
        probe(vm, 'capture', 'show', 'text')
        capture(vm, 'text', 'all', 'found', 'text copied')
        capture(vm, 'text', 'corner', 'none', 'no text found')
        passed('Text from region copied the on-screen sentence and reported a region without text')
        capture(vm, 'qr', 'all', 'none', 'no qr code found')
        probe(vm, 'capture', 'show', 'qr')
        capture(vm, 'qr', 'all', 'found', 'qr code copied')
        passed('Scan QR code copied the on-screen code and reported text without one')
    finally:
        probe(vm, 'capture', 'close')
