import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication, QMenu, QMessageBox

import update_ui
from tray_app import TrayApplication
import updater


class UpdateUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        with mock.patch.object(update_ui, 'QStandardPaths') as paths:
            paths.writableLocation.return_value = folder.name
            controller = update_ui.UpdateController(self.app, mock.Mock())
        self.folder = Path(folder.name)
        return controller

    def test_menu_has_check_now_and_the_four_day_switch(self):
        controller = self.make()
        menu = QMenu()
        controller.add_menu_actions(menu)
        texts = [action.text() for action in menu.actions()]
        self.assertEqual(texts, ['Verificar atualizações agora', 'Verificar atualizações a cada 4 dias'])
        auto = menu.actions()[1]
        self.assertTrue(auto.isChecked())
        auto.setChecked(False)
        self.assertFalse(updater.load_state(self.folder)['enabled'])

    def test_unconfigured_build_never_starts_a_thread(self):
        controller = self.make()
        with mock.patch.object(updater, 'UPDATE_PUBLIC_KEY', ''), mock.patch.object(QMessageBox, 'information') as info, \
                mock.patch.object(update_ui.threading, 'Thread') as thread:
            controller.check(manual=True)
            controller.check(manual=False)
        thread.assert_not_called()
        info.assert_called_once()

    def test_silent_check_stays_quiet_when_up_to_date_or_failed(self):
        controller = self.make()
        with mock.patch.object(QMessageBox, 'information') as info, mock.patch.object(QMessageBox, 'warning') as warn:
            controller._on_checked(None, '', False)
            controller._on_checked(None, 'sem internet', False)
        info.assert_not_called()
        warn.assert_not_called()
        self.assertIn('last_check', controller.state)            # sucesso conta; a falha (mesmo calada) não sobrescreve

    def test_failed_check_does_not_count_as_checked(self):
        controller = self.make()
        controller._on_checked(None, 'sem internet', False)
        self.assertNotIn('last_check', controller.state)

    def test_skipped_version_is_not_offered_again_in_background(self):
        controller = self.make()
        controller.state['skipped'] = '1.0.0'
        info = updater.UpdateInfo(version='1.0.0', notes='', page_url='')
        with mock.patch.object(controller, '_offer') as offer:
            controller._on_checked(info, '', False)
            offer.assert_not_called()
            controller._on_checked(info, '', True)               # manual sempre mostra
            offer.assert_called_once()

    def test_real_tray_builds_with_the_update_menu(self):
        """Regressão: o controlador de atualização quebrou a abertura do app (pai que não era QObject); o teste exige a bandeja de verdade."""
        with mock.patch('tray_app.QSystemTrayIcon.isSystemTrayAvailable', return_value=True):
            controller = TrayApplication(self.app)
        controller.poller.stop()
        self.assertIsNotNone(controller.tray)
        self.assertIsInstance(controller.updates, update_ui.UpdateController)
        texts = [action.text() for action in controller.tray_menu.actions()]
        self.assertIn('Verificar atualizações agora', texts)
        self.assertIn('Verificar atualizações a cada 4 dias', texts)


if __name__ == '__main__':
    unittest.main()
