"""Modo de Desenvolvedor (1.1.0): núcleo do registro (devlog), captura de cliques (devlog_qt) e aba da Configuração."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import devlog
from settings import Settings, load_settings, save_settings


class DevlogBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.folder = Path(self._tmp.name) / 'devlog'
        self.addCleanup(self._reset)

    @staticmethod
    def _reset():
        if devlog.is_enabled():
            devlog.disable('teste')
        devlog.uninstall_hooks()
        devlog._state.update({'folder': None, 'handle': None, 'size': 0, 'session': None, 'fatal': None})


class RedactionTests(unittest.TestCase):
    def test_senha_nunca_vai_para_o_log(self):
        self.assertEqual(devlog.redact('abc123', 'senha'), devlog.HIDDEN)
        self.assertEqual(devlog.redact({'password': 'x', 'ok': 1})['password'], devlog.HIDDEN)
        self.assertEqual(devlog.redact({'nova_senha': 'x'})['nova_senha'], devlog.HIDDEN)

    def test_conteudo_pessoal_so_conta_quantidade(self):
        self.assertEqual(devlog.redact(['Fulano', 'CPF 1'], 'redact_terms'), '«conteúdo omitido (2)»')
        self.assertEqual(devlog.redact({'a': 'b'}, 'form_values'), '«conteúdo omitido (1)»')

    def test_textos_e_listas_sao_limitados(self):
        self.assertLessEqual(len(devlog.redact('x' * 5000)), devlog.MAX_TEXT + 40)
        self.assertLessEqual(len(devlog.redact(list(range(500)))), devlog.MAX_ITEMS + 1)

    def test_tipos_estranhos_viram_texto(self):
        json.dumps(devlog.redact({'p': Path('a/b'), 's': {1, 2}, 'o': object()}))


class LogTests(DevlogBase):
    def test_desligado_nao_grava_nada(self):
        devlog.configure(self.folder)
        self.assertFalse(devlog.log('clique', botao='x'))
        self.assertEqual(devlog.read_events(self.folder), [])

    def test_sessao_grava_eventos_em_ordem(self):
        devlog.enable(self.folder, atalho='Ctrl+Alt+A')
        devlog.log('clique', botao='Converter')
        devlog.log('job_fim', funcao='PDF → imagens', sucesso=True, segundos=1.5)
        devlog.disable('fim')
        kinds = [e['tipo'] for e in devlog.read_events(self.folder)]
        self.assertEqual(kinds, ['sessao_inicio', 'clique', 'job_fim', 'sessao_fim'])

    def test_chaves_reservadas_nao_quebram(self):
        devlog.enable(self.folder)
        self.assertTrue(devlog.log('clique', t='x', tipo='y', sessao='z'))
        event = devlog.read_events(self.folder)[-1]
        self.assertEqual(event['tipo'], 'clique')
        self.assertEqual(event['tipo_'], 'y')

    def test_senha_em_evento_fica_oculta_no_arquivo(self):
        devlog.enable(self.folder)
        devlog.log('job_pedido', funcao='Proteger', opcoes={'password': 'segredo123', 'modo': 'aes'})
        raw = (self.folder / devlog.CURRENT).read_text(encoding='utf-8')
        self.assertNotIn('segredo123', raw)
        self.assertIn('aes', raw)

    def test_queda_e_detectada_na_proxima_sessao(self):
        devlog.enable(self.folder)
        devlog.log('clique', botao='A')
        # simula queda: o estado fica como «não limpo» e o processo some sem disable()
        devlog.uninstall_hooks()
        devlog._state['handle'].close()
        devlog._state['fatal'].close()
        devlog._state.update({'handle': None, 'session': None, 'fatal': None})      # o processo «sumiu» sem disable()
        devlog.enable(self.folder)
        events = devlog.read_events(self.folder)
        self.assertIn('encerramento_inesperado', [e['tipo'] for e in events])

    def test_sinal_de_vida_grava_o_ultimo_instante_e_aparece_na_queda(self):
        devlog.enable(self.folder)
        with mock.patch.object(devlog, '_now', return_value='2026-12-30T10:00:00.000-03:00'):
            devlog.heartbeat()
        state = json.loads((self.folder / devlog.STATE).read_text(encoding='utf-8'))
        self.assertEqual(state['ultimo'], '2026-12-30T10:00:00.000-03:00')
        self.assertFalse(state['limpa'])
        devlog.uninstall_hooks()
        devlog._state['handle'].close(); devlog._state['fatal'].close()
        devlog._state.update({'handle': None, 'session': None, 'fatal': None})
        devlog.enable(self.folder)
        events = [e for e in devlog.read_events(self.folder) if e['tipo'] == 'encerramento_inesperado']
        self.assertEqual(events[0]['ultimo_sinal'], '2026-12-30T10:00:00.000-03:00')
        report = devlog.build_report(devlog.read_events(self.folder))
        self.assertIn('Sessões sem fechamento registrado', report)
        self.assertIn('último sinal', report)

    def test_heartbeat_sem_sessao_nao_faz_nada(self):
        devlog.heartbeat()
        self.assertFalse((self.folder / devlog.STATE).exists())

    def test_encerramento_normal_nao_acusa_queda(self):
        devlog.enable(self.folder); devlog.disable('ok')
        devlog.enable(self.folder)
        self.assertNotIn('encerramento_inesperado', [e['tipo'] for e in devlog.read_events(self.folder)])

    def test_rotacao_limita_o_tamanho(self):
        with mock.patch.object(devlog, 'MAX_BYTES', 2000), mock.patch.object(devlog, 'MAX_FILES', 3):
            devlog.enable(self.folder)
            for i in range(300):
                devlog.log('clique', botao=f'botao {i}', texto='x' * 50)
            self.assertLessEqual(len(devlog.log_files(self.folder)), 3)
            self.assertLessEqual(devlog.total_bytes(self.folder), 3 * 2600)
            self.assertEqual(devlog.read_events(self.folder)[-1]['botao'], 'botao 299')

    def test_clear_apaga_e_continua_gravando_se_ligado(self):
        devlog.enable(self.folder)
        devlog.log('clique', botao='A')
        devlog.clear(self.folder)
        kinds = [e['tipo'] for e in devlog.read_events(self.folder)]
        self.assertNotIn('clique', kinds)
        self.assertTrue(devlog.log('clique', botao='B'))

    def test_excecao_nao_tratada_vira_erro(self):
        devlog.enable(self.folder)
        try:
            raise ValueError('quebrou')
        except ValueError:
            sys.excepthook(*sys.exc_info())
        errors = [e for e in devlog.read_events(self.folder) if e['tipo'] == 'erro']
        self.assertTrue(errors)
        self.assertIn('ValueError', json.dumps(errors[0], ensure_ascii=False))

    def test_desligar_restaura_os_ganchos(self):
        original = sys.excepthook
        devlog.enable(self.folder)
        self.assertIsNot(sys.excepthook, original)
        devlog.disable('x')
        self.assertIs(sys.excepthook, original)

    def test_linha_corrompida_nao_derruba_a_leitura(self):
        devlog.enable(self.folder); devlog.log('clique', botao='A')
        with open(self.folder / devlog.CURRENT, 'a', encoding='utf-8') as handle:
            handle.write('{isso nao e json\n')
        self.assertGreaterEqual(len(devlog.read_events(self.folder)), 2)

    def test_unique_path_nunca_sobrescreve(self):
        base = Path(self._tmp.name) / 'log.md'
        self.assertEqual(devlog.unique_path(base), base)
        base.write_text('a'); self.assertEqual(devlog.unique_path(base).name, 'log-2.md')
        (Path(self._tmp.name) / 'log-2.md').write_text('b'); self.assertEqual(devlog.unique_path(base).name, 'log-3.md')


class ReportTests(DevlogBase):
    def test_relatorio_vazio(self):
        text = devlog.build_report([])
        self.assertIn('Nenhum evento', text)

    def test_relatorio_tem_resumo_funcoes_erros_e_notas(self):
        devlog.enable(self.folder)
        devlog.log('clique', botao='Converter')
        devlog.log('job_fim', funcao='Comprimir PDF', sucesso=True, segundos=2.0)
        devlog.log('job_fim', funcao='Comprimir PDF', sucesso=False, segundos=1.0, mensagem='falhou')
        devlog.log('erro', onde='teste', excecao='ValueError: x')
        devlog.log('nota', texto='botão travou')
        devlog.disable('fim')
        text = devlog.build_report(devlog.read_events(self.folder), environment='# Diagnóstico\n', fatal='trace fatal')
        for part in ('# Log do Modo de Desenvolvedor', 'Funções usadas', 'Comprimir PDF', 'botão travou', 'ValueError', 'trace fatal', '# Diagnóstico'):
            self.assertIn(part, text)

    def test_relatorio_mascara_pasta_pessoal(self):
        home = str(Path.home())
        event = {'t': datetime.now().astimezone().isoformat(), 'tipo': 'job_pedido', 'caminhos': [home + '/Documentos/a.pdf']}
        self.assertNotIn(home + '/Documentos', devlog.build_report([event]))

    def test_linha_do_tempo_e_limitada(self):
        events = [{'t': '2026-12-13T10:00:00.000+00:00', 'tipo': 'clique', 'botao': str(i)} for i in range(6000)]
        self.assertLess(len(devlog.build_report(events).splitlines()), 4800)


class SettingsTests(unittest.TestCase):
    def test_dev_mode_padrao_e_persistencia(self):
        self.assertFalse(Settings().dev_mode)
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'settings.json'
            self.assertTrue(save_settings(Settings(dev_mode=True), target))
            self.assertTrue(load_settings(target).dev_mode)
            target.write_text(json.dumps({'dev_mode': 'sim'}), encoding='utf-8')
            self.assertFalse(load_settings(target).dev_mode)


from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QPushButton, QWidget, QVBoxLayout

import devlog_qt


class QtFilterTests(DevlogBase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        super().setUp()
        devlog.enable(self.folder)
        devlog_qt.install(self.app)
        self.addCleanup(devlog_qt.uninstall, self.app)

    def events(self, kind):
        return [e for e in devlog.read_events(self.folder) if e['tipo'] == kind]

    def test_clique_em_botao_e_registrado_com_o_texto(self):
        window = QWidget(); button = QPushButton('Converter agora'); QVBoxLayout(window).addWidget(button)
        self.addCleanup(window.close); window.show()
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        clicks = self.events('clique')
        self.assertTrue(clicks)
        self.assertIn('Converter agora', json.dumps(clicks[-1], ensure_ascii=False))

    def test_digitar_em_campo_de_senha_nao_registra_teclas(self):
        field = QLineEdit(); field.setEchoMode(QLineEdit.EchoMode.Password); self.addCleanup(field.close); field.show()
        QTest.keyClicks(field, 'minhasenha')
        QTest.keyClick(field, Qt.Key.Key_Return)
        raw = (self.folder / devlog.CURRENT).read_text(encoding='utf-8')
        self.assertNotIn('minhasenha', raw)
        self.assertEqual(self.events('tecla'), [])

    def test_texto_digitado_comum_nao_e_registrado(self):
        field = QLineEdit(); self.addCleanup(field.close); field.show()
        QTest.keyClicks(field, 'segredoabc')
        self.assertNotIn('segredoabc', (self.folder / devlog.CURRENT).read_text(encoding='utf-8'))

    def test_movimento_do_mouse_nao_gera_eventos(self):
        widget = QWidget(); self.addCleanup(widget.close); widget.show()
        before = len(devlog.read_events(self.folder))
        QTest.mouseMove(widget, QPoint(5, 5)); QTest.mouseMove(widget, QPoint(9, 9))
        self.assertEqual(len([e for e in devlog.read_events(self.folder)[before:] if e['tipo'] == 'clique']), 0)

    def test_uninstall_para_de_registrar(self):
        devlog_qt.uninstall(self.app)
        window = QWidget(); button = QPushButton('Depois'); QVBoxLayout(window).addWidget(button); self.addCleanup(window.close); window.show()
        before = len(self.events('clique'))
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        self.assertEqual(len(self.events('clique')), before)


class DevTabTests(DevlogBase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    class FakeTray:
        def __init__(self, folder):
            self.settings = Settings()
            self.hotkey_registered = True
            self.global_hotkey = type('H', (), {'hotkey': 'Ctrl+Alt+A'})()
            self._folder = folder
            self.dev_calls = []

        def dev_folder(self):
            return self._folder

        def set_dev_mode(self, enabled):
            self.dev_calls.append(enabled)
            if enabled:
                devlog.enable(self._folder)
            else:
                devlog.disable('teste')
            return True

    def make(self):
        from settings_dialog import SettingsDialog
        tray = self.FakeTray(self.folder)
        dialog = SettingsDialog(tray, registry=None)
        self.addCleanup(dialog.close)
        return dialog, tray

    def test_aba_existe_e_comeca_desligada(self):
        dialog, _ = self.make()
        names = [dialog.tabs.tabText(i) for i in range(dialog.tabs.count())]
        self.assertIn('Desenvolvedor', names)
        self.assertFalse(dialog.dev_check.isChecked())
        self.assertFalse(dialog.dev_note_button.isEnabled())

    def test_ligar_chama_o_app_e_habilita_a_nota(self):
        dialog, tray = self.make()
        dialog.dev_check.setChecked(True)
        self.assertEqual(tray.dev_calls, [True])
        self.assertTrue(dialog.dev_note_button.isEnabled())
        self.assertIn('LIGADO', dialog.dev_status.text())

    def test_registrar_log_grava_md_sem_sobrescrever(self):
        dialog, tray = self.make()
        dialog.dev_check.setChecked(True)
        devlog.log('clique', botao='Teste')
        target = Path(self._tmp.name) / 'saida.md'
        target.write_text('ANTIGO', encoding='utf-8')
        with mock.patch('settings_dialog.QFileDialog.getSaveFileName', return_value=(str(target), 'Markdown (*.md)')):
            dialog.save_dev_report()
        self.assertEqual(target.read_text(encoding='utf-8'), 'ANTIGO')
        saved = Path(self._tmp.name) / 'saida-2.md'
        text = saved.read_text(encoding='utf-8')
        self.assertIn('# Log do Modo de Desenvolvedor', text)
        self.assertIn('Teste', text)
        self.assertIn('Diagnóstico', text)

    def test_cancelar_o_dialogo_nao_grava(self):
        dialog, _ = self.make()
        dialog.dev_check.setChecked(True)
        with mock.patch('settings_dialog.QFileDialog.getSaveFileName', return_value=('', '')):
            dialog.save_dev_report()
        self.assertEqual(list(Path(self._tmp.name).glob('*.md')), [])

    def test_limpar_pede_confirmacao(self):
        from PySide6.QtWidgets import QMessageBox
        dialog, _ = self.make()
        dialog.dev_check.setChecked(True); devlog.log('clique', botao='X')
        with mock.patch('settings_dialog.QMessageBox.question', return_value=QMessageBox.StandardButton.No):
            dialog.clear_dev_log()
        self.assertTrue([e for e in devlog.read_events(self.folder) if e['tipo'] == 'clique'])
        with mock.patch('settings_dialog.QMessageBox.question', return_value=QMessageBox.StandardButton.Yes):
            dialog.clear_dev_log()
        self.assertFalse([e for e in devlog.read_events(self.folder) if e['tipo'] == 'clique'])

    def test_nota_entra_na_linha_do_tempo(self):
        dialog, _ = self.make()
        dialog.dev_check.setChecked(True)
        with mock.patch('settings_dialog.QInputDialog.getMultiLineText', return_value=('o botão X travou', True)):
            dialog.add_dev_note()
        self.assertIn('o botão X travou', json.dumps(devlog.read_events(self.folder), ensure_ascii=False))

    def test_bandeja_sem_suporte_deixa_a_aba_inofensiva(self):
        from settings_dialog import SettingsDialog
        tray = self.FakeTray(self.folder)
        del_attrs = type('Old', (), {'settings': Settings(), 'hotkey_registered': True, 'global_hotkey': tray.global_hotkey})()
        dialog = SettingsDialog(del_attrs, registry=None); self.addCleanup(dialog.close)
        self.assertFalse(dialog.dev_check.isEnabled())
        self.assertFalse(dialog.dev_report_button.isEnabled())


if __name__ == '__main__':
    unittest.main()


class TrayWiringTests(DevlogBase):
    """TrayApplication real (sem tocar nas preferências do usuário): ligar/desligar, indicador, persistência e início automático."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def build(self, settings):
        import tray_app
        saved = []
        patches = [mock.patch('tray_app.QSystemTrayIcon.isSystemTrayAvailable', return_value=True),
                   mock.patch('tray_app.load_settings', return_value=settings),
                   mock.patch('tray_app.save_settings', side_effect=lambda value, *a: saved.append(value) or True),
                   mock.patch('tray_app.default_settings_path', return_value=Path(self._tmp.name) / 'settings.json')]
        for patch in patches:
            patch.start(); self.addCleanup(patch.stop)
        controller = tray_app.TrayApplication(self.app)
        self.addCleanup(self._cleanup_controller, controller)
        controller.poller.stop()
        return controller, saved

    @staticmethod
    def _cleanup_controller(controller):
        import devlog_qt as qt
        if devlog.is_enabled():
            qt.uninstall(controller.app); devlog.disable('teste')

    def test_fim_de_sessao_do_sistema_fecha_o_log_sem_acusar_queda(self):
        controller, _ = self.build(Settings(dev_mode=True))
        self.assertTrue(devlog.is_enabled())
        controller._on_system_end()
        self.assertFalse(devlog.is_enabled())
        devlog.enable(self.folder)
        self.assertNotIn('encerramento_inesperado', [e['tipo'] for e in devlog.read_events(self.folder)])

    def test_comeca_desligado_e_sem_indicador(self):
        controller, _ = self.build(Settings())
        self.assertFalse(devlog.is_enabled())
        self.assertTrue(controller.panel.dev_badge.isHidden())
        self.assertEqual(controller.panel.windowTitle(), 'Arquivo Local')

    def test_ligar_mostra_indicador_grava_preferencia_e_desligar_remove(self):
        controller, saved = self.build(Settings())
        self.assertTrue(controller.set_dev_mode(True))
        self.assertTrue(devlog.is_enabled())
        self.assertFalse(controller.panel.dev_badge.isHidden())
        self.assertIn('Desenvolvedor', controller.panel.windowTitle())
        self.assertIn('DESENVOLVEDOR', controller.tray.toolTip())
        self.assertTrue(saved[-1].dev_mode)
        self.assertTrue(controller.set_dev_mode(False))
        self.assertFalse(devlog.is_enabled())
        self.assertTrue(controller.panel.dev_badge.isHidden())
        self.assertFalse(saved[-1].dev_mode)

    def test_modo_salvo_liga_sozinho_na_abertura(self):
        controller, _ = self.build(Settings(dev_mode=True))
        self.assertTrue(devlog.is_enabled())
        self.assertFalse(controller.panel.dev_badge.isHidden())

    def test_outras_preferencias_nao_apagam_o_modo(self):
        controller, saved = self.build(Settings(dev_mode=True))
        controller.set_notify_done(False)
        self.assertTrue(saved[-1].dev_mode)
        controller.apply_settings('Ctrl+Alt+A', True)
        self.assertTrue(controller.settings.dev_mode)

    def test_trabalho_do_job_e_registrado(self):
        controller, _ = self.build(Settings(dev_mode=True))
        controller.controller.notify('Arquivo Local', 'Teste de aviso')
        self.assertIn('aviso', [e['tipo'] for e in devlog.read_events(controller.dev_folder())])


