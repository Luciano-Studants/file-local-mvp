"""Ícone do aplicativo (1.1.0): arquivos gerados, ligação na janela/bandeja e nos pacotes do Windows e do Linux."""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PIL import Image
from PySide6.QtWidgets import QApplication

import appicon

RAIZ = Path(__file__).resolve().parents[1]
ICONES = RAIZ / 'assets' / 'icone'


class ArquivosDoIconeTests(unittest.TestCase):
    def test_ico_tem_todos_os_tamanhos_do_windows(self):
        with Image.open(ICONES / 'arquivo-local.ico') as ico:
            tamanhos = set(ico.info['sizes'])
        for lado in (16, 24, 32, 48, 64, 256):
            self.assertIn((lado, lado), tamanhos)

    def test_pngs_existem_e_sao_quadrados_com_cantos_transparentes(self):
        for lado in (16, 32, 64, 256, 512):
            with Image.open(ICONES / f'arquivo-local-{lado}.png') as imagem:
                self.assertEqual(imagem.size, (lado, lado))
                self.assertEqual(imagem.convert('RGBA').getpixel((0, 0))[3], 0, 'canto deve ser transparente (chapa arredondada)')
                self.assertGreater(imagem.convert('RGBA').getpixel((lado // 2, lado // 8))[3], 200, 'meio do ícone deve ser opaco')

    def test_gerador_reproduz_o_desenho(self):
        sys.path.insert(0, str(RAIZ / 'tools'))
        import gerar_icone
        imagem = gerar_icone.desenhar(64)
        self.assertEqual(imagem.size, (64, 64))
        self.assertEqual(imagem.getpixel((0, 0))[3], 0)


class LigacaoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_icone_do_app_carrega_dos_arquivos(self):
        icon = appicon.app_icon()
        self.assertFalse(icon.isNull())
        self.assertIsNotNone(appicon.assets_dir())
        self.assertGreaterEqual(len(icon.availableSizes()), 4)

    def test_app_id_so_vale_no_windows(self):
        self.assertEqual(appicon.set_windows_app_id(), sys.platform == 'win32')

    def test_bandeja_usa_o_icone_do_app(self):
        import tray_app
        self.assertFalse(tray_app.TrayApplication._icon().isNull())
        self.assertEqual(tray_app.TrayApplication._icon().availableSizes(), appicon.app_icon().availableSizes())


class EmpacotamentoTests(unittest.TestCase):
    def test_pyinstaller_do_windows_usa_o_ico_e_leva_os_assets(self):
        texto = (RAIZ / 'package.py').read_text(encoding='utf-8')
        self.assertIn("'--icon'", texto)
        self.assertIn('arquivo-local.ico', texto)
        self.assertIn("f'assets{os.pathsep}assets'", texto)

    def test_instalador_usa_o_icone(self):
        iss = (RAIZ / 'instalador' / 'ArquivoLocal.iss').read_text(encoding='utf-8')
        self.assertIn(r'SetupIconFile=..\assets\icone\arquivo-local.ico', iss)
        self.assertIn(r'UninstallDisplayIcon={app}\ArquivoLocal.exe', iss)

    def test_appimage_usa_o_mesmo_icone(self):
        texto = (RAIZ / 'package_linux.py').read_text(encoding='utf-8')
        self.assertIn("'arquivo-local-256.png'", texto)
        self.assertIn("f'assets{os.pathsep}assets'", texto)
        self.assertNotIn('draw.rounded_rectangle', texto, 'o ícone azul provisório foi substituído')

    def test_verificacao_do_pacote_cobra_o_icone(self):
        texto = (RAIZ / 'verify_package.py').read_text(encoding='utf-8')
        self.assertIn('assets/icone/arquivo-local-256.png', texto)


if __name__ == '__main__':
    unittest.main()
