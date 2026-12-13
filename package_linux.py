"""Gera o AppImage do Linux (x86_64): PyInstaller (onedir) + FFmpeg LGPL embutido + AppDir + appimagetool.

Uso (numa máquina Linux, de preferência Ubuntu 22.04 para a compatibilidade de glibc):
    python package_linux.py
Procura, ao lado deste script, as pastas opcionais «ffmpeg/» (bin/ffmpeg + lib/*.so, build LGPL), «tesseract/» e «libreoffice/»
(program/soffice). O appimagetool vem da variável APPIMAGETOOL ou do PATH (tools/baixar_dependencias_linux.sh baixa o FFmpeg).
"""
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

from engine import VERSION

root = Path(__file__).resolve().parent
os.chdir(root)
if not sys.platform.startswith('linux'):
    raise SystemExit('Execute este script no Linux para gerar o AppImage.')

# Módulos importados dentro de funções (o PyInstaller não os vê sozinho). Mantidos em sincronia com package.py (tests/test_appimage_kit.py confere).
HIDDEN = ['vector_qt', 'vector_resvg', 'pillow_heif', 'PySide6.QtSvg', 'ocr', 'illustrator', 'metafile', 'bgremove', 'winjob', 'pdfinfo', 'pdfcompress',
          'pdfstamp', 'pdfredact', 'pdfform', 'cryptography', 'pdf_stage', 'page_organizer', 'onnxruntime', 'pypdfium2', 'subtitles', 'archives', 'documents',
          'spreadsheets', 'epub', 'slides', 'office', 'video', 'movefiles', 'updater', 'update_ui', 'pptx', 'openpyxl']
# Tipos que aparecem em «Abrir com…» do gerenciador de arquivos (o app recebe os caminhos por --send-to).
DESKTOP_MIME = ';'.join([
    'image/jpeg', 'image/png', 'image/gif', 'image/webp', 'image/bmp', 'image/tiff', 'image/svg+xml', 'image/heif', 'image/heic', 'image/avif',
    'application/pdf', 'audio/mpeg', 'audio/flac', 'audio/ogg', 'audio/x-wav', 'audio/mp4', 'audio/x-opus+ogg', 'video/mp4', 'video/x-matroska',
    'video/webm', 'video/quicktime', 'application/zip', 'application/x-tar', 'application/gzip', 'application/epub+zip',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    'application/vnd.openxmlformats-officedocument.presentationml.presentation', 'application/vnd.oasis.opendocument.text',
    'application/vnd.oasis.opendocument.spreadsheet', 'application/vnd.oasis.opendocument.presentation', 'application/x-subrip', 'text/vtt']) + ';'
COLLECT = ['pypdf', 'resvg_py', 'pillow_heif', 'pypdfium2', 'pypdfium2_raw', 'onnxruntime', 'numpy']

has_ffmpeg = (root / 'ffmpeg' / 'bin' / 'ffmpeg').is_file() or (root / 'ffmpeg' / 'ffmpeg').is_file()
if has_ffmpeg:
    import mediatools
    mediatools.reset_cache()
    build = mediatools.build_info()
    if not build or build['license'] != 'lgpl':
        raise SystemExit('A pasta «ffmpeg» não tem um build LGPL (sem --enable-gpl/--enable-nonfree); o AppImage não será gerado.')
else:
    print('AVISO: pasta «ffmpeg» ausente; o AppImage sairá sem FFmpeg (as ferramentas de áudio e vídeo ficam indisponíveis).')
has_tesseract = (root / 'tesseract').is_dir()
has_libreoffice = (root / 'libreoffice' / 'program' / 'soffice').is_file()

command = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--onedir', '--name', 'ArquivoLocal']
for name in COLLECT:
    command += ['--collect-all', name]
for name in HIDDEN:
    command += ['--hidden-import', name]
command += ['--collect-data', 'pptx', '--add-data', f'tessdata{os.pathsep}tessdata', '--add-data', f'models{os.pathsep}models', 'app.py']
subprocess.run(command, check=True)

dest = root / 'dist' / 'ArquivoLocal'
internal = dest / '_internal'
if has_ffmpeg:
    shutil.copytree(root / 'ffmpeg', internal / 'ffmpeg', dirs_exist_ok=True, symlinks=True, ignore=shutil.ignore_patterns('ffplay'))
if has_tesseract:
    shutil.copytree(root / 'tesseract', internal / 'tesseract', dirs_exist_ok=True, symlinks=True)
if has_libreoffice:
    shutil.copytree(root / 'libreoffice', internal / 'libreoffice', dirs_exist_ok=True, symlinks=True)

