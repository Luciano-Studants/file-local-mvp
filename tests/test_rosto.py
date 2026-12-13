"""«Rosto» do painel (1.0.2): cabeçalho com logo e tela inicial com todas as categorias."""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtWidgets import QApplication

import workspace_panel
from tray_app import JobController


class RostoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        with mock.patch.object(JobController, '_start_next'):
            self.controller = JobController(self.app)
        self.panel = workspace_panel.FeaturePanel(self.controller)
        self.addCleanup(self.panel.close)

    def test_home_tem_um_cartao_por_categoria(self):
        self.assertEqual(set(self.panel.home_cards), set(workspace_panel.CATEGORIES))
        self.assertEqual(set(workspace_panel.HOME_SUMMARY), set(workspace_panel.CATEGORIES))

    def test_clicar_no_cartao_abre_a_categoria(self):
        for key, card in self.panel.home_cards.items():
            self.panel.show_home()
            card.click()
            self.assertEqual(self.panel.active_category, key)
            self.assertIsNot(self.panel.pages.currentWidget(), self.panel.home_page)

    def test_textos_nao_dizem_mais_que_categorias_estao_desativadas(self):
        textos = ' '.join(label.text() for label in self.panel.home_page.findChildren(workspace_panel.QLabel))
        self.assertNotIn('desativadas', textos)
        self.assertNotIn('já funcionam', textos)
        self.assertIn('Arraste arquivos', textos)

    def test_cabecalho_tem_logo_e_botao_principal(self):
        logo = self.panel.findChild(workspace_panel.QLabel, 'Logo')
        self.assertIsNotNone(logo)
        self.assertFalse(logo.pixmap().isNull())
        self.assertEqual(self.panel.choose_button.objectName(), 'Primary')

    def test_cartoes_sao_acessiveis(self):
        for key, card in self.panel.home_cards.items():
            self.assertEqual(card.accessibleName(), workspace_panel.CATEGORIES[key][0])
            self.assertTrue(card.accessibleDescription())


if __name__ == '__main__':
    unittest.main()
