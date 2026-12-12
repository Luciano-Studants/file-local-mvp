"""Smoke do pacote Linux. Uso: python smoke_package_linux.py <caminho do executável ArquivoLocal ou do .AppImage>

O AppImage roda com APPIMAGE_EXTRACT_AND_RUN=1 (sem FUSE). Confere a janela (--smoke-test), uma conversão PNG→JPEG no worker e,
se o FFmpeg estiver embutido, uma conversão WAV→MP3 com o PATH vazio (só vale o FFmpeg de dentro do pacote)."""
import json
import os
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

from PIL import Image

if len(sys.argv) != 2 or not Path(sys.argv[1]).is_file():
    raise SystemExit('uso: python smoke_package_linux.py <executável ou .AppImage>')
executable = str(Path(sys.argv[1]).resolve())
env = {**os.environ, 'APPIMAGE_EXTRACT_AND_RUN': '1', 'QT_QPA_PLATFORM': 'offscreen'}
subprocess.run([executable, '--smoke-test'], check=True, timeout=120, env=env)


def worker(job, extra_env=None):
    result = subprocess.run([executable, '--worker'], input=json.dumps(job), text=True, capture_output=True, timeout=120, env={**env, **(extra_env or {})})
    if result.returncode != 0:
        raise RuntimeError(result.stderr or result.stdout)
    data = json.loads(result.stdout)
    assert data['ok'], data
    return data


with tempfile.TemporaryDirectory() as folder:
    source = Path(folder) / 'entrada.png'
    Image.new('RGB', (20, 20), 'orange').save(source)
    data = worker({'paths': [str(source)], 'target': 'JPEG', 'output': folder})
    with Image.open(data['outputs'][0]) as image:
        assert image.size == (20, 20)
    print('PASS: conversão PNG para JPEG no worker')

    if os.environ.get('SMOKE_FFMPEG') == '1':
        wav = Path(folder) / 'entrada.wav'
        with wave.open(str(wav), 'wb') as audio:
            audio.setnchannels(1)
            audio.setsampwidth(2)
            audio.setframerate(8000)
            audio.writeframes(bytes(16000))
        data = worker({'paths': [str(wav)], 'target': 'Convert Audio', 'output': folder}, {'PATH': ''})
        assert Path(data['outputs'][0]).stat().st_size > 0
        print('PASS: FFmpeg embutido converteu WAV para MP3')
# Programas embutidos (só dá para olhar por dentro na pasta, não no AppImage fechado): rodam sem nada do sistema.
inside = Path(executable).parent / '_internal'
tesseract = inside / 'tesseract' / 'tesseract'
if tesseract.is_file():
    result = subprocess.run([str(tesseract), '--list-langs', '--tessdata-dir', str(inside / 'tessdata')], capture_output=True, text=True, timeout=60, env={'PATH': ''})
    assert result.returncode == 0 and 'eng' in result.stdout, result.stderr or result.stdout
    print('PASS: Tesseract embutido rodou com o PATH vazio e achou os idiomas')
soffice = inside / 'libreoffice' / 'program' / 'soffice'
if soffice.is_file():
    import openpyxl
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / 'texto.txt').write_text('Olá, Arquivo Local.\n', encoding='utf-8')
        book = openpyxl.Workbook()
        book.active['A1'] = 'Arquivo Local'
        book.save(Path(folder) / 'planilha.xlsx')
        for source, expected in (('texto.txt', 'texto.pdf'), ('planilha.xlsx', 'planilha.pdf')):
            result = subprocess.run([str(soffice), '--headless', '--norestore', '--nolockcheck', '--nodefault', f'-env:UserInstallation={(Path(folder) / "perfil").as_uri()}',
                                     '--convert-to', 'pdf', '--outdir', folder, str(Path(folder) / source)], capture_output=True, text=True, timeout=300)
            pdf = Path(folder) / expected
            assert pdf.is_file() and pdf.read_bytes()[:4] == b'%PDF', result.stderr or result.stdout
    print('PASS: LibreOffice embutido converteu texto e planilha em PDF')
print('PASS: smoke do pacote Linux')
