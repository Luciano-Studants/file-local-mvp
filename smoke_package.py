"""Smoke-test the generated Windows GUI and one packaged image conversion."""
import json
import os
import subprocess
import tempfile
import wave
from pathlib import Path

from PIL import Image

if os.name != 'nt':
    raise SystemExit('Execute este teste em Windows; o pacote Windows não pode ser validado no Sandbox Linux.')

root = Path(__file__).resolve().parent
executable = root / 'dist' / 'ArquivoLocal' / 'ArquivoLocal.exe'
subprocess.run([str(executable), '--smoke-test'], check=True, timeout=30)

with tempfile.TemporaryDirectory() as folder:
    source = Path(folder) / 'entrada.png'
    Image.new('RGB', (20, 20), 'orange').save(source)
    result = subprocess.run(
        [str(executable), '--worker'],
        input=json.dumps({'paths': [str(source)], 'target': 'JPEG', 'output': folder}),
        text=True,
        capture_output=True,
        timeout=30,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr or result.stdout)
    data = json.loads(result.stdout)
    assert data['ok'], data
    output = Path(data['outputs'][0])
    with Image.open(output) as image:
        assert image.size == (20, 20)

# Se o pacote foi gerado com FFmpeg, o programa empacotado precisa achá-lo e convertê-lo de verdade (sem o FFmpeg do PATH).
if (root / 'ffmpeg').is_dir():
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / 'entrada.wav'
        with wave.open(str(source), 'wb') as audio:
            audio.setnchannels(1)
            audio.setsampwidth(2)
            audio.setframerate(8000)
            audio.writeframes(bytes(16000))
        system_only = str(Path(os.environ['SystemRoot']) / 'System32')
        result = subprocess.run(
            [str(executable), '--worker'],
            input=json.dumps({'paths': [str(source)], 'target': 'Convert Audio', 'output': folder}),
            text=True,
            capture_output=True,
            timeout=60,
            env={**os.environ, 'PATH': system_only},
        )
        if result.returncode != 0:
            raise RuntimeError(result.stderr or result.stdout)
        data = json.loads(result.stdout)
        assert data['ok'], data
        assert Path(data['outputs'][0]).stat().st_size > 0
    print('PASS: FFmpeg empacotado converteu WAV para MP3')

# LibreOffice embutido: o soffice DENTRO do pacote precisa converter um texto em PDF de verdade (sem o do sistema).
packaged_office = executable.parent / '_internal' / 'libreoffice' / 'program' / 'soffice.exe'
if (root / 'libreoffice').is_dir():
    assert packaged_office.is_file(), 'libreoffice/ foi gerado mas não entrou no pacote'
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / 'texto.txt'
        source.write_text('Olá, Arquivo Local.\n', encoding='utf-8')
        profile = Path(folder) / 'perfil'
        result = subprocess.run(
            [str(packaged_office), '--headless', '--norestore', '--nolockcheck', '--nodefault', f'-env:UserInstallation={profile.as_uri()}',
             '--convert-to', 'pdf', '--outdir', folder, str(source)],
            capture_output=True, text=True, timeout=240,
        )
        pdf = Path(folder) / 'texto.pdf'
        assert pdf.is_file() and pdf.read_bytes()[:4] == b'%PDF', result.stderr or result.stdout
    with tempfile.TemporaryDirectory() as folder:      # Calc também (planilha → PDF), para a poda não ter quebrado um módulo
        import openpyxl
        book = openpyxl.Workbook()
        book.active['A1'] = 'Arquivo Local'
        book.save(Path(folder) / 'planilha.xlsx')
        result = subprocess.run(
            [str(packaged_office), '--headless', '--norestore', '--nolockcheck', '--nodefault', f'-env:UserInstallation={(Path(folder) / "perfil").as_uri()}',
             '--convert-to', 'pdf', '--outdir', folder, str(Path(folder) / 'planilha.xlsx')],
            capture_output=True, text=True, timeout=240,
        )
        pdf = Path(folder) / 'planilha.pdf'
        assert pdf.is_file() and pdf.read_bytes()[:4] == b'%PDF', result.stderr or result.stdout
    print('PASS: LibreOffice empacotado converteu texto em PDF')
    print('PASS: LibreOffice empacotado converteu planilha em PDF')

print('PASS: janela empacotada e conversão PNG para JPEG no worker')
