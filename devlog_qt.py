"""Modo de Desenvolvedor, parte da interface (Qt): registra cliques, atalhos de teclado, janelas e mensagens internas do Qt.

Não grava digitação (só atalhos com Ctrl/Alt/Meta, Esc, Enter, Delete e F1–F12) e nunca o conteúdo de campos de senha.
Movimentos do mouse não são registrados (só o clique), para não pesar.
"""
from __future__ import annotations

from collections import Counter

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, QtMsgType, qInstallMessageHandler
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QAbstractButton, QApplication, QComboBox, QLineEdit, QTabBar, QWidget

import devlog

BUTTONS = {Qt.MouseButton.LeftButton: 'esquerdo', Qt.MouseButton.RightButton: 'direito', Qt.MouseButton.MiddleButton: 'do meio'}
SPECIAL_KEYS = {Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Delete, Qt.Key.Key_Backspace} | {getattr(Qt.Key, f'Key_F{n}') for n in range(1, 13)}
MODIFIER_KEYS = {Qt.Key.Key_Alt, Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Meta, Qt.Key.Key_AltGr}
MODIFIERS = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.MetaModifier
LEVELS = {QtMsgType.QtWarningMsg: 'aviso do Qt', QtMsgType.QtCriticalMsg: 'crítico do Qt', QtMsgType.QtFatalMsg: 'fatal do Qt'}


def is_secret_field(widget) -> bool:
    return isinstance(widget, QLineEdit) and (widget.echoMode() != QLineEdit.EchoMode.Normal or devlog.is_sensitive(widget.objectName()))


def _window_title(widget: QWidget) -> str:
    window = widget.window()
    return window.windowTitle() if window is not None else ''


def describe_widget(widget: QWidget, pos=None) -> dict:
    """Quem foi clicado: classe, nome interno e o texto visível (do botão, da aba) — nunca texto de campo de senha."""
    info = {'widget': type(widget).__name__}
    if widget.objectName():
        info['nome'] = widget.objectName()
    button = widget
    while button is not None and not isinstance(button, QAbstractButton):
        button = button.parentWidget() if button.parentWidget() is not widget.window() else None
    if isinstance(button, QAbstractButton):
        info['texto'] = button.text().replace('&', '')[:80] or button.accessibleName()[:80]
        info['botao_widget'] = type(button).__name__
        if button.objectName():
            info['nome'] = button.objectName()
    elif isinstance(widget, QTabBar) and pos is not None:
        index = widget.tabAt(pos)
        if index >= 0:
            info['texto'] = widget.tabText(index)
    elif is_secret_field(widget):
        info['texto'] = '(campo de senha)'
    elif isinstance(widget, QComboBox):
        info['texto'] = '(lista de opções)'
    info['janela'] = _window_title(widget)
    return info


class ActionFilter(QObject):
    """Filtro global de eventos: um registro por clique (com o estado novo de caixas marcáveis), por atalho e por janela aberta/fechada."""

    _last: tuple | None = None

    def _is_repeat(self, event) -> bool:
        """O Qt entrega o MESMO evento a cada widget-pai que o ignora; só o primeiro destinatário (o widget sob o mouse) conta."""
        key = (int(event.type().value), event.timestamp(), getattr(event, 'key', lambda: 0)() if event.type() == QEvent.Type.KeyPress else int(event.button().value))
        if key == self._last:
            return True
        self._last = key
        return False

    def eventFilter(self, obj, event):
        try:
            kind = event.type()
            if kind in (QEvent.Type.MouseButtonRelease, QEvent.Type.KeyPress) and self._is_repeat(event):
                return False
            if kind == QEvent.Type.MouseButtonRelease and isinstance(obj, QWidget) and event.button() in BUTTONS:
                info = describe_widget(obj, event.position().toPoint())
                info['botao'] = BUTTONS[event.button()]
                devlog.log('clique', **info)
                target = obj
                while target is not None and not isinstance(target, QAbstractButton):
                    target = target.parentWidget()
                if isinstance(target, QAbstractButton) and target.isCheckable():
                    QTimer.singleShot(0, lambda b=target, i=info: self._toggled(b, i))
            elif kind == QEvent.Type.KeyPress and isinstance(obj, QWidget) and not is_secret_field(obj):
                key, modifiers = event.key(), event.modifiers()
                if key in MODIFIER_KEYS:
                    return False                    # Alt/Ctrl/Shift sozinhos não são atalho
                if (modifiers & MODIFIERS) or key in SPECIAL_KEYS:
                    name = QKeySequence(int(modifiers.value) | key).toString()
                    if name:
                        devlog.log('tecla', tecla=name, widget=type(obj).__name__, janela=_window_title(obj))
            elif kind in (QEvent.Type.Show, QEvent.Type.Hide) and isinstance(obj, QWidget) and obj.isWindow() and obj.windowTitle() and not obj.testAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen):
                if not event.spontaneous() or kind == QEvent.Type.Show:
                    devlog.log('janela', titulo=obj.windowTitle(), acao='abriu' if kind == QEvent.Type.Show else 'fechou/escondeu', classe=type(obj).__name__)
        except Exception:
            pass                                    # o registro nunca pode atrapalhar o app
        return False

    @staticmethod
    def _toggled(button: QAbstractButton, info: dict) -> None:
        try:
            devlog.log('alternancia', texto=button.text().replace('&', '')[:80], nome=button.objectName(), marcado=button.isChecked(), janela=info.get('janela', ''))
        except RuntimeError:
            pass                                    # o botão já foi destruído


_filter: ActionFilter | None = None
_previous_handler = None
_seen: Counter = Counter()


def _message_handler(mode, context, message):
    level = LEVELS.get(mode)
    if level:
        _seen[message] += 1
        if _seen[message] <= 3:                     # repetições idênticas: só as três primeiras
            devlog.log('erro_qt', nivel=level, mensagem=message, arquivo=getattr(context, 'file', None), linha=getattr(context, 'line', None))
    if _previous_handler is not None:
        _previous_handler(mode, context, message)


def install(app: QApplication) -> None:
    global _filter, _previous_handler
    if _filter is None:
        _filter = ActionFilter(app)
        app.installEventFilter(_filter)
        _seen.clear()
        _previous_handler = qInstallMessageHandler(_message_handler)


def uninstall(app: QApplication) -> None:
    global _filter, _previous_handler
    if _filter is not None:
        app.removeEventFilter(_filter)
        _filter.deleteLater()
        _filter = None
        qInstallMessageHandler(_previous_handler)
        _previous_handler = None
