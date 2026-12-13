"""Build a portable Windows folder with corresponding source and notices."""
import hashlib
import importlib.metadata
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from engine import VERSION
import winversion

root = Path(__file__).resolve().parent
os.chdir(root)
if os.name != 'nt':
    raise SystemExit('Execute este script no Windows para gerar o pacote Windows.')
# OCR (0.9.22): os dados de idioma sempre entram; o programa Tesseract do Windows entra se a pasta «tesseract» (tesseract.exe + DLLs) estiver ao lado deste script.
data_args = ['--add-data', f'tessdata{os.pathsep}tessdata', '--add-data', f'models{os.pathsep}models', '--add-data', f'assets{os.pathsep}assets', '--icon', str(root / 'assets' / 'icone' / 'arquivo-local.ico')]       # models/: u2netp.onnx da remoção de fundo (0.9.25)
has_tesseract = (root / 'tesseract' / 'tesseract.exe').is_file()   # copiado para dentro do pacote depois do PyInstaller (ver abaixo)
if not has_tesseract:
    print('AVISO: pasta «tesseract» ausente; o pacote sairá sem o programa de OCR (o OCR fica indisponível até instalá-lo).')
# Áudio/Vídeo (0.9.43): o FFmpeg entra só se a pasta «ffmpeg» (ffmpeg.exe + ffprobe.exe) estiver ao lado deste script E for um build LGPL.
if (root / 'ffmpeg' / 'ffmpeg.exe').is_file() or (root / 'ffmpeg' / 'bin' / 'ffmpeg.exe').is_file():
    import mediatools
    mediatools.reset_cache()
    _build = mediatools.build_info()
    if not _build or _build['license'] != 'lgpl':
        raise SystemExit('A pasta «ffmpeg» não tem um build LGPL (sem --enable-gpl/--enable-nonfree); o pacote não será gerado.')
    has_ffmpeg = True
else:
    has_ffmpeg = False
    print('AVISO: pasta «ffmpeg» ausente; o pacote sairá sem o FFmpeg (as ferramentas de áudio ficam indisponíveis).')
# Documentos/Planilhas/Slides (0.9.64): o LibreOffice entra se a pasta «libreoffice» (program\soffice.exe) estiver ao lado deste script — vem de tools\baixar_dependencias.ps1.
has_libreoffice = (root / 'libreoffice' / 'program' / 'soffice.exe').is_file()
if not has_libreoffice:
    print('AVISO: pasta «libreoffice» ausente; o pacote sairá sem ele («PDF fiel» e conversões de Office pedem o LibreOffice instalado na máquina).')
# Metadados do .exe (aba «Detalhes»: nome, versão, descrição): menos suspeito para o Defender/SmartScreen e exigidos por certificados de projetos de código aberto.
version_file = root / 'build' / 'versao-windows.txt'
version_file.parent.mkdir(exist_ok=True)
version_file.write_text(winversion.render(VERSION), encoding='utf-8')
subprocess.run([
    sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--onedir', '--noupx', '--version-file', str(version_file),
    '--name', 'ArquivoLocal', '--collect-all', 'pypdf', '--collect-all', 'resvg_py', '--collect-all', 'pillow_heif', '--collect-all', 'pypdfium2', '--collect-all', 'pypdfium2_raw', '--collect-all', 'onnxruntime', '--collect-all', 'numpy',
    '--hidden-import', 'win32com.client', '--hidden-import', 'pythoncom',
    '--hidden-import', 'pywintypes', '--hidden-import', 'win32gui',
    '--hidden-import', 'vector_qt', '--hidden-import', 'vector_resvg', '--hidden-import', 'pillow_heif', '--hidden-import', 'PySide6.QtSvg', '--hidden-import', 'ocr', '--hidden-import', 'illustrator', '--hidden-import', 'metafile', '--hidden-import', 'bgremove', '--hidden-import', 'winjob', '--hidden-import', 'pdfinfo', '--hidden-import', 'pdfcompress', '--hidden-import', 'pdfstamp', '--hidden-import', 'pdfredact', '--hidden-import', 'pdfform', '--hidden-import', 'cryptography', '--hidden-import', 'pdf_stage', '--hidden-import', 'page_organizer', '--hidden-import', 'onnxruntime', '--hidden-import', 'pypdfium2', '--hidden-import', 'subtitles', '--hidden-import', 'archives', '--hidden-import', 'documents', '--hidden-import', 'spreadsheets', '--hidden-import', 'epub', '--hidden-import', 'slides', '--hidden-import', 'office', '--hidden-import', 'video', '--hidden-import', 'movefiles', '--hidden-import', 'updater', '--hidden-import', 'update_ui', '--hidden-import', 'pptx', '--collect-data', 'pptx', '--hidden-import', 'openpyxl', *data_args, 'app.py',
], check=True)

dest = root / 'dist' / 'ArquivoLocal'
# Programas externos entram como pastas inteiras, sem o PyInstaller analisá-los (evita DLLs duplicadas na raiz: ~70 MB).
internal = dest / '_internal'
if has_tesseract:
    shutil.copytree(root / 'tesseract', internal / 'tesseract', dirs_exist_ok=True)
