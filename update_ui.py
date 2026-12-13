"""Interface da atualização (menu da bandeja, avisos e download). A lógica e a rede ficam em `updater.py`."""
from __future__ import annotations

import tempfile
import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, QStandardPaths, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices
from PySide6.QtWidgets import QMessageBox, QProgressDialog

import devlog
import engine
import updater


class UpdateController(QObject):
    _checked = Signal(object, str, bool)      # info | None, erro, manual
    _progress = Signal(int, int)
    _downloaded = Signal(str, str)            # caminho, erro

    def __init__(self, app, quit_app, parent=None):
        super().__init__(parent)
        self.app, self.quit_app = app, quit_app
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
        self.folder = Path(folder or tempfile.gettempdir())
        self.state = updater.load_state(self.folder)
        self.busy = False
        self.cancel = False
        self.progress_dialog = None
        self._checked.connect(self._on_checked)
        self._progress.connect(self._on_progress)
        self._downloaded.connect(self._on_downloaded)

    # ----- menu -----
    def add_menu_actions(self, menu) -> None:
        check_now = QAction('Verificar atualizações agora', menu)
        check_now.triggered.connect(lambda: self.check(manual=True))
        auto = QAction('Verificar atualizações a cada 4 dias', menu)
        auto.setCheckable(True)
        auto.setChecked(bool(self.state.get('enabled', True)))
        auto.toggled.connect(self._set_auto)
        self.auto_action = auto
        menu.addAction(check_now)
        menu.addAction(auto)

    def auto_enabled(self) -> bool:
        return bool(self.state.get('enabled', True))

    def last_check(self) -> float:
        """Instante (epoch) da última verificação concluída, 0 se nunca."""
        try:
            return float(self.state.get('last_check', 0) or 0)
        except (TypeError, ValueError):
            return 0.0

    def set_auto(self, enabled: bool) -> None:
        """Liga/desliga a verificação automática (usado pela janela de Configuração); mantém o item da bandeja igual."""
        action = getattr(self, 'auto_action', None)
        if action is not None and action.isChecked() != bool(enabled):
            action.setChecked(bool(enabled))          # dispara _set_auto
            return
        self._set_auto(enabled)

    def _set_auto(self, enabled: bool) -> None:
        self.state['enabled'] = bool(enabled)
        self._save()

    def _save(self) -> None:
        try:
            updater.save_state(self.folder, self.state)
        except OSError:
            pass

    # ----- verificação -----
    def start_background(self, delay_ms: int = 20_000) -> None:
        """Depois da abertura: consulta em silêncio só se estiver ligado e passados 4 dias."""
        QTimer.singleShot(delay_ms, lambda: self.check(manual=False) if updater.due(self.state) else None)

    def check(self, manual: bool) -> None:
        if self.busy:
            return
        if not updater.configured():
            if manual:
                QMessageBox.information(None, 'Atualizações', 'A atualização automática ainda não está ativa nesta versão. Baixe as versões novas na página do projeto.')
            return
        self.busy = True

        def work():
            try:
                info, error = updater.check(engine.VERSION), ''
            except updater.UpdateError as exc:
                info, error = None, str(exc)
            except Exception:
                info, error = None, 'Não foi possível verificar as atualizações.'
            self._checked.emit(info, error, manual)

        threading.Thread(target=work, name='verificar-atualizacao', daemon=True).start()

    def _on_checked(self, info, error: str, manual: bool) -> None:
        self.busy = False
        devlog.log('atualizacao', resultado=('erro: ' + error) if error else ('nenhuma versão nova' if info is None else 'versão nova ' + str(info.version)), manual=manual)
        if not error:
            self.state['last_check'] = time.time()      # falha de rede não conta: tenta de novo na próxima abertura
            self._save()
        if error:
            if manual:
                QMessageBox.warning(None, 'Atualizações', error)
            return
        if info is None:
            if manual:
                QMessageBox.information(None, 'Atualizações', f'Você já está na versão mais recente ({engine.VERSION}).')
            return
        if not manual and self.state.get('skipped') == info.version:
            return
        self._offer(info)

    def _offer(self, info) -> None:
        box = QMessageBox()
        box.setWindowTitle('Atualização disponível')
        box.setText(f'Há uma versão nova: {info.version} (você usa {engine.VERSION}).')
        box.setInformativeText((info.notes or 'Sem notas.')[:600])
        install = box.addButton('Baixar e instalar' if info.can_install else 'Abrir a página', QMessageBox.ButtonRole.AcceptRole)
        box.addButton('Depois', QMessageBox.ButtonRole.RejectRole)
        skip = box.addButton('Pular esta versão', QMessageBox.ButtonRole.DestructiveRole)
        box.exec()
        if box.clickedButton() is skip:
            self.state['skipped'] = info.version
            self._save()
        elif box.clickedButton() is install:
            if info.can_install:
                self._download(info)
            else:
                QDesktopServices.openUrl(QUrl(info.page_url or f'https://github.com/{updater.REPOSITORY}/releases'))

    # ----- download -----
    def _download(self, info) -> None:
        self.cancel = False
        dialog = QProgressDialog('Baixando a atualização…', 'Cancelar', 0, 100)
        dialog.setWindowTitle('Atualização')
        dialog.setMinimumDuration(0)
        dialog.canceled.connect(lambda: setattr(self, 'cancel', True))
        dialog.show()
        self.progress_dialog = dialog
        target = Path(tempfile.gettempdir()) / 'arquivo-local-atualizacao'

        def work():
            try:
                path = updater.download(info, target, lambda done, total: self._progress.emit(done, total), lambda: self.cancel)
                self._downloaded.emit(str(path), '')
            except updater.UpdateError as exc:
                self._downloaded.emit('', str(exc))
            except Exception:
                self._downloaded.emit('', 'Não foi possível baixar a atualização.')

        threading.Thread(target=work, name='baixar-atualizacao', daemon=True).start()

    def _on_progress(self, done: int, total: int) -> None:
        if self.progress_dialog is not None and total:
            self.progress_dialog.setValue(int(done * 100 / total))

    def _on_downloaded(self, path: str, error: str) -> None:
        devlog.log('atualizacao', resultado=('download falhou: ' + error) if error else 'instalador baixado e conferido')
        if self.progress_dialog is not None:
            self.progress_dialog.close()
            self.progress_dialog = None
        if error:
            if not self.cancel:
                QMessageBox.warning(None, 'Atualização', error)
            return
        answer = QMessageBox.question(None, 'Atualização pronta', 'O instalador foi baixado e conferido. O Arquivo Local será fechado para instalar a versão nova. Continuar?')
        if answer == QMessageBox.StandardButton.Yes:
            try:
                updater.launch_installer(path)
            except updater.UpdateError as exc:
                QMessageBox.warning(None, 'Atualização', str(exc))
                return
            self.quit_app()
