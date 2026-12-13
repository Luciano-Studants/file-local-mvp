"""Janela «Configuração»: atalhos, preferências gerais, atualizações e informações do app (abas)."""
from __future__ import annotations

import os
import time
from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QLabel, QPushButton, QTabWidget, QVBoxLayout, QWidget

import diagnostics
import shell_integration
import theme
from engine import VERSION
from global_hotkey import HOTKEY_PRESETS
from widgets import ChipGroup


class SettingsDialog(QDialog):
    """Mostra o estado real de cada opção e só altera algo quando o usuário aperta o botão correspondente (ou salva)."""

    def __init__(self, tray_app, parent=None, registry=None):
        super().__init__(parent)
        self.tray_app = tray_app
        self.registry = registry                      # injetável nos testes; None = winreg real (só Windows)
        self.setWindowTitle('Configuração')
        self.setMinimumSize(600, 520)
        self.setStyleSheet(theme.panel_stylesheet())
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        title = QLabel('Configuração'); title.setObjectName('PageTitle'); layout.addWidget(title)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_shortcuts_tab(), 'Atalhos')
        self.tabs.addTab(self._build_general_tab(), 'Geral')
        self.tabs.addTab(self._build_updates_tab(), 'Atualizações')
        self.tabs.addTab(self._build_about_tab(), 'Sobre')
        layout.addWidget(self.tabs, 1)

        self.message = QLabel(''); self.message.setWordWrap(True); layout.addWidget(self.message)
        buttons = QHBoxLayout(); buttons.addStretch(1)
        close = QPushButton('Fechar'); close.clicked.connect(self.reject)
        self.apply_button = QPushButton('Salvar preferências'); self.apply_button.setObjectName('Primary')
        self.apply_button.clicked.connect(self.apply)
        buttons.addWidget(close); buttons.addWidget(self.apply_button)
        layout.addLayout(buttons)
        self.refresh()
        self.resize(640, 560)

    # ------------------------------------------------------------------ abas
    @staticmethod
    def _heading(text: str) -> QLabel:
        label = QLabel(text); label.setStyleSheet('font-weight:600;font-size:14px;padding-top:6px'); return label

    @staticmethod
    def _note(text: str) -> QLabel:
        label = QLabel(text); label.setObjectName('Muted'); label.setWordWrap(True); return label

    @staticmethod
    def _page() -> tuple[QWidget, QVBoxLayout]:
        page = QWidget(); box = QVBoxLayout(page); box.setContentsMargins(4, 14, 4, 6); box.setSpacing(10)
        return page, box

    def _build_shortcuts_tab(self) -> QWidget:
        page, layout = self._page()
        layout.addWidget(self._note('Segurar Shift abre a roda de conversões. O atalho abaixo abre a roda de ferramentas do arquivo selecionado. '
                                    'Há também formas que não dependem do teclado.'))
        layout.addWidget(self._heading('Atalho global das ferramentas'))
        self.hotkey_chips = ChipGroup(HOTKEY_PRESETS, per_row=3)
        current = self.tray_app.settings.hotkey
        if current in HOTKEY_PRESETS:
            self.hotkey_chips.setCurrentIndex(HOTKEY_PRESETS.index(current))
        else:
            self.hotkey_chips.addItem(current); self.hotkey_chips.setCurrentIndex(self.hotkey_chips.count() - 1)
        layout.addWidget(self.hotkey_chips)
        self.hotkey_status = QLabel(); self.hotkey_status.setWordWrap(True); self.hotkey_status.setObjectName('Caption')
        layout.addWidget(self.hotkey_status)
        self.middle_check = QCheckBox('Shift + botão do meio do mouse abre as ferramentas')
        self.middle_check.setChecked(self.tray_app.settings.middle_click)
        layout.addWidget(self.middle_check)

        layout.addWidget(self._heading('Menu de contexto do Explorer'))
        self.context_status = QLabel(); self.context_status.setWordWrap(True); self.context_status.setObjectName('Muted')
        layout.addWidget(self.context_status)
        row = QHBoxLayout()
        self.context_button = QPushButton()
        self.context_button.clicked.connect(self.toggle_context_menu)
        row.addWidget(self.context_button); row.addStretch(1)
        layout.addLayout(row)

        layout.addWidget(self._heading('Arrastar e soltar'))
        layout.addWidget(self._note('Solte arquivos sobre uma fatia da roda (ou sobre a janela do painel) para aplicar a ação a eles.'))
        layout.addStretch(1)
        return page

    def _build_general_tab(self) -> QWidget:
        page, layout = self._page()
        layout.addWidget(self._heading('Início'))
        self.startup_check = QCheckBox('Iniciar o Arquivo Local junto com o Windows (fica na bandeja, perto do relógio)')
        self.startup_check.toggled.connect(self.toggle_startup)
        layout.addWidget(self.startup_check)
        self.startup_status = QLabel(); self.startup_status.setObjectName('Caption'); self.startup_status.setWordWrap(True)
        layout.addWidget(self.startup_status)

        layout.addWidget(self._heading('Avisos'))
        self.notify_check = QCheckBox('Avisar na bandeja quando uma conversão terminar')
        self.notify_check.setChecked(bool(getattr(self.tray_app.settings, 'notify_done', True)))
        layout.addWidget(self.notify_check)
        layout.addWidget(self._note('Erros e cancelamentos sempre são avisados. Com isto desligado, o resultado aparece só na barra de status do painel.'))

        layout.addWidget(self._heading('Seus arquivos'))
        layout.addWidget(self._note('Os originais nunca são alterados: o resultado sai sempre com nome novo (-2, -3…) ao lado do original. '
                                    'As conversões não usam a internet.'))
        layout.addStretch(1)
        return page

    def _build_updates_tab(self) -> QWidget:
        page, layout = self._page()
        layout.addWidget(self._note('O app consulta a página de versões do projeto no GitHub no máximo a cada 4 dias. É a única conexão de rede do app; '
                                    'nada dos seus arquivos é enviado. Uma versão nova só é baixada e instalada se você aceitar, e só depois de conferida a assinatura.'))
        self.updates_check = QCheckBox('Verificar atualizações automaticamente a cada 4 dias')
        self.updates_check.toggled.connect(self.toggle_updates)
        layout.addWidget(self.updates_check)
        self.updates_status = QLabel(); self.updates_status.setWordWrap(True); self.updates_status.setObjectName('Caption')
        layout.addWidget(self.updates_status)
        row = QHBoxLayout()
        self.updates_button = QPushButton('Verificar atualizações agora')
        self.updates_button.clicked.connect(self.check_updates_now)
        row.addWidget(self.updates_button); row.addStretch(1)
        layout.addLayout(row)
        layout.addStretch(1)
        return page

    def _build_about_tab(self) -> QWidget:
        page, layout = self._page()
        name = QLabel(f'arquivo<span style="color:{theme.ACCENT}">.</span>local'); name.setTextFormat(Qt.TextFormat.RichText); name.setObjectName('Brand')
        layout.addWidget(name)
        layout.addWidget(self._note(f'Versão {VERSION} • licença GPL-3.0 • projeto de código aberto, de estudo e teste. '
                                    'O texto das licenças dos componentes fica na pasta «licenses» do programa.'))
        layout.addWidget(self._heading('Diagnóstico'))
        layout.addWidget(self._note('Copia um resumo (versões, programas embutidos, preferências) para você colar numa conversa ou numa issue. '
                                    'Não inclui senhas nem nomes dos seus arquivos; a sua pasta pessoal aparece como «~».'))
        row = QHBoxLayout()
        self.diagnostic_button = QPushButton('Copiar diagnóstico')
        self.diagnostic_button.clicked.connect(self.copy_diagnostics)
        self.data_button = QPushButton('Abrir pasta de dados')
        self.data_button.setToolTip('Onde ficam as preferências do app (settings.json) e o estado das atualizações')
        self.data_button.clicked.connect(self.open_data_folder)
        row.addWidget(self.diagnostic_button); row.addWidget(self.data_button); row.addStretch(1)
        layout.addLayout(row)
        layout.addStretch(1)
        return page

    # ------------------------------------------------------------------ estado
    def _updates(self):
        return getattr(self.tray_app, 'updates', None)

    def refresh(self) -> None:
        registered = self.tray_app.hotkey_registered
        name = self.tray_app.global_hotkey.hotkey
        self.hotkey_status.setText(f'Atalho atual: {name} — ' + ('registrado.' if registered else
                                   'não registrado (outro aplicativo pode estar usando; escolha outro).' if os.name == 'nt' else
                                   'o registro só acontece no Windows.'))
        windows = os.name == 'nt' or self.registry is not None
        if not windows:
            self.context_status.setText('Disponível somente no Windows.')
            self.context_button.setText('Indisponível neste sistema'); self.context_button.setEnabled(False)
            self.startup_check.blockSignals(True); self.startup_check.setChecked(False); self.startup_check.setEnabled(False); self.startup_check.blockSignals(False)
            self.startup_status.setText('Disponível somente no Windows.')
        else:
            installed = shell_integration.is_installed(self.registry)
            self.context_status.setText(('O item «Arquivo Local» está no menu de contexto de imagens e PDFs (no Windows 11, em «Mostrar mais opções»). '
                                         'Até 15 arquivos por vez.') if installed else
                                        'Adiciona «Arquivo Local» ao clicar com o botão direito em imagens e PDFs. Grava só chaves próprias do usuário atual, sem administrador.')
            self.context_button.setText('Remover do menu de contexto' if installed else 'Adicionar ao menu de contexto')
            self.context_button.setEnabled(True)
            enabled = shell_integration.startup_enabled(self.registry)
            self.startup_check.blockSignals(True); self.startup_check.setChecked(enabled); self.startup_check.setEnabled(True); self.startup_check.blockSignals(False)
            self.startup_status.setText('Ligado: o app abre sozinho ao entrar no Windows.' if enabled else 'Desligado: o app só abre quando você chamar.')
        updates = self._updates()
        if updates is None:
            for widget in (self.updates_check, self.updates_button):
                widget.setEnabled(False)
            self.updates_status.setText('Indisponível: o app está rodando sem a bandeja do sistema.')
        else:
            self.updates_check.blockSignals(True); self.updates_check.setChecked(updates.auto_enabled()); self.updates_check.blockSignals(False)
            last = updates.last_check()
            self.updates_status.setText('Última verificação: ' + (time.strftime('%d/%m/%Y %H:%M', time.localtime(last)) if last else 'ainda não houve.'))

    # ------------------------------------------------------------------ ações
    def toggle_context_menu(self) -> None:
        installed = shell_integration.is_installed(self.registry)
        ok = shell_integration.uninstall(self.registry) if installed else shell_integration.install(registry=self.registry)
        self.message.setText(('Menu de contexto removido.' if installed else 'Menu de contexto adicionado.') if ok else 'Não foi possível alterar o menu de contexto.')
        self.refresh()

    def toggle_startup(self, enabled: bool) -> None:
        ok = shell_integration.set_startup(enabled, registry=self.registry)
        self.message.setText(('O app vai abrir junto com o Windows.' if enabled else 'O app não abrirá mais junto com o Windows.') if ok else 'Não foi possível alterar o início com o Windows.')
        self.refresh()

    def toggle_updates(self, enabled: bool) -> None:
        updates = self._updates()
        if updates is not None:
            updates.set_auto(enabled)
        self.refresh()

    def check_updates_now(self) -> None:
        updates = self._updates()
        if updates is not None:
            updates.check(manual=True)
            self.message.setText('Verificando… o resultado aparece numa janela do app.')

    def copy_diagnostics(self) -> None:
        settings = self.tray_app.settings
        text = diagnostics.format_report(diagnostics.collect({
            'atalho': settings.hotkey, 'botão do meio': settings.middle_click, 'avisar ao concluir': getattr(settings, 'notify_done', True)}))
        QGuiApplication.clipboard().setText(text)
        self.message.setText('Diagnóstico copiado. Cole onde precisar (nenhuma senha nem nome de arquivo foi incluído).')

    def open_data_folder(self) -> None:
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
        if folder:
            Path(folder).mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    def apply(self) -> None:
        ok, message = self.tray_app.apply_settings(self.hotkey_chips.currentText(), self.middle_check.isChecked())
        setter = getattr(self.tray_app, 'set_notify_done', None)
        if setter is not None and not setter(self.notify_check.isChecked()) and ok:
            ok, message = False, 'As preferências valem nesta sessão, mas não foi possível gravá-las no disco.'
        self.message.setText(message)
        self.message.setStyleSheet('' if ok else f'color:{theme.ACCENT_HOVER}')
        self.refresh()
