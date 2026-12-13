"""Aviso do Windows (1.1.0): metadados do .exe, sem UPX, assinatura opcional no workflow e o .sha256 do instalador."""
import base64
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import winversion
from engine import VERSION

RAIZ = Path(__file__).resolve().parents[1]
WORKFLOW = (RAIZ / '.github' / 'workflows' / 'build-windows.yml').read_text(encoding='utf-8')


class VersionInfoTests(unittest.TestCase):
    def test_numeros_de_versao(self):
        self.assertEqual(winversion.numeric_version('1.1.0'), (1, 1, 0, 0))
        self.assertEqual(winversion.numeric_version('2.10.3-dev'), (2, 10, 3, 0))
        with self.assertRaises(ValueError):
            winversion.numeric_version('dev')

    def test_arquivo_de_versao_e_python_valido_com_os_campos_do_windows(self):
        capturado = {}

        class Registro:
            def __init__(self, tipo): self.tipo = tipo
            def __call__(self, *args, **kwargs):
                capturado.setdefault(self.tipo, []).append((args, kwargs)); return (self.tipo, args, kwargs)

        espaco = {nome: Registro(nome) for nome in ('VSVersionInfo', 'FixedFileInfo', 'StringFileInfo', 'StringTable', 'StringStruct', 'VarFileInfo', 'VarStruct')}
        exec(winversion.render(VERSION), espaco)
        campos = {args[0]: args[1] for args, _ in capturado['StringStruct']}
        self.assertEqual(campos['ProductName'], 'Arquivo Local')
        self.assertEqual(campos['OriginalFilename'], 'ArquivoLocal.exe')
        self.assertTrue(campos['FileVersion'].startswith(VERSION.split('-')[0]))
        self.assertEqual(campos['FileVersion'], campos['ProductVersion'])
        self.assertIn('GPL-3.0', campos['LegalCopyright'])

    def test_pyinstaller_sem_upx_e_com_metadados(self):
        texto = (RAIZ / 'package.py').read_text(encoding='utf-8')
        self.assertIn("'--noupx'", texto)
        self.assertIn("'--version-file'", texto)
        self.assertIn('winversion.render(VERSION)', texto)

    def test_instalador_tem_metadados_e_enderecos(self):
        iss = (RAIZ / 'instalador' / 'ArquivoLocal.iss').read_text(encoding='utf-8')
        for chave in ('VersionInfoCompany=', 'VersionInfoProductName=Arquivo Local', 'VersionInfoDescription=', 'AppPublisherURL=', 'AppSupportURL=', 'AppUpdatesURL='):
            self.assertIn(chave, iss)
        self.assertIn('VersionInfoVersion={#AppVersion}.0', iss)


class WorkflowTests(unittest.TestCase):
    def test_assinatura_so_roda_com_a_variavel_e_em_tag(self):
        self.assertGreaterEqual(WORKFLOW.count("vars.SIGNPATH_ORGANIZATION_ID != ''"), 3)
        for linha in WORKFLOW.splitlines():
            if 'SIGNPATH_ORGANIZATION_ID != ' in linha:
                self.assertIn("startsWith(github.ref, 'refs/tags/v')", linha)

    def test_assinatura_vem_antes_do_manifesto_e_confere_o_resultado(self):
        self.assertLess(WORKFLOW.index('signpath/github-action-submit-signing-request@v3'), WORKFLOW.index('Assinar o manifesto da atualização'))
        self.assertIn('tools\\verificar_assinatura.ps1', WORKFLOW)
        self.assertIn('wait-for-completion: true', WORKFLOW)
        self.assertIn('output-artifact-directory: dist/assinado', WORKFLOW)

    def test_credenciais_so_por_segredo_e_nunca_escritas_no_arquivo(self):
        self.assertIn('${{ secrets.SIGNPATH_API_TOKEN }}', WORKFLOW)
        self.assertNotRegex(WORKFLOW, r'api-token:\s*[\'"]?[A-Za-z0-9+/=_-]{20,}')

    def test_verificador_falha_sem_assinatura(self):
        texto = (RAIZ / 'tools' / 'verificar_assinatura.ps1').read_text(encoding='utf-8')
        self.assertIn('Get-AuthenticodeSignature', texto)
        self.assertIn("'Valid'", texto)
        self.assertIn('exit 1', texto)


class ManifestoTests(unittest.TestCase):
    def test_grava_o_sha256_do_instalador_junto_do_manifesto(self):
        try:
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        except ImportError:
            self.skipTest('cryptography ausente')
        chave = Ed25519PrivateKey.generate()
        bruto = chave.private_bytes_raw()
        with tempfile.TemporaryDirectory() as pasta:
            setup = Path(pasta) / 'Arquivo-Local-9.9.9-Setup.exe'
            setup.write_bytes(b'conteudo')
            ambiente = dict(os.environ, UPDATE_PRIVATE_KEY=base64.b64encode(bruto).decode())
            resultado = subprocess.run([sys.executable, '-I', str(RAIZ / 'tools' / 'assinar_manifesto.py'), 'v9.9.9', pasta], env=ambiente, capture_output=True, text=True)
            self.assertEqual(resultado.returncode, 0, resultado.stderr)
            linha = (Path(pasta) / (setup.name + '.sha256')).read_text(encoding='ascii').strip()
            import hashlib
            self.assertEqual(linha, hashlib.sha256(b'conteudo').hexdigest() + '  ' + setup.name)
            self.assertTrue((Path(pasta) / 'manifest.json.sig').is_file())


class DocumentacaoTests(unittest.TestCase):
    def test_doc_e_readme_cobrem_o_essencial(self):
        doc = (RAIZ / 'docs' / 'ASSINATURA-DE-CODIGO.md').read_text(encoding='utf-8')
        for trecho in ('SignPath Foundation', 'Azure Artifact Signing', 'SIGNPATH_ORGANIZATION_ID', 'SIGNPATH_API_TOKEN', 'wdsi/filesubmission', 'Get-FileHash', 'MFA'):
            self.assertIn(trecho, doc)
        readme = (RAIZ / 'README.md').read_text(encoding='utf-8')
        self.assertIn('Code signing policy', readme)
        self.assertIn('candidatura ainda não feita', readme)

    def test_nenhum_segredo_no_doc(self):
        doc = (RAIZ / 'docs' / 'ASSINATURA-DE-CODIGO.md').read_text(encoding='utf-8')
        self.assertNotRegex(doc, r'[A-Za-z0-9+/]{40,}={0,2}')


if __name__ == '__main__':
    unittest.main()
