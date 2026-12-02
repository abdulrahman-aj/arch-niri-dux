"""OCR and QR capture acceptance: Capture › Text from region and Scan QR code.

Each read has a negative control: a region with no text, and text with no QR code.
The QR code is confirmed with Ctrl+C too: in --stdout mode, Dux 2.1.2's picker
copies the image itself on Ctrl+C, which would put a picture of a 2FA code in
clipboard history.
"""

from tools.verification.payload import probe


def capture(vm, kind, region, expected, summary, *keys):
    keys = keys or ('ret',)
    probe(vm, 'capture', 'start', kind, region)
    vm.chord(*keys)
    key = '-'.join(keys)
    probe(vm, 'capture', 'finished', kind, expected, summary, key)
    # Evidence only; the guest checked the notification on the bus.
    probe(vm, 'guest', 'screenshot', f'capture-{kind}-{expected}-{key}.png')


def verify(vm, passed):
    try:
        probe(vm, 'capture', 'show', 'text')
        capture(vm, 'text', 'all', 'found', 'Text copied')
        capture(vm, 'text', 'corner', 'none', 'No text found')
        passed('Text from region copied the on-screen sentence and reported a region without text')
        capture(vm, 'qr', 'all', 'none', 'No QR code found')
        probe(vm, 'capture', 'show', 'qr')
        capture(vm, 'qr', 'all', 'found', 'QR code copied')
        capture(vm, 'qr', 'all', 'found', 'QR code copied', 'ctrl', 'c')
        passed('Scan QR code copied the on-screen code, confirmed with Enter or Ctrl+C, and reported text without one')
    finally:
        probe(vm, 'capture', 'close')