class LoggerQualityTests(DevlogBase):
    """Achados do primeiro log real (1.1.1): ruído por propagação, Alt+Alt, 'página: None', usuário aparecendo no relatório."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        super().setUp()
        devlog.enable(self.folder)
        devlog_qt.install(self.app)
        self.addCleanup(devlog_qt.uninstall, self.app)

    def test_clique_em_botao_dentro_de_pais_gera_um_registro_so(self):
        window = QWidget(); box = QWidget(); QVBoxLayout(window).addWidget(box)
        label = QPushButton('Filho', box); QVBoxLayout(box).addWidget(label)
        self.addCleanup(window.close); window.show()
        before = len([e for e in devlog.read_events(self.folder) if e['tipo'] == 'clique'])
        from PySide6.QtWidgets import QLabel
        plain = QLabel('texto', box); box.layout().addWidget(plain)          # QLabel ignora o clique e o Qt o repassa aos pais
        QTest.mouseClick(plain, Qt.MouseButton.LeftButton)
        after = [e for e in devlog.read_events(self.folder) if e['tipo'] == 'clique']
        self.assertEqual(len(after) - before, 1)

    def test_modificador_sozinho_nao_vira_atalho(self):
        field = QLineEdit(); self.addCleanup(field.close); field.show()
        QTest.keyClick(field, Qt.Key.Key_Alt)
        self.assertEqual([e for e in devlog.read_events(self.folder) if e['tipo'] == 'tecla'], [])
        QTest.keyClick(field, Qt.Key.Key_Delete)
        self.assertEqual(len([e for e in devlog.read_events(self.folder) if e['tipo'] == 'tecla']), 1)

    def test_descricao_de_ferramenta_nao_diz_none(self):
        self.assertIn('Video Cut', devlog.describe({'tipo': 'pagina', 'ferramenta': 'Video Cut', 't': '2026-12-13T10:00:00.000'}))
        self.assertNotIn('None', devlog.describe({'tipo': 'pagina', 'ferramenta': 'Video Cut', 't': '2026-12-13T10:00:00.000'}))

    def test_relatorio_mascara_usuario_em_barras_escapadas(self):
        import diagnostics
        text = repr(['C:\\Users\\Luciano\\Pictures\\a.png']) + ' C:\\Users\\Luciano\\x'
        with mock.patch('diagnostics.Path.home', return_value=Path('C:/Users/Luciano')):
            self.assertNotIn('Luciano', diagnostics.mask_home(text))

    def test_mensagem_do_painel_entra_no_log(self):
        self.assertIn('Abra um arquivo', devlog.describe({'tipo': 'painel_msg', 'ferramenta': 'Subtitle Sync', 'mensagem': 'Abra um arquivo antes', 't': '2026-12-13T10:00:00.000'}))
