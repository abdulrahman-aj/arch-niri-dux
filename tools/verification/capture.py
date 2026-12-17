"""OCR and QR capture acceptance: Capture › Text from region and Scan QR code.

Each read has a negative control: a region with no text, and text with no QR code.
"""

from tools.verification.payload import probe


def capture(vm, kind, region, expected, summary):
    probe(vm, 'capture', 'start', kind, region)
    vm.chord('ret')
    probe(vm, 'capture', 'finished', kind, expected, summary)
    # Evidence only; the guest checked the notification on the bus.
    probe(vm, 'guest', 'screenshot', f'capture-{kind}-{expected}.png')


def verify(vm, passed):
    try:
        probe(vm, 'capture', 'show', 'text')
        capture(vm, 'text', 'all', 'found', 'Text copied')
        capture(vm, 'text', 'corner', 'none', 'No text found')
        passed('Text from region copied the on-screen sentence and reported a region without text')
        capture(vm, 'qr', 'all', 'none', 'No QR code found')
        probe(vm, 'capture', 'show', 'qr')
        capture(vm, 'qr', 'all', 'found', 'QR code copied')
        passed('Scan QR code copied the on-screen code and reported text without one')
    finally:
        probe(vm, 'capture', 'close')