licenses = dest / 'licenses'
licenses.mkdir(exist_ok=True)
if has_tesseract and (root / 'tesseract' / 'licenses').is_dir():      # textos «copyright» dos pacotes do apt copiados junto com o Tesseract
    shutil.copytree(root / 'tesseract' / 'licenses', licenses / 'Tesseract', dirs_exist_ok=True)
if has_libreoffice:       # MPL-2.0: textos de licença e a origem (url + SHA-256) acompanham o LibreOffice
    (licenses / 'LibreOffice').mkdir(exist_ok=True)
    for item in (root / 'libreoffice').iterdir():
        if item.is_file() and (item.suffix.lower() in ('.txt', '.html', '.md') or item.name.upper().startswith(('LICENSE', 'COPYING', 'CREDITS', 'NOTICE', 'ORIGEM'))):
            shutil.copyfile(item, licenses / 'LibreOffice' / item.name)
for name in ('LICENSE', 'NOTICE', 'THIRD_PARTY_NOTICES.md'):
    shutil.copyfile(root / name, dest / name)
shutil.copyfile(root / 'LICENSE', licenses / 'GPL-3.0.txt')
shutil.copyfile(root / 'README.md', dest / 'LEIA-ME.md')
shutil.copytree(root / 'licenses', licenses / 'explicit', dirs_exist_ok=True)
# GPL-3.0: o código-fonte acompanha o programa.
source = dest / 'source' / 'Desktop'
source.mkdir(parents=True, exist_ok=True)
for path in root.glob('*.py'):
    shutil.copyfile(path, source / path.name)
for name in ('README.md', 'RELEASE.md', 'LICENSE', 'NOTICE', 'THIRD_PARTY_NOTICES.md', 'requirements.txt', 'requirements-dev.txt'):
    shutil.copyfile(root / name, source / name)
for folder in ('licenses', 'models', 'tessdata', 'tools', 'instalador', 'docs'):
    shutil.copytree(root / folder, source / folder, dirs_exist_ok=True, ignore=shutil.ignore_patterns('__pycache__'))
shutil.copytree(root / 'tests', source / 'tests', dirs_exist_ok=True, ignore=shutil.ignore_patterns('__pycache__'))

# AppDir
appdir = root / 'dist' / 'AppDir'
if appdir.exists():
    shutil.rmtree(appdir)
shutil.copytree(dest, appdir / 'usr' / 'lib' / 'arquivo-local', symlinks=True)
run = appdir / 'AppRun'
run.write_text('#!/bin/sh\n# Só comandos internos do shell (nada de readlink/dirname): funciona até com o PATH vazio.\nHERE="${APPDIR:-${0%/*}}"\nexec "$HERE/usr/lib/arquivo-local/ArquivoLocal" "$@"\n', encoding='utf-8')
run.chmod(0o755)
(appdir / 'arquivo-local.desktop').write_text(
    '[Desktop Entry]\nType=Application\nName=Arquivo Local\nName[pt_BR]=Arquivo Local\nComment=Conversor e ferramentas de arquivos, offline\n'
    'Comment[pt_BR]=Conversor e ferramentas de arquivos, offline\nExec=ArquivoLocal --send-to %F\nIcon=arquivo-local\nCategories=Utility;\nTerminal=false\n'
    f'MimeType={DESKTOP_MIME}\n', encoding='utf-8')
from PIL import Image, ImageDraw
icon = Image.new('RGBA', (256, 256), (0, 0, 0, 0))
draw = ImageDraw.Draw(icon)
draw.rounded_rectangle((16, 16, 240, 240), radius=48, fill=(37, 99, 235, 255))
draw.rounded_rectangle((72, 56, 184, 200), radius=14, fill=(255, 255, 255, 255))
draw.polygon([(150, 56), (184, 90), (150, 90)], fill=(191, 208, 250, 255))
for y in (118, 144, 170):
    draw.rectangle((92, y, 164, y + 8), fill=(37, 99, 235, 255))
icon.save(appdir / 'arquivo-local.png')
shutil.copyfile(appdir / 'arquivo-local.png', appdir / '.DirIcon')

tool = os.environ.get('APPIMAGETOOL') or shutil.which('appimagetool')
if not tool:
    raise SystemExit('appimagetool não encontrado (defina APPIMAGETOOL ou ponha no PATH). A pasta dist/AppDir está pronta.')
output = root / 'dist' / f'Arquivo-Local-{VERSION}-x86_64.AppImage'
subprocess.run([tool, str(appdir), str(output)], check=True, env={**os.environ, 'ARCH': 'x86_64', 'APPIMAGE_EXTRACT_AND_RUN': '1'})
output.with_name(output.name + '.sha256').write_text(hashlib.sha256(output.read_bytes()).hexdigest() + '  ' + output.name + '\n', encoding='ascii')
print(output)