if has_ffmpeg:
    shutil.copytree(root / 'ffmpeg', internal / 'ffmpeg', dirs_exist_ok=True, ignore=shutil.ignore_patterns('ffplay.exe'))
if has_libreoffice:
    shutil.copytree(root / 'libreoffice', internal / 'libreoffice', dirs_exist_ok=True)     # office.bundled_soffice() procura aqui
# Renderizador OpenGL por software do Qt (20 MB): o app usa só janelas comuns (QtWidgets), que não precisam dele.
(internal / 'PySide6' / 'opengl32sw.dll').unlink(missing_ok=True)
licenses = dest / 'licenses'
licenses.mkdir(exist_ok=True)
if has_libreoffice:       # MPL-2.0: textos de licença e a origem (url + SHA-256) acompanham o LibreOffice
    (licenses / 'LibreOffice').mkdir(exist_ok=True)
    for item in (root / 'libreoffice').iterdir():
        if item.is_file() and (item.suffix.lower() in ('.txt', '.html', '.md') or item.name.upper().startswith(('LICENSE', 'COPYING', 'CREDITS', 'ORIGEM'))):
            shutil.copyfile(item, licenses / 'LibreOffice' / item.name)
shutil.copyfile(root / 'LICENSE', dest / 'LICENSE')
shutil.copyfile(root / 'LICENSE', licenses / 'GPL-3.0.txt')
shutil.copyfile(root / 'README.md', dest / 'LEIA-ME.md')
shutil.copyfile(root / 'NOTICE', dest / 'NOTICE')
shutil.copyfile(root / 'THIRD_PARTY_NOTICES.md', dest / 'THIRD_PARTY_NOTICES.md')
shutil.copytree(root / 'licenses', licenses / 'explicit', dirs_exist_ok=True)

source = dest / 'source' / 'Desktop'
source.mkdir(parents=True, exist_ok=True)
shutil.copyfile(root / 'LICENSE', dest / 'source' / 'LICENSE')
shutil.copyfile(root / 'NOTICE', dest / 'source' / 'NOTICE')
shutil.copyfile(root / 'THIRD_PARTY_NOTICES.md', dest / 'source' / 'THIRD_PARTY_NOTICES.md')
shutil.copyfile(root / 'docs' / 'PROJECT_GOALS.md', dest / 'source' / 'PROJECT_GOALS.md')
shutil.copyfile(root / 'docs' / 'IMPLEMENTATION_ROADMAP.md', dest / 'source' / 'IMPLEMENTATION_ROADMAP.md')
shutil.copyfile(root / 'README.md', source / 'README.md')
shutil.copyfile(root / 'RELEASE.md', source / 'RELEASE.md')
shutil.copyfile(root / 'NOTICE', source / 'NOTICE')
shutil.copyfile(root / 'THIRD_PARTY_NOTICES.md', source / 'THIRD_PARTY_NOTICES.md')
shutil.copytree(root / 'licenses', source / 'licenses', dirs_exist_ok=True)
shutil.copytree(root / 'assets', source / 'assets', dirs_exist_ok=True)           # ícone do aplicativo (1.1.0)
shutil.copytree(root / 'models', source / 'models', dirs_exist_ok=True)           # modelo da remoção de fundo (0.9.25)
shutil.copytree(root / 'tessdata', source / 'tessdata', dirs_exist_ok=True)      # dados de idioma do OCR (0.9.22)
shutil.copytree(root / 'tests', source / 'tests', ignore=shutil.ignore_patterns('__pycache__'))
shutil.copytree(root / 'tools', source / 'tools', ignore=shutil.ignore_patterns('__pycache__'), dirs_exist_ok=True)           # suíte de qualidade de imagem (0.9.26)
shutil.copytree(root / 'instalador', source / 'instalador', dirs_exist_ok=True)          # kit de instalação do Windows (0.9.26)
for path in root.glob('*.py'):
    shutil.copyfile(path, source / path.name)
shutil.copyfile(root / 'requirements.txt', source / 'requirements.txt')
shutil.copyfile(root / 'requirements-dev.txt', source / 'requirements-dev.txt')

versions = {}
for name in ['Pillow', 'pypdf', 'cryptography', 'cffi', 'pycparser', 'resvg-py', 'pillow-heif', 'pypdfium2', 'numpy', 'onnxruntime', 'PySide6-Essentials', 'shiboken6', 'pywin32', 'pyinstaller']:
    distribution = importlib.metadata.distribution(name)
    versions[name] = distribution.version
    for item in distribution.files or []:
        if 'license' in str(item).lower() or 'copying' in str(item).lower():
            license_file = Path(distribution.locate_file(item))
            if license_file.is_file():
                target = licenses / name / str(item).replace('..', '_')
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(license_file, target)
(dest / 'dependencies.json').write_text(json.dumps(versions, indent=2), encoding='utf-8')

archive_base = root / 'dist' / f'Arquivo-Local-{VERSION}-Windows-x64'
archive = shutil.make_archive(str(archive_base), 'zip', root_dir=root / 'dist', base_dir='ArquivoLocal')
archive_path = Path(archive)
archive_path.with_name(archive_path.name + '.sha256').write_text(
    hashlib.sha256(archive_path.read_bytes()).hexdigest() + '  ' + archive_path.name + '\n',
    encoding='ascii',
)
print(archive)
