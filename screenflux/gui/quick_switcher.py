"""Keyboard-only popup. Actual display operations live outside this widget."""
from __future__ import annotations

from PyQt6.QtCore import QEvent, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QDialog, QListWidget, QListWidgetItem, QVBoxLayout

from ..core.quick_selection import QuickSelection, SelectionPhase
from .profile_icons import profile_icon


class QuickSwitcher(QDialog):
    resolved = pyqtSignal(object, str)

    def __init__(self, selection: QuickSelection, log=print, *, modifier_query=None):
        super().__init__()
        self.selection = selection
        self.log = log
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
        self.list.setIconSize(QSize(24, 24))
        for i, profile in enumerate(selection.profiles):
            item = QListWidgetItem(profile_icon(profile.icon),
                                   ('✓  ' if i == selection.initial_index else '    ') + profile.name)
            self.list.addItem(item)
        self.list.setCurrentRow(selection.index)
        layout.addWidget(self.list)
        self.resize(340, min(420, max(66, self.list.sizeHintForRow(0) * len(selection.profiles) + 35)))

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
        self.list.setCurrentRow(self.selection.index)
        self.log(f'selection={self.selection.profiles[self.selection.index].name}')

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
