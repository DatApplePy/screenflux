"""Edit a draft of the user preferences; the caller owns persistence."""
from __future__ import annotations

from collections.abc import Callable

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox,
    QLabel, QSpinBox, QVBoxLayout,
)

from ...models.settings import (
    LOG_LEVELS, MAX_CONFIRMATION_TIMEOUT, MIN_CONFIRMATION_TIMEOUT,
    ConfirmationSettings, LoggingSettings, QuickSwitcherSettings, Settings,
)


class _WrappedLabel(QLabel):
    """Keep multiline messages readable when text or dialog width changes."""

    def __init__(self, text: str = ''):
        super().__init__(text)
        self.setWordWrap(True)

    def setText(self, text: str) -> None:
        super().setText(text)
        if self.isVisible():
            self._fit_height()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self._fit_height()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._fit_height()

    def _fit_height(self) -> None:
        # QLabel.heightForWidth() respects the existing minimum height.
        # Remove that constraint before measuring, otherwise a shorter text
        # can never undo the minimum established by a longer one.
        self.setMinimumHeight(0)
        height = self.heightForWidth(self.width())
        if height >= 0:
            self.setMinimumHeight(height)


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, save: Callable[[Settings], None], parent=None):
        super().__init__(parent)
        self.setWindowTitle('ScreenFlux Settings')
        self.setModal(True)
        self._save = save

        layout = QVBoxLayout(self)
        layout.addWidget(self._build_confirmation())
        layout.addWidget(self._build_quick_switcher())
        layout.addWidget(self._build_logging())

        self.error = _WrappedLabel()
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.hide()
        layout.addWidget(self.error)
        layout.addStretch()

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.RestoreDefaults
        )
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults).clicked.connect(
            self.restore_defaults)
        layout.addWidget(self.buttons)

        self._populate(settings)
        self.resize(480, self.sizeHint().height())

    def _build_confirmation(self) -> QGroupBox:
        group = QGroupBox('Profile switching')
        layout = QVBoxLayout(group)
        self.confirmation_enabled = QCheckBox('Require confirmation after applying a profile')
        self.confirmation_enabled.toggled.connect(self._update_confirmation)
        layout.addWidget(self.confirmation_enabled)
        form = QFormLayout()
        self.timeout_label = QLabel('Confirmation timeout:')
        self.confirmation_timeout = QSpinBox()
        self.confirmation_timeout.setRange(MIN_CONFIRMATION_TIMEOUT, MAX_CONFIRMATION_TIMEOUT)
        self.confirmation_timeout.setSuffix(' s')
        self.confirmation_timeout.setSingleStep(1)
        self.timeout_label.setBuddy(self.confirmation_timeout)
        form.addRow(self.timeout_label, self.confirmation_timeout)
        layout.addLayout(form)

        self.confirmation_hint = _WrappedLabel()
        layout.addWidget(self.confirmation_hint)

        rollback = _WrappedLabel('Automatic rollback on detected application failures is always enabled.')
        layout.addWidget(rollback)
        return group

    def _build_quick_switcher(self) -> QGroupBox:
        group = QGroupBox('Quick Switcher')
        layout = QVBoxLayout(group)
        self.show_display_count = QCheckBox('Show active display count')
        self.show_keyboard_hints = QCheckBox('Show keyboard hints')
        self.show_incompatible_profiles = QCheckBox('Show incompatible profiles')
        self.show_incompatible_profiles.setToolTip(
            'Incompatible profiles remain unavailable for selection.')
        for checkbox in (self.show_display_count, self.show_keyboard_hints,
                         self.show_incompatible_profiles):
            layout.addWidget(checkbox)
        return group

    def _build_logging(self) -> QGroupBox:
        group = QGroupBox('Diagnostics')
        layout = QFormLayout(group)
        self.log_level = QComboBox()
        self.log_level.addItems(LOG_LEVELS)
        layout.addRow('Log level:', self.log_level)
        return group

    def _update_confirmation(self, enabled: bool) -> None:
        self.confirmation_timeout.setEnabled(enabled)
        self.timeout_label.setEnabled(enabled)
        if enabled:
            self.confirmation_hint.setText(
                'Unconfirmed display changes will be automatically reverted.')
        else:
            self.confirmation_hint.setText(
                'Warning: successfully applied changes are committed immediately. '
                'If your displays become unusable without a detected application error, '
                'there is no timed rollback.')

    def _populate(self, settings: Settings) -> None:
        self.confirmation_enabled.setChecked(settings.confirmation.enabled)
        self.confirmation_timeout.setValue(settings.confirmation.timeout)
        self._update_confirmation(settings.confirmation.enabled)
        self.show_display_count.setChecked(settings.quick_switcher.show_display_count)
        self.show_keyboard_hints.setChecked(settings.quick_switcher.show_keyboard_hints)
        self.show_incompatible_profiles.setChecked(settings.quick_switcher.show_incompatible_profiles)
        self.log_level.setCurrentText(settings.logging.level)
        self.error.clear()
        self.error.hide()

    def restore_defaults(self) -> None:
        self._populate(Settings())

    def draft(self) -> Settings:
        self.confirmation_timeout.interpretText()
        return Settings(
            confirmation=ConfirmationSettings(
                self.confirmation_enabled.isChecked(), self.confirmation_timeout.value()),
            quick_switcher=QuickSwitcherSettings(
                self.show_display_count.isChecked(), self.show_keyboard_hints.isChecked(),
                self.show_incompatible_profiles.isChecked()),
            logging=LoggingSettings(self.log_level.currentText()),
        )

    def accept(self) -> None:
        try:
            self._save(self.draft())
        except (OSError, ValueError) as exc:
            self.error.setText(f'Could not save settings: {exc}')
            self.error.show()
            return
        super().accept()
