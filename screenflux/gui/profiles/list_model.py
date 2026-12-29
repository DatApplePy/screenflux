from __future__ import annotations

from enum import IntEnum
from html import escape

from PyQt6.QtCore import QAbstractListModel, QModelIndex, Qt
from ...models import DisplayConfiguration, DisplaySnapshot, Profile, ProfileType
from ..profile_icons import profile_icon


class ProfileRole(IntEnum):
    ID = Qt.ItemDataRole.UserRole + 1
    KIND = Qt.ItemDataRole.UserRole + 2
    ACTIVE = Qt.ItemDataRole.UserRole + 3
    DISPLAY_COUNT = Qt.ItemDataRole.UserRole + 4
    SHORTCUT = Qt.ItemDataRole.UserRole + 5
    MANAGEABLE = Qt.ItemDataRole.UserRole + 6


class ProfileListModel(QAbstractListModel):
    """Read-only projection of Core state; visual reorder requests never mutate it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._profiles: list[DisplayConfiguration] = []
        self._active_id: str | None = None
        self._editable = True

    def set_profiles(self, current: DisplaySnapshot | None, profiles: list[Profile],
                     active_id: str | None, *, editable: bool = True) -> None:
        self.beginResetModel()
        self._profiles = ([current] if current is not None else []) + list(profiles)
        self._active_id = active_id
        self._editable = editable
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._profiles)

    def profile_at(self, index: QModelIndex) -> DisplayConfiguration | None:
        if index.isValid() and index.model() is self and 0 <= index.row() < len(self._profiles):
            return self._profiles[index.row()]
        return None

    def index_for_id(self, profile_id: str | None) -> QModelIndex:
        for row, profile in enumerate(self._profiles):
            if profile.id == profile_id:
                return self.index(row, 0)
        return QModelIndex()

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        profile = self.profile_at(index)
        if profile is None:
            return None
        current = profile.kind == ProfileType.CURRENT
        active = not current and profile.id == self._active_id
        count = sum(s.enabled for s in profile.settings)
        if role == Qt.ItemDataRole.DisplayRole:
            return profile.name
        if role == Qt.ItemDataRole.DecorationRole:
            return profile_icon(profile.icon)
        if role == Qt.ItemDataRole.ToolTipRole:
            text = profile.description or ('Live configuration' if current else profile.name)
            # Qt tooltips auto-detect rich text. Treat user metadata as plain
            # text, including line breaks, rather than interpreting markup.
            return '<p>' + escape(text).replace('\n', '<br/>') + '</p>'
        if role == Qt.ItemDataRole.AccessibleTextRole:
            return f'{profile.name}, {count} active displays' + (', active profile' if active else '')
        if role == Qt.ItemDataRole.AccessibleDescriptionRole:
            if current or not self._editable:
                return 'Read-only profile'
            return 'Profile actions: Shift+F10; reorder: Ctrl+Up or Ctrl+Down'
        if role == ProfileRole.ID:
            return profile.id
        if role == ProfileRole.KIND:
            return profile.kind
        if role == ProfileRole.ACTIVE:
            return active
        if role == ProfileRole.DISPLAY_COUNT:
            return count
        if role == ProfileRole.SHORTCUT:
            return index.row() + 1 if index.row() < 9 else None
        if role == ProfileRole.MANAGEABLE:
            return self._editable and not current
        return None

    def flags(self, index):
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        if self.profile_at(index) is None:
            return Qt.ItemFlag.NoItemFlags
        flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if self.data(index, ProfileRole.MANAGEABLE):
            flags |= Qt.ItemFlag.ItemIsDragEnabled
        return flags

    def supportedDragActions(self):
        return Qt.DropAction.MoveAction

    def order_for_move(self, profile_id: str, before_row: int) -> list[str] | None:
        """Calculate an insertion-boundary move without changing any model state.

        before_row is in the original visual rows, including pinned Current.
        Return None on an invalid move or on a no-op.
        """
        source = self.index_for_id(profile_id)
        if not source.isValid() or not self.data(source, ProfileRole.MANAGEABLE):
            return None
        pinned = int(bool(self._profiles and self._profiles[0].kind == ProfileType.CURRENT))
        if not pinned <= before_row <= len(self._profiles):
            return None
        ids = [p.id for p in self._profiles[pinned:]]
        old = source.row() - pinned
        destination = before_row - pinned - int(before_row > source.row())
        if destination == old:
            return None
        ids.insert(destination, ids.pop(old))
        return ids
