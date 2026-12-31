"""Diagnóstico do ambiente (sem Qt): versão, sistema, bibliotecas e programas embutidos, em texto para copiar e colar.

Nada aqui lê arquivos do usuário nem usa a rede. O texto não leva senhas nem nomes de arquivos; a pasta pessoal do
usuário é trocada por «~» para o relatório poder ser compartilhado sem expor o nome da conta.
"""
from __future__ import annotations

import importlib.metadata
import os
import platform
import sys
from pathlib import Path

from engine import VERSION

LIBRARIES = ('Pillow', 'pypdf', 'pypdfium2', 'cryptography', 'PySide6-Essentials', 'numpy', 'onnxruntime', 'openpyxl', 'python-pptx')


def mask_home(text: str) -> str:
    """Troca a pasta pessoal por «~» (nos dois estilos de barra)."""
    home = str(Path.home())
    if not home or home in ('/', '\\'):
        return text
    variants = {home, home.replace('\\', '/'), home.replace('/', '\\')}
    variants |= {v.replace('\\', '\\\\') for v in variants if '\\' in v}      # «C:\\\\Users\\\\x» dentro de listas e JSON
    for variant in sorted(variants, key=len, reverse=True):
        text = text.replace(variant, '~')
    return text


IMPORT_NAMES = {'Pillow': 'PIL', 'PySide6-Essentials': 'PySide6', 'python-pptx': 'pptx'}


def _library_versions() -> dict[str, str]:
    """Versão pelos metadados; no app empacotado (PyInstaller) eles podem faltar, então confere se o módulo importa."""
    found = {}
    for name in LIBRARIES:
        try:
            found[name] = importlib.metadata.version(name)
            continue
        except importlib.metadata.PackageNotFoundError:
            pass
        module = IMPORT_NAMES.get(name, name.replace('-', '_'))
        try:
            loaded = importlib.import_module(module)
        except Exception:
            found[name] = 'não instalada'
            continue
        found[name] = str(getattr(loaded, '__version__', '') or getattr(loaded, 'VERSION', '') or 'instalada (versão não informada)')
    return found


def _components() -> dict[str, str]:
    """Programas externos: onde estão (embutidos no pacote ou do sistema) e, no FFmpeg, a licença do build."""
    import mediatools
    import ocr
    import office
    out: dict[str, str] = {}
    try:
        info = mediatools.build_info()
    except Exception as error:                      # build ilegível não pode derrubar o diagnóstico
        info, out['FFmpeg'] = None, f'erro ao ler: {str(error)[:80]}'
    if info:
        out['FFmpeg'] = f"{info.get('version', '?')} (licença {str(info.get('license', '?')).upper()})"
    elif 'FFmpeg' not in out:
        out['FFmpeg'] = 'não encontrado'
    tesseract = ocr.find_tesseract()
    out['Tesseract (OCR)'] = ('embutido no pacote' if tesseract and 'tesseract' in Path(tesseract).parent.name.lower() and getattr(sys, 'frozen', False) else 'encontrado no sistema') if tesseract else 'não encontrado'
    soffice = office.find_soffice()
    out['LibreOffice'] = ('embutido no pacote' if office.bundled_soffice() else 'encontrado no sistema') if soffice else 'não encontrado'
    return out


def collect(settings: dict | None = None, with_components: bool = True) -> dict:
    info = {
        'app': VERSION,
        'sistema': f'{platform.system()} {platform.release()} ({platform.machine()})',
        'python': platform.python_version(),
        'empacotado': bool(getattr(sys, 'frozen', False)),
        'bibliotecas': _library_versions(),
        'componentes': _components() if with_components else {},
        'preferencias': dict(settings or {}),
    }
    return info


def format_report(info: dict) -> str:
    """Relatório em Markdown (pt-BR) pronto para colar num chat ou numa issue."""
    lines = ['# Diagnóstico — Arquivo Local', '',
             f"- **Versão do app:** {info['app']} ({'pacote instalado' if info['empacotado'] else 'rodando dos fontes'})",
             f"- **Sistema:** {info['sistema']}",
             f"- **Python:** {info['python']}", '', '## Programas embutidos']
    for name, value in info['componentes'].items():
        lines.append(f'- {name}: {value}')
    if not info['componentes']:
        lines.append('- (não verificados)')
    lines += ['', '## Bibliotecas']
    lines += [f'- {name}: {value}' for name, value in info['bibliotecas'].items()]
    if info['preferencias']:
        lines += ['', '## Preferências']
        lines += [f'- {name}: {value}' for name, value in info['preferencias'].items()]
    return mask_home('\n'.join(lines) + '\n')
