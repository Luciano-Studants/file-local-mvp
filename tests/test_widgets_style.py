import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

import formtools
import theme
from form_options import FormOptions
from radial_menu import RadialMenu, RadialAction
from widgets import Combo, DurationInput


class StyleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_duration_input_converts_units_and_always_returns_seconds(self):
        box = DurationInput(90, 0, 86_400)
        self.assertEqual(box.value(), 90)
        box.unit.setCurrentIndex(1)
        self.assertAlmostEqual(box.spin.value(), 1.5)
        self.assertEqual(box.value(), 90)
        box.spin.setValue(2)
        self.assertEqual(box.value(), 120)
        box.unit.setCurrentIndex(0)
        self.assertEqual(box.value(), 120)
        box.setValue(10_000_000)
        self.assertEqual(box.value(), 86_400)

    def test_video_time_fields_offer_minutes_but_short_ones_do_not(self):
        form = FormOptions()
        form.set_tool(next(tool for tool in formtools.TOOLS if tool.target == formtools.VIDEO_CUT))
        self.assertIsInstance(form.inputs['video_start'], DurationInput)
        form.set_tool(next(tool for tool in formtools.TOOLS if tool.target == formtools.VIDEO_GIF))
        self.assertNotIsInstance(form.inputs['video_length'], DurationInput)   # GIF: no máximo 30 s
        self.assertEqual(form.values()['video_length'], 5)

    @unittest.skipIf(sys.platform == 'win32', 'No Windows o Qt não expõe estes sinalizadores na janela da lista; conferir à mão (docs/LABORATORIOS.md).')
    def test_combo_popup_has_no_native_frame_or_shadow(self):
        combo = Combo()
        popup = combo.popup_container()
        self.assertTrue(popup.windowFlags() & Qt.WindowType.NoDropShadowWindowHint)
        self.assertTrue(popup.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground))

    def test_radial_menu_has_no_native_shadow(self):
        menu = RadialMenu('a.png', [RadialAction('Um', '__a__', 'x')], lambda action: None)
        self.assertTrue(menu.windowFlags() & Qt.WindowType.NoDropShadowWindowHint)

    def test_stylesheet_styles_selectors(self):
        sheet = theme.panel_stylesheet()
        for needle in ('QComboBox::drop-down', 'QComboBox QAbstractItemView', 'QDoubleSpinBox'):
            self.assertIn(needle, sheet)


if __name__ == '__main__':
    unittest.main()
