import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import tray_app


class NoTrayTests(unittest.TestCase):
    def test_without_tray_the_panel_opens_and_closing_it_quits(self):
        controller = mock.Mock(tray=None)
        app = mock.Mock()
        self.assertTrue(tray_app.show_when_no_tray(controller, app))
        app.setQuitOnLastWindowClosed.assert_called_once_with(True)
        controller.show_panel.assert_called_once_with()

    def test_with_tray_nothing_changes(self):
        controller = mock.Mock(tray=object())
        app = mock.Mock()
        self.assertFalse(tray_app.show_when_no_tray(controller, app))
        app.setQuitOnLastWindowClosed.assert_not_called()
        controller.show_panel.assert_not_called()


if __name__ == '__main__':
    unittest.main()
