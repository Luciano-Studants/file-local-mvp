"""Formulário Qt gerado a partir de `formtools.FormTool.fields` (uma linha por campo)."""
from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QFormLayout, QLineEdit, QSpinBox, QWidget

from widgets import Combo, DurationInput


class FormOptions(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.layout_ = QFormLayout(self)
        self.layout_.setContentsMargins(0, 0, 0, 0)
        self.layout_.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        self.inputs: dict[str, QWidget] = {}

    def set_tool(self, tool):
        while self.layout_.rowCount():
            self.layout_.removeRow(0)
        self.inputs = {}
        for field in tool.fields:
            if field.kind == 'choice':
                widget = Combo()
                for value, label in field.choices:
                    widget.addItem(label, value)
            elif field.kind == 'text':
                widget = QLineEdit(field.default)
                widget.setMaxLength(200)
            elif field.suffix == ' s' and field.maximum >= 600:
                widget = DurationInput(field.default, field.minimum, field.maximum)
            else:
                widget = QSpinBox()
                widget.setRange(field.minimum, field.maximum)
                widget.setValue(field.default)
                widget.setSuffix(field.suffix)
            widget.setAccessibleName(field.label)
            self.inputs[field.key] = widget
            self.layout_.addRow(field.label, widget)

    def values(self) -> dict:
        def value(widget):
            if isinstance(widget, QComboBox):
                return widget.currentData()
            return widget.text() if isinstance(widget, QLineEdit) else widget.value()   # DurationInput e QSpinBox: inteiro
        return {key: value(widget) for key, widget in self.inputs.items()}
