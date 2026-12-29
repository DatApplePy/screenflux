from __future__ import annotations

from collections import Counter
from html import escape

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QAbstractItemView, QCheckBox, QHeaderView, QLabel,
                             QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from ...models import DisplayConfiguration, DisplaySnapshot, Output, ProfileType
from ...models.profile_diff import ChangeKind, PropertyChange
from ...services.profile_diff_service import ProfileDiffService
from ..widgets import ElidedLabel
from .property_format import format_value, property_label


class ProfileDiffPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.service = ProfileDiffService()
        self.changes: list[PropertyChange] = []
        self._before = {}
        self._after = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        self.heading = ElidedLabel()
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.show_info = QCheckBox('Show informational differences')
        self.show_info.setChecked(True)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(['Property', 'Current', 'Profile', 'Status'])
        self.tree.setAlternatingRowColors(True)
        self.tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        header = self.tree.header()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for i, size in enumerate((155, 140, 140, 145)):
            header.resizeSection(i, size)
        header.setStretchLastSection(True)
        self.reason = QLabel()
        self.reason.setTextFormat(Qt.TextFormat.PlainText)
        self.reason.setWordWrap(True)
        self.tree.currentItemChanged.connect(self._show_reason)
        self.show_info.toggled.connect(self._populate)
        layout.addWidget(self.heading)
        layout.addWidget(self.summary)
        layout.addWidget(self.show_info)
        layout.addWidget(self.tree, 1)
        layout.addWidget(self.reason)

    def set_profiles(self, current: DisplaySnapshot | None, target: DisplayConfiguration | None, outputs: list[Output]) -> None:
        self.changes = []
        self._before = {s.key: s for s in current.settings} if current else {}
        self._after = {s.key: s for s in target.settings} if target else {}
        if target is None or target.kind == ProfileType.CURRENT:
            self.heading.setText('Select a saved profile')
            self.summary.setText('Compare its saved configuration with Current.')
        elif current is None:
            self.heading.setText(f'Current → {target.name}')
            self.summary.setText('Current is unavailable. Refresh to compare.')
        else:
            self.heading.setText(f'Current → {target.name}')
            self.changes = self.service.compare(current, target, outputs)
            counts = Counter(change.kind for change in self.changes)
            self.summary.setText(
                f'{counts[ChangeKind.CHANGED]} changed · '
                f'{counts[ChangeKind.UNAVAILABLE]} unavailable / unknown · '
                f'{counts[ChangeKind.INFORMATIONAL]} informational'
                if self.changes else 'No configuration differences detected.')
        self.show_info.setEnabled(any(c.kind == ChangeKind.INFORMATIONAL for c in self.changes))
        self._populate()

    @staticmethod
    def _format(change, value, records):
        setting = records.get(change.output_key)
        return format_value(change.property_name, value,
                            names={key: s.name for key, s in records.items()},
                            unsupported=setting is not None and change.property_name in setting.capabilities.unsupported)

    def _populate(self, *_):
        self.tree.clear()
        groups = {}
        for change in self.changes:
            if change.kind == ChangeKind.INFORMATIONAL and not self.show_info.isChecked():
                continue
            if change.output_key not in groups:
                group = QTreeWidgetItem(self.tree, [change.output_name])
                group.setFirstColumnSpanned(True)
                font = group.font(0)
                font.setBold(True)
                group.setFont(0, font)
                groups[change.output_key] = group
            group = groups[change.output_key]
            old = self._format(change, change.current_value, self._before)
            new = self._format(change, change.target_value, self._after)
            item = QTreeWidgetItem(group, [property_label(change.property_name), old, new, change.kind.value])
            item.setData(0, Qt.ItemDataRole.UserRole, change)
            for column in range(4):
                text = item.text(column) + ('\n' + change.reason if change.reason else '')
                item.setToolTip(column, '<p>' + escape(text).replace('\n', '<br/>') + '</p>')
            group.setExpanded(True)
        self._show_reason(None)

    def _show_reason(self, item, *_):
        change = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        if isinstance(change, PropertyChange) and change.reason:
            self.reason.setText(change.reason)
        elif self.changes:
            self.reason.setText('Read-only comparison; final application still validates the live configuration.')
        else:
            self.reason.clear()
