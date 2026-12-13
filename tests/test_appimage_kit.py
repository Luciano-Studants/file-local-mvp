import ast
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WINDOWS_ONLY = {'win32com.client', 'pythoncom', 'pywintypes', 'win32gui'}


def listed(source: str, flag: str) -> set:
    return set(re.findall(rf"'{flag}', '([^']+)'", source))


class AppImageKitTests(unittest.TestCase):
    def setUp(self):
        self.windows = (ROOT / 'package.py').read_text('utf-8')
        self.linux = (ROOT / 'package_linux.py').read_text('utf-8')
        tree = ast.parse(self.linux)
        self.constants = {}
        for node in tree.body:
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id in ('HIDDEN', 'COLLECT'):
                self.constants[node.targets[0].id] = set(ast.literal_eval(node.value))

    def test_linux_package_is_valid_python(self):
        ast.parse((ROOT / 'smoke_package_linux.py').read_text('utf-8'))

    def test_hidden_imports_match_the_windows_package(self):
        missing = listed(self.windows, '--hidden-import') - WINDOWS_ONLY - self.constants['HIDDEN']
        self.assertFalse(missing, f'faltam no package_linux.py: {sorted(missing)}')

    def test_collect_all_matches_the_windows_package(self):
        missing = listed(self.windows, '--collect-all') - self.constants['COLLECT']
        self.assertFalse(missing, f'faltam no package_linux.py: {sorted(missing)}')

    def test_only_lgpl_ffmpeg_is_accepted(self):
        self.assertIn("build['license'] != 'lgpl'", self.linux)
        script = (ROOT / 'tools' / 'baixar_dependencias_linux.sh').read_text('utf-8')
        self.assertIn('set -euo pipefail', script)
        self.assertIn('enable-(gpl|nonfree)', script)
        self.assertIn('sha256sum', script)

    def test_workflow_builds_on_old_glibc_and_smokes_the_appimage(self):
        flow = (ROOT / 'tools' / '..' / '.github' / 'workflows' / 'build-linux.yml').read_text('utf-8')
        self.assertIn('ubuntu-22.04', flow)
        self.assertIn('smoke_package_linux.py dist/Arquivo-Local-', flow)
        self.assertNotIn('secrets.', flow)

    def test_apprun_uses_only_shell_builtins(self):
        line = next(l for l in self.linux.splitlines() if 'run.write_text(' in l)
        script = line.split('\\n', 2)[2]          # depois da linha do «#!» e do comentário
        for command in ('readlink', 'dirname', 'basename', 'realpath'):
            self.assertNotIn(command, script)

    def test_bundled_program_scripts_check_what_they_download_or_copy(self):
        tesseract = (ROOT / 'tools' / 'preparar_tesseract_linux.sh').read_text('utf-8')
        office = (ROOT / 'tools' / 'baixar_libreoffice_linux.sh').read_text('utf-8')
        for script in (tesseract, office):
            self.assertIn('set -euo pipefail', script)
        self.assertIn("patchelf --set-rpath '$ORIGIN/lib'", tesseract)
        self.assertIn('not found', tesseract)
        self.assertIn('sha256sum', office)
        self.assertIn('SHA-256 não confere', office)
        flow = (ROOT / '.github' / 'workflows' / 'build-linux.yml').read_text('utf-8')
        self.assertIn('preparar_tesseract_linux.sh', flow)
        self.assertIn('baixar_libreoffice_linux.sh', flow)

    def test_pins_file_is_valid_and_pins_are_well_formed(self):
        import json
        pins = json.loads((ROOT / 'tools' / 'dependencias.json').read_text('utf-8'))
        for name in ('ffmpeg', 'libreoffice', 'libreoffice_linux'):
            self.assertIn(name, pins)
            digest = pins[name].get('sha256', '')
            self.assertTrue(digest == '' or re.fullmatch(r'[0-9a-f]{64}', digest), name)
        self.assertRegex(pins['libreoffice']['version'], r'^\d+\.\d+\.\d+$')

    def test_linux_package_ships_license_texts(self):
        self.assertIn("licenses / 'Tesseract'", self.linux)
        self.assertIn("licenses / 'LibreOffice'", self.linux)
        self.assertIn('dpkg -S', (ROOT / 'tools' / 'preparar_tesseract_linux.sh').read_text('utf-8'))

    def test_ffmpeg_build_and_source_are_kept_for_the_release(self):
        windows = (ROOT / 'tools' / 'baixar_dependencias.ps1').read_text('utf-8-sig')
        linux = (ROOT / 'tools' / 'baixar_dependencias_linux.sh').read_text('utf-8')
        for script in (windows, linux):
            self.assertIn('ffmpeg-origem', script)
            self.assertIn('github.com/FFmpeg/FFmpeg/archive', script)
        self.assertIn('ffmpeg-origem', (ROOT / '.github' / 'workflows' / 'build-windows.yml').read_text('utf-8'))
        self.assertIn('/ffmpeg-origem/', (ROOT / '.gitignore').read_text('utf-8').split())

    def test_desktop_entry_opens_files_from_the_file_manager(self):
        self.assertIn('Exec=ArquivoLocal --send-to %F', self.linux)
        self.assertIn("f'MimeType={DESKTOP_MIME}", self.linux)
        for mime in ('application/pdf', 'image/png', 'audio/mpeg', 'video/mp4', 'application/zip'):
            self.assertIn(f"'{mime}'", self.linux)

    def test_ignored_external_folders(self):
        ignored = (ROOT / '.gitignore').read_text('utf-8').split()
        for folder in ('/ffmpeg/', '/libreoffice/', '/tesseract/'):
            self.assertIn(folder, ignored)


if __name__ == '__main__':
    unittest.main()
