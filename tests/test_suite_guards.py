"""An inherited GIT_DIR never lets the suite touch the repo it names."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class InheritedGitDirTests(unittest.TestCase):
    def test_temporary_repo_tests_leave_the_inherited_repo_alone(self):
        with tempfile.TemporaryDirectory() as temp:
            victim = Path(temp) / 'victim.git'
            subprocess.run(['git', 'init', '--quiet', '--bare', str(victim)], check=True)

            def state():
                listing = ['git', '--git-dir', str(victim)]
                config = subprocess.check_output([*listing, 'config', '--local', '--list'], text=True)
                refs = subprocess.check_output([*listing, 'for-each-ref'], text=True)
                return config, refs, (victim / 'index').exists()

            before = state()
            # What a `git rebase --exec` step would inherit. This module commits in a temp repo
            # and runs code under test that calls git.
            poisoned = os.environ | {'GIT_DIR': str(victim), 'GIT_WORK_TREE': temp, 'GIT_INDEX_FILE': f'{victim}/index'}
            result = subprocess.run(
                [sys.executable, '-m', 'unittest', 'tests.test_checkout_evidence'],
                cwd=ROOT,
                env=poisoned,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(state(), before)


if __name__ == '__main__':
    unittest.main()
