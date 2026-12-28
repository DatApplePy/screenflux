from __future__ import annotations

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QLabel, QListView, QListWidget,
    QListWidgetItem, QVBoxLayout,
)

from ..profile_icons import PROFILE_ICON_CHOICES, profile_icon


class IconPickerDialog(QDialog):
    """Choose a system theme icon or clear the override to use the default."""

    def __init__(self, name: str, icon: str | None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f'Change icon — {name}')
        layout = QVBoxLayout(self)
        label = QLabel('Choose an icon for this profile.')
        self.choices = QListWidget()
        self.choices.setViewMode(QListView.ViewMode.IconMode)
        self.choices.setMovement(QListView.Movement.Static)
        self.choices.setResizeMode(QListView.ResizeMode.Adjust)
        self.choices.setWrapping(True)
        self.choices.setWordWrap(True)
        self.choices.setIconSize(QSize(42, 42))
        self.choices.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.choices.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        entries = list(PROFILE_ICON_CHOICES)
        if icon not in {value for value, _ in entries}:
            # Keep an existing custom theme name (e.g. imported in a future
            # version), even if it is missing from this theme or curated list.
            entries.append((icon, 'Current icon'))
        metrics = self.choices.fontMetrics()
        self.choices.setGridSize(QSize(
            max(118, max(metrics.horizontalAdvance(title) for _, title in entries) + 24),
            max(86, self.choices.iconSize().height() + 2 * metrics.height() + 12),
        ))
        self.choices.setAccessibleName('Profile icons')
        for value, title in entries:
            item = QListWidgetItem(profile_icon(value), title)
            item.setData(Qt.ItemDataRole.UserRole, value)
            item.setToolTip(value or 'Use the default display icon')
            self.choices.addItem(item)
            if value == icon:
                self.choices.setCurrentItem(item)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                        QDialogButtonBox.StandardButton.Cancel)
        self.ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok.setText('Set icon')
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.choices.itemDoubleClicked.connect(lambda _: self.accept())
        self.choices.currentItemChanged.connect(self._selection_changed)

        layout.addWidget(label)
        layout.addWidget(self.choices, 1)
        layout.addWidget(self.buttons)
        self._selection_changed()
        self.choices.setFocus()
        self.resize(520, 425)

    @property
    def selected_icon(self) -> str | None:
        item = self.choices.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _selection_changed(self, *_):
        self.ok.setEnabled(self.choices.currentItem() is not None)

    def accept(self):
        if self.choices.currentItem() is not None:
            super().accept()
