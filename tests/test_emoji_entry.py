import json
from pathlib import Path
import runpy
import unittest

ROOT = Path(__file__).resolve().parents[1]
ipc_call = runpy.run_path(str(ROOT / 'desktop/usr/bin/arch-niri-dux-emoji'))['ipc_call']

ENABLE = ['settings', 'openWith', 'plugins']
SET_TRIGGER = ['settings', 'openWith', 'plugin:emojiLauncher']


def route(record, toggle=True):
    return ipc_call(json.dumps({'emojiLauncher': record}), toggle)


class EmojiEntryTests(unittest.TestCase):
    def test_saved_trigger_opens_the_launcher_on_it(self):
        self.assertEqual(route({'enabled': True}), ['spotlight', 'toggleQuery', ':e '])
        self.assertEqual(route({'enabled': True, 'trigger': ';'}, toggle=False), ['spotlight', 'openQuery', '; '])

    def test_trigger_set_on_the_settings_page_opens_the_picker(self):
        # A Trigger edit on the plugin's page saves the trigger and turns
        # noTrigger off together (EmojiLauncherSettings.qml saveValue).
        for before in ({'noTrigger': True}, {'trigger': ''}, {'trigger': 5}):
            with self.subTest(before=before):
                self.assertEqual(route({'enabled': True, **before}), SET_TRIGGER)
                edited = {'enabled': True, **before, 'trigger': ';', 'noTrigger': False}
                self.assertEqual(route(edited), ['spotlight', 'toggleQuery', '; '])

    def test_plugin_off_or_unreadable_settings_offer_the_plugin_switch(self):
        for text in ('', 'not json', 'null', '[]', '{}', '{"emojiLauncher": null}', '{"emojiLauncher": "on"}'):
            with self.subTest(text=text):
                self.assertEqual(ipc_call(text, True), ENABLE)
        self.assertEqual(route({'enabled': False, 'trigger': ';'}), ENABLE)

    def test_no_usable_trigger_opens_the_plugin_settings(self):
        for record in (
            {'enabled': True, 'noTrigger': True},
            {'enabled': True, 'trigger': ''},
            {'enabled': True, 'trigger': '  '},
            {'enabled': True, 'trigger': None},
            {'enabled': True, 'trigger': 5},
        ):
            with self.subTest(record=record):
                self.assertEqual(route(record), SET_TRIGGER)


if __name__ == '__main__':
    unittest.main()
