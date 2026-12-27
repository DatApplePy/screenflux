from __future__ import annotations

from collections.abc import Callable

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QLineEdit, QVBoxLayout


class ProfileRenameDialog(QDialog):
    """Edit a name; the Core supplies the validation rules."""

    def __init__(self, name: str, validate: Callable[[str], str], parent=None):
        super().__init__(parent)
        self.setWindowTitle('Rename profile')
        self._validate_name = validate
        self.validated_name: str | None = None

        layout = QVBoxLayout(self)
        label = QLabel('Profile name:')
        self.name_edit = QLineEdit(name)
        label.setBuddy(self.name_edit)
        self.error = QLabel()
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setWordWrap(True)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                        QDialogButtonBox.StandardButton.Cancel)
        self.ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok.setText('Rename')
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.name_edit.textChanged.connect(self._validate)

        layout.addWidget(label)
        layout.addWidget(self.name_edit)
        layout.addWidget(self.error)
        layout.addWidget(self.buttons)
        self._validate()
        self.name_edit.setFocus()
        self.name_edit.selectAll()
        self.resize(360, self.sizeHint().height())

    def _validate(self, *_):
        try:
            self.validated_name = self._validate_name(self.name_edit.text())
        except ValueError as exc:
            self.validated_name = None
            self.error.setText(str(exc))
        else:
            self.error.clear()
        self.ok.setEnabled(self.validated_name is not None)

    def accept(self):
        self._validate()
        if self.validated_name is not None:
            super().accept()
