"""Configuração (1.0.3): abas, início com o Windows, avisos ao concluir, atualizações e diagnóstico."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtWidgets import QApplication

import diagnostics
import settings as settings_module
import shell_integration
from settings import Settings, load_settings, save_settings
from tests.test_design import FakeRegistry


class RunRegistry(FakeRegistry):
    """FakeRegistry que também aceita o acesso pedido ao abrir e sabe apagar valores (usado pela chave Run)."""
    KEY_SET_VALUE = 2

    def OpenKey(self, root, path, reserved=0, access=0):
        return super().OpenKey(root, path)

    def QueryValueEx(self, key, name):
        if name not in self.keys[key.path]:
            raise FileNotFoundError(name)                 # como o winreg real
        return super().QueryValueEx(key, name)

    def DeleteValue(self, key, name):
        if name not in self.keys[key.path]:
            raise FileNotFoundError(name)
        del self.keys[key.path][name]


class SettingsFileTests(unittest.TestCase):
    def test_notify_done_padrao_e_persistencia(self):
        self.assertTrue(Settings().notify_done)
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'settings.json'
            self.assertTrue(save_settings(Settings(hotkey='Shift+F9', middle_click=True, notify_done=False), target))
            loaded = load_settings(target)
            self.assertFalse(loaded.notify_done)
            self.assertTrue(loaded.middle_click)

    def test_arquivo_antigo_sem_o_campo_mantem_avisos_ligados(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'settings.json'
            target.write_text(json.dumps({'hotkey': 'Shift+F9', 'middle_click': True}), encoding='utf-8')
            self.assertTrue(load_settings(target).notify_done)

    def test_valor_de_tipo_errado_nao_derruba(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'settings.json'
            target.write_text(json.dumps({'notify_done': 'talvez'}), encoding='utf-8')
            self.assertTrue(load_settings(target).notify_done)


class StartupTests(unittest.TestCase):
    def test_liga_e_desliga_so_o_valor_do_app(self):
        reg = RunRegistry()
        self.assertFalse(shell_integration.startup_enabled(reg))
        self.assertTrue(shell_integration.set_startup(True, '"C:\\App\\ArquivoLocal.exe"', reg))
        self.assertTrue(shell_integration.startup_enabled(reg))
        self.assertEqual(reg.keys[shell_integration.RUN_KEY][shell_integration.RUN_VALUE], '"C:\\App\\ArquivoLocal.exe"')
        self.assertTrue(shell_integration.set_startup(False, registry=reg))
        self.assertFalse(shell_integration.startup_enabled(reg))
        self.assertIn('Software\\Classes\\Outro\\shell\\Cliente', reg.keys)           # nada alheio foi tocado
        self.assertTrue(shell_integration.set_startup(False, registry=reg))            # já desligado: sem erro

    def test_comando_do_pacote_nao_leva_argumentos(self):
        with mock.patch.object(sys, 'frozen', True, create=True), mock.patch.object(sys, 'executable', 'C:\\Arquivo Local\\ArquivoLocal.exe'):
            self.assertEqual(shell_integration.startup_command(), '"C:\\Arquivo Local\\ArquivoLocal.exe"')


class DiagnosticsTests(unittest.TestCase):
    def test_relatorio_tem_versao_sistema_e_nao_vaza_a_pasta_pessoal(self):
        info = diagnostics.collect({'atalho': 'Shift+F9'}, with_components=False)
        home = str(Path.home())
        info['componentes'] = {'Teste': f'em {home}/programas'}
        texto = diagnostics.format_report(info)
        self.assertIn(diagnostics.VERSION, texto)
        self.assertIn('Shift+F9', texto)
        self.assertIn('Pillow', texto)
        self.assertNotIn(home, texto)
        self.assertIn('~/programas', texto)

    def test_componentes_nao_derrubam_o_diagnostico(self):
        info = diagnostics.collect({}, with_components=True)
        self.assertIn('FFmpeg', info['componentes'])
        self.assertIn('LibreOffice', info['componentes'])
        self.assertIn('Tesseract (OCR)', info['componentes'])


class DialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    class FakeUpdates:
        def __init__(self):
            self.enabled, self.checked = True, 0
        def auto_enabled(self): return self.enabled
        def last_check(self): return 0.0
        def set_auto(self, value): self.enabled = value
        def check(self, manual): self.checked += 1

    class FakeTray:
        def __init__(self, updates=None):
            self.settings = Settings(hotkey='Ctrl+Alt+A', middle_click=False, notify_done=True)
            self.hotkey_registered = True
            self.global_hotkey = type('H', (), {'hotkey': 'Ctrl+Alt+A'})()
            self.applied, self.notify = [], []
            if updates is not None:
                self.updates = updates

        def apply_settings(self, hotkey, middle):
            self.applied.append((hotkey, middle)); return True, 'Preferências salvas.'

        def set_notify_done(self, value):
            self.notify.append(value); return True

    def make(self, tray=None, registry=None):
        from settings_dialog import SettingsDialog
        dialog = SettingsDialog(tray or self.FakeTray(), registry=registry)
        self.addCleanup(dialog.close)
        return dialog

    def test_cinco_abas(self):
        dialog = self.make()
        self.assertEqual([dialog.tabs.tabText(i) for i in range(dialog.tabs.count())], ['Atalhos', 'Geral', 'Atualizações', 'Desenvolvedor', 'Sobre'])
        self.assertEqual(dialog.windowTitle(), 'Configuração')

    def test_iniciar_com_o_windows_grava_na_chave_run(self):
        registry = RunRegistry()
        dialog = self.make(registry=registry)
        self.assertFalse(dialog.startup_check.isChecked())
        dialog.startup_check.setChecked(True)
        self.assertTrue(shell_integration.startup_enabled(registry))
        self.assertIn('abrir junto', dialog.message.text())
        dialog.startup_check.setChecked(False)
        self.assertFalse(shell_integration.startup_enabled(registry))

    def test_fora_do_windows_o_inicio_fica_desativado(self):
        if os.name == 'nt':
            self.skipTest('só no Linux')
        dialog = self.make()
        self.assertFalse(dialog.startup_check.isEnabled())

    def test_salvar_envia_o_aviso_ao_concluir(self):
        tray = self.FakeTray()
        dialog = self.make(tray)
        dialog.notify_check.setChecked(False)
        dialog.apply_button.click()
        self.assertEqual(tray.notify, [False])

    def test_atualizacoes_ligam_desligam_e_verificam(self):
        updates = self.FakeUpdates()
        dialog = self.make(self.FakeTray(updates))
        self.assertTrue(dialog.updates_check.isChecked())
        dialog.updates_check.setChecked(False)
        self.assertFalse(updates.enabled)
        dialog.updates_button.click()
        self.assertEqual(updates.checked, 1)
        self.assertIn('ainda não houve', dialog.updates_status.text())

    def test_sem_controlador_de_atualizacao_a_aba_avisa(self):
        dialog = self.make()
        self.assertFalse(dialog.updates_button.isEnabled())
        self.assertIn('Indisponível', dialog.updates_status.text())

    def test_copiar_diagnostico_vai_para_a_area_de_transferencia(self):
        dialog = self.make()
        dialog.diagnostic_button.click()
        copiado = QApplication.clipboard().text()
        self.assertIn('Diagnóstico — Arquivo Local', copiado)
        self.assertIn('Copiado'.lower(), dialog.message.text().lower())


class TraySettingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _finish_one(self, notify_on_success):
        from tray_app import JobController
        with mock.patch.object(JobController, '_start_next'):
            controller = JobController(self.app)
        controller.notify_on_success = notify_on_success
        controller.panel = mock.Mock()
        controller.active_job = {'paths': ['/tmp/a.png'], 'target': 'PNG', 'options': {}}
        with mock.patch.object(controller, 'notify') as notify, mock.patch('tray_app.loss_report', return_value=[]):
            controller._on_worker_result(True, 'ok', ['/tmp/a-2.png'])
        return controller, notify

    def test_padrao_avisa_ao_concluir(self):
        controller, notify = self._finish_one(True)
        self.assertTrue(controller.notify_on_success)
        notify.assert_called_once()
        self.assertIn('Concluído', notify.call_args.args[1])

    def test_desligado_nao_avisa_mas_mostra_no_painel(self):
        controller, notify = self._finish_one(False)
        notify.assert_not_called()
        controller.panel.status.setText.assert_called_once()
        self.assertIn('a-2.png', controller.panel.status.setText.call_args.args[0])


if __name__ == '__main__':
    unittest.main()
