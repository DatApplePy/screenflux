"""Keyboard-only popup. Actual display operations live outside this widget."""
from __future__ import annotations

import logging

from PyQt6.QtCore import QEvent, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFont, QFontMetrics, QGuiApplication
from PyQt6.QtWidgets import QAbstractItemView, QDialog, QLabel, QListWidget, QListWidgetItem, QStyle, QVBoxLayout

from ..core.quick_selection import QuickSelection, SelectionPhase
from ..models.settings import QuickSwitcherSettings
from .profile_icons import profile_icon
from .quick_item_delegate import QuickItemDelegate, QuickRole, display_count_text


logger = logging.getLogger(__name__)


class QuickSwitcher(QDialog):
    resolved = pyqtSignal(object, str)

    def __init__(self, selection: QuickSelection, log=None, *,
                 settings: QuickSwitcherSettings | None = None, modifier_query=None):
        super().__init__()
        self.selection = selection
        self.log = log if log is not None else logger.debug
        self.settings = settings if settings is not None else QuickSwitcherSettings()
        self.modifier_query = modifier_query or QGuiApplication.queryKeyboardModifiers
        self.setWindowTitle('ScreenFlux Quick Switcher')
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowStaysOnTopHint)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        self.list = QListWidget()
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.list.setUniformItemSizes(True)
        self.list.setAccessibleName('Display profiles')
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.setItemDelegate(QuickItemDelegate(self.settings.show_display_count, self.list))
        self._rows: dict[int, int] = {}
        metrics = self.list.fontMetrics()
        active_font = QFont(self.list.font())
        active_font.setBold(True)
        active_metrics = QFontMetrics(active_font)
        content_width = 0
        for entry in selection.entries:
            applicable = entry.selection_index is not None
            if not applicable and not self.settings.show_incompatible_profiles:
                continue
            profile = entry.profile
            active = entry.selection_index == selection.initial_index
            count = sum(s.enabled for s in profile.settings)
            item = QListWidgetItem(profile_icon(profile.icon), profile.name)
            item.setData(QuickRole.ACTIVE, active)
            item.setData(QuickRole.DISPLAY_COUNT, count)
            item.setData(QuickRole.APPLICABLE, applicable)
            description = ['Active profile'] if active else []
            if not applicable:
                description.append('Unavailable for connected displays')
                item.setFlags(item.flags() & ~(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable))
            if self.settings.show_display_count:
                description.append(display_count_text(count))
            item.setData(Qt.ItemDataRole.AccessibleDescriptionRole, ' · '.join(description))
            if applicable:
                self._rows[entry.selection_index] = self.list.count()
            self.list.addItem(item)
            name_width = (active_metrics if active else metrics).horizontalAdvance(profile.name)
            if self.settings.show_display_count:
                name_width = max(name_width, metrics.horizontalAdvance(display_count_text(count)))
            status = '✓ Active' if active else 'Unavailable' if not applicable else ''
            status_width = metrics.horizontalAdvance(status) + QuickItemDelegate.GAP if status else 0
            content_width = max(content_width, name_width + status_width)
        layout.addWidget(self.list)
        self.hints = QLabel('Meta+P: Cycle · Meta+Shift+P: Reverse\nRelease Meta to apply')
        self.hints.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hints.setWordWrap(True)
        self.hints.setVisible(self.settings.show_keyboard_hints)
        layout.addWidget(self.hints)

        # Fit common lists, cap long ones and let the view scroll natively.
        self.list.setMinimumHeight(0)
        row_height = self.list.sizeHintForRow(0)
        list_height = min(420, self.list.count() * row_height + 2 * self.list.frameWidth())
        frame = 2 * self.list.frameWidth()
        scrollbar = (self.list.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent)
                     if self.list.count() * row_height + frame > list_height else 0)
        preferred_width = (content_width + 2 * QuickItemDelegate.MARGIN + QuickItemDelegate.ICON_SIZE
                           + QuickItemDelegate.GAP + frame + scrollbar + 16)
        if self.settings.show_keyboard_hints:
            preferred_width = max(preferred_width, self.hints.sizeHint().width() + 16)
        width = max(360, min(520, preferred_width))
        hints_height = (self.hints.heightForWidth(width - 16) + layout.spacing()
                        if self.settings.show_keyboard_hints else 0)
        self.resize(width, list_height + hints_height + 16)
        self._sync_highlight()

        self._resolved = False
        self._activated = False
        self.activation_timeout = QTimer(self)
        self.activation_timeout.setSingleShot(True)
        self.activation_timeout.timeout.connect(lambda: self.cancel('activation timeout'))
        self.activation_retry = QTimer(self)
        self.activation_retry.setSingleShot(True)
        self.activation_retry.timeout.connect(self._verify_activation)
        self.watchdog = QTimer(self)
        self.watchdog.setInterval(250)
        self.watchdog.timeout.connect(self._check_modifiers)
        self._missing_meta = False

    def open_session(self):
        self.activation_timeout.start(1500)
        self.show()
        self._sync_highlight()
        self.raise_()
        self.activateWindow()
        self.setFocus()

    def _meta_pressed(self) -> bool:
        return bool(self.modifier_query() & Qt.KeyboardModifier.MetaModifier)

    def event(self, event):
        if hasattr(self, '_resolved') and not self._resolved:
            if event.type() == QEvent.Type.WindowActivate:
                self._activated = True
                self.log(f'activated; queried modifiers={self.modifier_query().name}')
                if self.selection.phase is SelectionPhase.OPENING:
                    if self._meta_pressed():
                        self._verify_activation()
                    else:
                        # Wayland modifier state can arrive just after activation.
                        self.activation_retry.start(35)
            elif event.type() == QEvent.Type.WindowDeactivate and self._activated:
                self.cancel('focus lost')
        return super().event(event)

    def _verify_activation(self):
        if self._resolved or self.selection.phase is not SelectionPhase.OPENING:
            return
        if not self._activated or not self._meta_pressed():
            self.cancel('Meta no longer held at activation')
            return
        self.selection.activate(True)
        self.activation_timeout.stop()
        self.activation_retry.stop()
        self.watchdog.start()
        self.log('selection started')

    def _check_modifiers(self):
        # A missed release must cancel, never commit. Give queued key events
        # a chance to arrive before treating missing Meta as a lost event.
        present = self._meta_pressed()
        if not present and self._missing_meta:
            self.cancel('Meta release event missed')
        self._missing_meta = not present

    def cycle(self, direction=1):
        if self._resolved or self.selection.phase is not SelectionPhase.SELECTING:
            return
        self.selection.cycle(direction)
        self._sync_highlight()
        self.log(f'selection={self.selection.profiles[self.selection.index].name}')

    def _sync_highlight(self) -> None:
        row = self._rows[self.selection.index]
        self.list.setCurrentRow(row)
        self.list.scrollToItem(self.list.item(row), QAbstractItemView.ScrollHint.EnsureVisible)

    def forwarded(self):
        if self._resolved or self.selection.phase is not SelectionPhase.SELECTING:
            return
        if not self._meta_pressed():
            self.log('ignored forwarded shortcut without Meta')
            return
        self.cycle()

    def keyPressEvent(self, event):
        if event.isAutoRepeat():
            return
        if event.key() == Qt.Key.Key_Escape:
            self.cancel('Esc')
        elif event.key() == Qt.Key.Key_P and event.modifiers() & Qt.KeyboardModifier.MetaModifier:
            self.cycle(-1 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1)
        else:
            event.accept()

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key.Key_Meta and not event.isAutoRepeat():
            if event.modifiers() & Qt.KeyboardModifier.MetaModifier and self._meta_pressed():
                return  # the other Meta key is still held
            target = self.selection.release()
            self._finish(target, 'Meta released')
        else:
            event.accept()

    def cancel(self, reason):
        self.selection.cancel()
        self._finish(None, reason)

    def _finish(self, target, reason):
        if self._resolved:
            return
        self._resolved = True
        self.activation_timeout.stop()
        self.activation_retry.stop()
        self.watchdog.stop()
        self.log(f'{reason}; target={target.name if target else "none"}')
        self.hide()
        self.resolved.emit(target, reason)

    def reject(self):
        self.cancel('closed')

    def closeEvent(self, event):
        self.cancel('closed')
        event.accept()
