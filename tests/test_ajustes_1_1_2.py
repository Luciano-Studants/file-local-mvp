"""1.1.2: mensagens e diagnóstico que saíram do log de uso de 16 dias."""
import importlib.metadata
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import diagnostics
import documents
import engine
from engine import ConversionError, source_file


class MensagensTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_arquivo_grande_demais_diz_nome_tamanho_e_limite(self):
        path = self.root / 'filme.mp4'
        path.write_bytes(b'x' * 3 * 1024 * 1024)
        with self.assertRaisesRegex(ConversionError, r'«filme\.mp4» tem 3 MiB e o limite desta ferramenta é 2 MiB'):
            source_file(str(path), 2 * 1024 * 1024)

    def test_arquivo_vazio_diz_o_nome(self):
        path = self.root / 'vazio.png'
        path.write_bytes(b'')
        with self.assertRaisesRegex(ConversionError, '«vazio.png» está vazio'):
            source_file(str(path))

    def test_html_sem_texto_explica_o_javascript(self):
        path = self.root / 'index.html'
        path.write_text('<!doctype html><html><head><script src="app.js"></script></head><body><div id="root"></div></body></html>', encoding='utf-8')
        with self.assertRaisesRegex(documents.DocumentError, 'JavaScript'):
            documents.load(path)

    def test_txt_vazio_mantem_a_mensagem_geral(self):
        path = self.root / 'a.txt'
        path.write_text('   \n', encoding='utf-8')
        with self.assertRaisesRegex(documents.DocumentError, 'O documento não tem texto'):
            documents.load(path)


class DiagnosticoTests(unittest.TestCase):
    def test_sem_metadados_mas_com_modulo_nao_diz_nao_instalada(self):
        with mock.patch('diagnostics.importlib.metadata.version', side_effect=importlib.metadata.PackageNotFoundError('x')):
            found = diagnostics._library_versions()
        self.assertNotEqual(found['pypdf'], 'não instalada')
        self.assertNotEqual(found['Pillow'], 'não instalada')

    def test_modulo_ausente_continua_nao_instalada(self):
        with mock.patch('diagnostics.importlib.metadata.version', side_effect=importlib.metadata.PackageNotFoundError('x')), \
             mock.patch('diagnostics.importlib.import_module', side_effect=ImportError('nada')):
            found = diagnostics._library_versions()
        self.assertEqual(set(found.values()), {'não instalada'})


class ImageMathTests(unittest.TestCase):
    def test_o_app_nao_usa_imagemath(self):
        """Justifica o `--ignore-vuln CVE-2026-137940` do pip-audit na CI (falha de ImageMath no Pillow, sem correção publicada)."""
        root = Path(__file__).resolve().parent.parent
        users = [p.name for p in root.glob('*.py') if 'ImageMath' in p.read_text(encoding='utf-8', errors='ignore')]
        self.assertEqual(users, [])


if __name__ == '__main__':
    unittest.main()
