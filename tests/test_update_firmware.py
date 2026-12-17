"""The firmware flow may reach fwupdmgr only from a terminal.

Without one, fwupdmgr skips its questions and installs every update it finds,
so a piped or scripted run would flash firmware the user never accepted.
"""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from tests.fake_commands import mark

ROOT = Path(__file__).resolve().parents[1]
FLOW = ROOT / 'desktop/usr/bin/arch-niri-dux-update-firmware'


class UpdateFirmwareTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        directory = Path(temporary.name)
        fake = directory / 'fwupdmgr'
        fake.write_text('#!/bin/sh\nexit 0\n')
        fake.chmod(0o755)
        self.ran = mark(fake, directory / 'fwupdmgr-ran')
        self.env = {**os.environ, 'PATH': f'{directory}:{os.environ["PATH"]}'}

    def test_refuses_without_a_terminal(self):
        result = subprocess.run(
            ['bash', str(FLOW)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            env=self.env,
            timeout=30,
            check=False,
            start_new_session=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.ran.exists(), 'fwupdmgr ran without a terminal')

    def test_refuses_when_output_is_piped(self):
        # `... | tee log` keeps a terminal on stdin; fwupdmgr still skips its questions.
        controller, terminal = os.openpty()
        # A queued keypress lets a flow that wrongly proceeds finish, so it fails here rather than timing out.
        os.write(controller, b'x')
        try:
            result = subprocess.run(
                ['bash', str(FLOW)],
                stdin=terminal,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                env=self.env,
                timeout=30,
                check=False,
                start_new_session=True,
            )
        finally:
            os.close(terminal)
            os.close(controller)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.ran.exists(), 'fwupdmgr ran with its output piped')

    def test_runs_fwupdmgr_in_a_terminal(self):
        # Control: the same fake is reached when a terminal is present.
        controller, terminal = os.openpty()
        try:
            process = subprocess.Popen(
                ['bash', str(FLOW)],
                stdin=terminal,
                stdout=terminal,
                stderr=terminal,
                env=self.env,
                start_new_session=True,
            )
            os.close(terminal)
            terminal = None
            os.write(controller, b'x')  # the closing keypress
            self.assertEqual(process.wait(timeout=30), 0)
        finally:
            if terminal is not None:
                os.close(terminal)
            os.close(controller)
        self.assertTrue(self.ran.exists(), 'fwupdmgr never ran in a terminal')


if __name__ == '__main__':
    unittest.main()
