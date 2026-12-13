"""Ícone do aplicativo: janela, barra de tarefas e bandeja (arquivos em assets/icone/, gerados por tools/gerar_icone.py)."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap

APP_ID = 'ArquivoLocal.App'      # identificador do Windows: agrupa as janelas na barra de tarefas e usa o ícone do app
TAMANHOS = (16, 32, 64, 256, 512)


def assets_dir() -> Path | None:
    """Pasta assets/icone: dentro do pacote (PyInstaller) ou ao lado dos fontes."""
    for raw in (getattr(sys, '_MEIPASS', None), Path(sys.executable).parent if getattr(sys, 'frozen', False) else None, Path(__file__).resolve().parent):
        if not raw:
            continue
        for base in (Path(raw), Path(raw) / '_internal'):
            folder = base / 'assets' / 'icone'
            if folder.is_dir():
                return folder
    return None


def _fallback() -> QIcon:
    """Só se os arquivos faltarem (pacote incompleto): chapa laranja simples, para a janela nunca ficar sem ícone."""
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor('#ff5a00'))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(2, 2, 60, 60, 14, 14)
    painter.end()
    return QIcon(pixmap)


def app_icon() -> QIcon:
    folder = assets_dir()
    if folder is None:
        return _fallback()
    icon = QIcon()
    for size in TAMANHOS:
        path = folder / f'arquivo-local-{size}.png'
        if path.is_file():
            icon.addFile(str(path))
    return icon if not icon.isNull() else _fallback()


def set_windows_app_id() -> bool:
    """Define o AppUserModelID do processo (só no Windows; antes de criar janelas). Devolve True se aplicou."""
    if sys.platform != 'win32':
        return False
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        return True
    except Exception:
        return False
