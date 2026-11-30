"""Acceptance stages continue past independent failures and stop where later stages cannot run."""

import unittest

from tools.verification.stages import run_stages


class StubVM:
    """A live guest whose serial console still answers."""

    class process:
        @staticmethod
        def poll():
            return None

    def command(self, script, timeout=120):
        return ''


def fail(_vm, _passed):
    raise TimeoutError('boom')


class RunStagesTests(unittest.TestCase):
    def test_continues_past_independent_failure(self):
        ran = []
        stages = [('a', lambda _vm, _p: ran.append('a')), ('b', fail), ('c', lambda _vm, _p: ran.append('c'))]
        failures, skipped = run_stages(StubVM(), lambda m: None, stages)
        self.assertEqual(list(failures), ['b'])
        self.assertEqual(skipped, [])
        self.assertEqual(ran, ['a', 'c'])

    def test_boot_desktop_or_suspend_failure_stops_the_run_while_the_guest_answers(self):
        # Later stages need the desktop and the evidence share. Suspend can
        # fail with the serial console alive but the share unusable (#168).
        ran = []
        for name in ('boot', 'desktop', 'suspend'):
            with self.subTest(stage=name):
                stages = [(name, fail), ('later', lambda _vm, _p: ran.append('later'))]
                failures, skipped = run_stages(StubVM(), lambda m: None, stages)
                self.assertEqual(list(failures), [name])
                self.assertEqual(skipped, ['later'])
        self.assertEqual(ran, [])
