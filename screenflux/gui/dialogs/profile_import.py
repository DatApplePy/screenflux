from __future__ import annotations

from collections.abc import Callable

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QLineEdit, QVBoxLayout

from ...models import Profile


class ProfileImportDialog(QDialog):
    """Review a validated snapshot and explicitly resolve name/identity conflicts."""

    def __init__(self, profile: Profile, validate: Callable[[str], str], *, as_copy: bool, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Import profile')
        self._validate_name = validate
        self.as_copy = as_copy
        self.validated_name: str | None = None
        layout = QVBoxLayout(self)
        self.summary = QLabel(
            f'{len(profile.settings)} saved displays · {sum(s.enabled for s in profile.settings)} active\n'
            'The profile is added to the list; no display configuration will be applied.'
        )
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        if as_copy:
            warning = QLabel('This profile UUID already exists. Importing creates a new copy with a new UUID. '
                             'The existing profile is not changed.')
            warning.setWordWrap(True)
            layout.addWidget(warning)
        label = QLabel('Profile name:')
        self.name_edit = QLineEdit(profile.name)
        label.setBuddy(self.name_edit)
        self.error = QLabel()
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setWordWrap(True)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                        QDialogButtonBox.StandardButton.Cancel)
        self.ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok.setText('Import copy' if as_copy else 'Import')
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.name_edit.textChanged.connect(self._validate)
        for widget in (label, self.name_edit, self.error, self.buttons):
            layout.addWidget(widget)
        self._validate()
        self.name_edit.setFocus()
        self.name_edit.selectAll()
        self.resize(420, self.sizeHint().height())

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
