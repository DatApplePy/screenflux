from __future__ import annotations

from PyQt6.QtCore import QMimeData, QPoint, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QDrag, QPainter, QPalette, QPen
from PyQt6.QtWidgets import QAbstractItemView, QListView

from .item_delegate import ProfileItemDelegate
from .list_model import ProfileListModel, ProfileRole


class ProfileListView(QListView):
    """Profile selection, row actions and transactional reorder gestures."""

    menu_requested = pyqtSignal(str, QPoint)
    reorder_requested = pyqtSignal(list)
    apply_requested = pyqtSignal()
    MIME = 'application/x-screenflux-profile-id'

    def __init__(self, parent=None):
        super().__init__(parent)
        self.profile_model = ProfileListModel(self)
        self.setModel(self.profile_model)
        self.setItemDelegate(ProfileItemDelegate(self))
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setUniformItemSizes(True)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setDropIndicatorShown(False)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setMinimumWidth(255)
        self.setAccessibleName('Display profiles')
        self._menu_pressed = None
        self._drop_row: int | None = None
        self._drag_position = QPoint()
        self._drag_id: str | None = None
        self._scroll_timer = QTimer(self)
        self._scroll_timer.setInterval(45)
        self._scroll_timer.timeout.connect(self._scroll_drag)

    def _menu_index(self, pos):
        index = self.indexAt(pos)
        if index.isValid() and index.data(ProfileRole.MANAGEABLE) and ProfileItemDelegate.menu_rect(self.visualRect(index)).contains(pos):
            return index
        return None

    def _request_menu(self, index, global_pos=None):
        if not index.isValid() or not index.data(ProfileRole.MANAGEABLE):
            return False
        self.setCurrentIndex(index)
        if global_pos is None:
            self.scrollTo(index)
            global_pos = self.viewport().mapToGlobal(ProfileItemDelegate.menu_rect(self.visualRect(index)).bottomLeft())
        self.menu_requested.emit(index.data(ProfileRole.ID), global_pos)
        return True

    def mousePressEvent(self, event):
        index = self._menu_index(event.position().toPoint())
        if event.button() == Qt.MouseButton.LeftButton and index is not None:
            self._menu_pressed = index.data(ProfileRole.ID)
            event.accept()
            return
        self._menu_pressed = None
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._menu_pressed is not None:
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._menu_pressed is not None and event.button() == Qt.MouseButton.LeftButton:
            profile_id, self._menu_pressed = self._menu_pressed, None
            index = self._menu_index(event.position().toPoint())
            if index is not None and index.data(ProfileRole.ID) == profile_id:
                self._request_menu(index)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if self._menu_index(event.position().toPoint()) is not None:
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event):
        index = self.indexAt(event.pos()) if event.reason() == event.Reason.Mouse else self.currentIndex()
        self._request_menu(index, event.globalPos() if event.reason() == event.Reason.Mouse else None)
        event.accept()

    def keyPressEvent(self, event):
        key, mods = event.key(), event.modifiers()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not event.isAutoRepeat():
                self.apply_requested.emit()
            event.accept()
            return
        if key == Qt.Key.Key_Menu or (key == Qt.Key.Key_F10 and mods == Qt.KeyboardModifier.ShiftModifier):
            self._request_menu(self.currentIndex())
            event.accept()
            return
        if mods == Qt.KeyboardModifier.ControlModifier and key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            index = self.currentIndex()
            before = index.row() - 1 if key == Qt.Key.Key_Up else index.row() + 2
            self._request_move(index.data(ProfileRole.ID), before)
            event.accept()
            return
        super().keyPressEvent(event)

    def _request_move(self, profile_id, before_row):
        order = self.profile_model.order_for_move(profile_id, before_row)
        if order is not None:
            self.reorder_requested.emit(order)
            return True
        return False

    def startDrag(self, supported_actions):
        index = self.currentIndex()
        if not index.isValid() or not index.data(ProfileRole.MANAGEABLE):
            return
        mime = QMimeData()
        mime.setData(self.MIME, index.data(ProfileRole.ID).encode('ascii'))
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.setPixmap(self.viewport().grab(self.visualRect(index)))
        try:
            # Own the drag lifecycle: Qt's default internal move can remove source
            # rows after drop. Only the Core is allowed to change persisted order.
            drag.exec(Qt.DropAction.MoveAction)
        finally:
            self._clear_drag()
            drag.deleteLater()

    def _source_id(self, event):
        if event.source() is not self or not event.mimeData().hasFormat(self.MIME):
            return None
        try:
            profile_id = bytes(event.mimeData().data(self.MIME)).decode('ascii')
        except UnicodeDecodeError:
            return None
        index = self.profile_model.index_for_id(profile_id)
        return profile_id if index.isValid() and index.data(ProfileRole.MANAGEABLE) else None

    def _before_row(self, pos):
        index = self.indexAt(pos)
        if index.isValid():
            return index.row() + int(pos.y() > self.visualRect(index).center().y())
        count = self.profile_model.rowCount()
        if count and pos.y() > self.visualRect(self.profile_model.index(count - 1, 0)).bottom():
            return count
        return None

    def dragEnterEvent(self, event):
        if self._source_id(event) is not None:
            event.setDropAction(Qt.DropAction.MoveAction)
            event.accept()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        self._drag_id = self._source_id(event)
        if self._drag_id is None:
            self._clear_drag()
            event.ignore()
            return
        self._drag_position = event.position().toPoint()
        self._update_drop_indicator()
        # Accept the move to keep receiving events even over a no-op/invalid
        # target; the actual drop independently validates the insertion boundary.
        event.setDropAction(Qt.DropAction.MoveAction)
        event.accept()
        if not self._scroll_timer.isActive():
            self._scroll_timer.start()

    def _update_drop_indicator(self):
        before = self._before_row(self._drag_position)
        self._drop_row = before if before is not None and self.profile_model.order_for_move(self._drag_id, before) is not None else None
        self.viewport().update()

    def _scroll_drag(self):
        if self._drag_id is None:
            return
        bar = self.verticalScrollBar()
        y = self._drag_position.y()
        if y < 24:
            bar.setValue(bar.value() - 12)
        elif y >= self.viewport().height() - 24:
            bar.setValue(bar.value() + 12)
        self._update_drop_indicator()

    def dropEvent(self, event):
        profile_id = self._source_id(event)
        before = self._before_row(event.position().toPoint())
        self._clear_drag()
        if profile_id is not None and before is not None and self._request_move(profile_id, before):
            event.setDropAction(Qt.DropAction.MoveAction)
            event.accept()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self._clear_drag()
        event.accept()

    def _clear_drag(self):
        self._scroll_timer.stop()
        self._drag_id = None
        self._drop_row = None
        self.viewport().update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._drop_row is None:
            return
        count = self.profile_model.rowCount()
        if self._drop_row >= count:
            y = self.visualRect(self.profile_model.index(count - 1, 0)).bottom()
        else:
            y = self.visualRect(self.profile_model.index(self._drop_row, 0)).top()
        painter = QPainter(self.viewport())
        painter.setPen(QPen(self.palette().color(QPalette.ColorRole.Highlight), 2))
        painter.drawLine(1, y, self.viewport().width() - 2, y)
