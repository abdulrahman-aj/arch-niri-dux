"""Run the real CLI guards in fresh interpreters before VM work."""

from pathlib import Path
import subprocess
import sys
from textwrap import dedent
import unittest


class ScenarioEntrypointTests(unittest.TestCase):
    def test_dispatch_reaches_the_matching_scenario(self):
        # Mode-mismatched flags still parse, so each scenario rejects them with
        # its own error only when the CLI dispatched to the real run_*.
        # verify_alongside has no cheap case (run_alongside creates a disk
        # first); any edit to it triggers the real alongside runs, and qualify
        # fails a run that exits 0 without writing SUCCESS.
        cases = [
            ('session', ['--kernel-package', 'extra.pkg.tar.zst'], '--kernel-package needs --fixture.'),
            ('session', ['--fixture', '--slow'], '--slow is for full runs'),
            (
                'verify_release',
                ['--tag', 'v0.3.2-1', '--repository-url', 'not a url'],
                '--repository-url must be an HTTP(S) URL',
            ),
            ('verify_hibernate', ['--directory', 'accepted'], 'Run full make verify first'),
        ]
        program = dedent("""\
            import runpy
            import sys

            cli = sys.argv[1]
            sys.argv = [cli, *sys.argv[2:]]
            runpy.run_module('tools.verification.' + cli, run_name='__main__')
            """)
        for cli, arguments, message in cases:
            with self.subTest(cli=cli, arguments=arguments):
                result = subprocess.run(
                    [sys.executable, '-c', program, cli, *arguments],
                    cwd=Path(__file__).resolve().parents[1],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(result.returncode, 2)
                self.assertIn(message, result.stderr)
