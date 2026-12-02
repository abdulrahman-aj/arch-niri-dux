from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from tools.verification.login import click_screen_text

HEADER = 'level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext'


def word(block, number, left, text):
    return f'5\t1\t{block}\t1\t1\t{number}\t{left}\t219\t40\t12\t92\t{text}'


class ClickScreenTextTest(unittest.TestCase):
    def test_finds_phrase_after_word_starting_with_quote(self):
        # Seen with Chromium filling the screen: OCR read the address bar's
        # File chip as '"@File', which must not swallow the words after it.
        tsv = '\n'.join([HEADER, word(1, 1, 130, '"@File'), word(2, 1, 775, 'Entire'), word(2, 2, 823, 'Screen')])
        clicks = []

        class VM:
            def click(self, x, y):
                clicks.append((x * 1280, y * 800))

        with tempfile.TemporaryDirectory() as temporary:
            screenshot = Path(temporary) / 'screen.png'
            screenshot.write_bytes(b'\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR' + struct.pack('>II', 1280, 800))
            with patch('tools.verification.login.subprocess.check_output', return_value=tsv + '\n'):
                found = click_screen_text(VM(), screenshot, 'Entire screen')
        self.assertTrue(found)
        self.assertEqual(clicks, [(819.0, 225.0)])


if __name__ == '__main__':
    unittest.main()
