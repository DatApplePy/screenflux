from __future__ import annotations

from html import escape

from PyQt6.QtCore import QSignalBlocker, Qt
from PyQt6.QtWidgets import (QAbstractItemView, QComboBox, QHeaderView, QLabel,
                             QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from ...models import DisplayConfiguration, ProfileType
from ...services.preview_geometry import logical_size
from ..widgets import ElidedLabel
from .property_format import PROPERTY_GROUPS, format_value, property_label


class PropertiesPanel(QWidget):
    """Show the selected profile or the complete live snapshot."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.profile: DisplayConfiguration | None = None
        self.connected_keys: set[str] | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        self.heading = ElidedLabel()
        self.output_selector = QComboBox()
        self.output_selector.setAccessibleName('Display in selected profile')
        self.connection = QLabel()
        self.connection.setTextFormat(Qt.TextFormat.PlainText)
        self.connection.setWordWrap(True)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(2)
        self.tree.setHeaderLabels(['Property', 'Recorded value'])
        self.tree.setAlternatingRowColors(True)
        self.tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self.tree.header().resizeSection(0, 220)
        self.tree.header().setStretchLastSection(True)
        layout.addWidget(self.heading)
        layout.addWidget(self.output_selector)
        layout.addWidget(self.connection)
        layout.addWidget(self.tree, 1)
        self.output_selector.currentIndexChanged.connect(self._show_output)

    def set_profile(self, profile: DisplayConfiguration | None, connected_keys: set[str] | None) -> None:
        previous_key = self.output_selector.currentData()
        self.profile, self.connected_keys = profile, connected_keys
        with QSignalBlocker(self.output_selector):
            self.output_selector.clear()
            if profile:
                for s in profile.settings:
                    label = (f'{s.name} — {"Enabled" if s.enabled else "Disabled"}'
                             if profile.kind == ProfileType.CURRENT else s.name)
                    self.output_selector.addItem(label, s.key)
            index = self.output_selector.findData(previous_key)
            if index >= 0:
                self.output_selector.setCurrentIndex(index)
        self.output_selector.setEnabled(self.output_selector.count() > 0)
        self.heading.setText('Select a profile' if profile is None else
                             ('Current — live snapshot' if profile.kind == ProfileType.CURRENT else f'{profile.name} — saved snapshot'))
        self._show_output()

    def _group(self, title, rows):
        group = QTreeWidgetItem(self.tree, [title, ''])
        group.setFirstColumnSpanned(True)
        font = group.font(0)
        font.setBold(True)
        group.setFont(0, font)
        for name, value in rows:
            item = QTreeWidgetItem(group, [property_label(name), value])
            item.setData(0, Qt.ItemDataRole.UserRole, name)
            item.setToolTip(0, property_label(name))
            item.setToolTip(1, '<p>' + escape(value).replace('\n', '<br/>') + '</p>')
        group.setExpanded(True)

    def _show_output(self, *_):
        self.tree.clear()
        if self.profile is None:
            self.connection.clear()
            return
        key = self.output_selector.currentData()
        s = next((s for s in self.profile.settings if s.key == key), None)
        if s is None:
            self.connection.setText('No display records in this snapshot.')
            return
        names = {item.key: item.name for item in self.profile.settings}
        live_connection = ('Live connection unknown' if self.connected_keys is None else
                           'Currently connected' if s.key in self.connected_keys else 'Currently disconnected')
        state = ('Required by profile' if self.profile.kind != ProfileType.CURRENT else
                 'Currently enabled' if s.enabled else 'Currently disabled')
        self.connection.setText(f'{state} · {live_connection}')
        mode = s.mode

        def row(name, value, *, unsupported=False):
            return name, format_value(name, value, names=names, unsupported=unsupported)

        self._group('Display & layout', [
            row('enabled', s.enabled), row('priority', s.priority),
            row('resolution', (mode.width, mode.height) if mode else None),
            row('refresh_rate', mode.refresh_rate if mode else None),
            row('mode_preferred', mode.preferred if mode else None),
            row('logical_size', logical_size(mode, s.scale, s.rotation)),
            row('position', s.position), row('rotation', s.rotation),
            row('scale', s.scale), row('mirror_key', s.mirror_key),
        ])
        for title, props in PROPERTY_GROUPS:
            self._group(title, [row(prop, getattr(s.properties, prop), unsupported=prop in s.capabilities.unsupported)
                                for prop in props])
        self._group('Recorded metadata (not directly restored)', [
            row('name', s.name), row('key', s.key),
            row('mode_id', mode.id if mode else None),
            row('connector_type', s.capabilities.connector_type or None),
            row('physical_size_mm', s.capabilities.physical_size_mm),
            row('bpc_range', s.capabilities.bpc_range),
            row('custom_modes', s.custom_modes),
            row('follow_preferred_mode', s.follow_preferred_mode),
            row('supported', s.capabilities.supported),
            row('unsupported', s.capabilities.unsupported),
        ])
