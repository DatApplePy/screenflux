from __future__ import annotations

import logging
from collections.abc import Callable
from math import ceil
from time import monotonic

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QDialog, QHBoxLayout, QPushButton, QVBoxLayout

from ..errors import DisplayError
from ..models.settings import DEFAULT_CONFIRMATION_TIMEOUT
from ..repositories.settings_repository import SettingsRepository
from .widgets import WrappedLabel


logger = logging.getLogger(__name__)


class Confirm(QDialog):
    def __init__(self, parent, seconds: int = DEFAULT_CONFIRMATION_TIMEOUT):
        super().__init__(parent)
        self.setWindowTitle("Keep display configuration?")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        self.seconds = seconds
        self.remaining = seconds
        self._deadline: float | None = None
        layout = QVBoxLayout(self)
        self.countdown = WrappedLabel()
        layout.addWidget(self.countdown)
        row = QHBoxLayout()
        layout.addLayout(row)
        revert = QPushButton("Revert")
        keep = QPushButton("Keep changes")
        row.addWidget(revert)
        row.addWidget(keep)
        revert.clicked.connect(self.reject)
        keep.clicked.connect(self.accept)
        revert.setDefault(True)
        revert.setFocus()
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.tick)
        self.update_text()
        width = max(360, self.minimumSizeHint().width())
        self.resize(width, max(120, layout.totalHeightForWidth(width), self.minimumSizeHint().height()))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._deadline = monotonic() + self.seconds
        self.remaining = self.seconds
        self.update_text()
        self.timer.start()

    def update_text(self) -> None:
        self.countdown.setText(
            f"The previous display configuration will be restored in {self.remaining} seconds unless you keep the changes."
        )

    def tick(self) -> None:
        if self._deadline is None:
            return
        remaining = max(0, ceil(self._deadline - monotonic()))
        if remaining != self.remaining:
            self.remaining = remaining
            self.update_text()
        if remaining == 0:
            logger.info('Confirmation timeout elapsed')
            self.reject()

    def done(self, result: int) -> None:
        # A queued Keep click must not commit after the deadline, even when
        # the GUI event loop has not yet processed the timeout event.
        if (result == QDialog.DialogCode.Accepted and self._deadline is not None
                and monotonic() >= self._deadline):
            logger.info('Confirmation arrived after deadline; rejecting')
            result = QDialog.DialogCode.Rejected
        self.timer.stop()
        self._deadline = None
        super().done(result)


def confirmation_for_switch(repository: SettingsRepository, parent=None) -> Callable[[], bool] | None:
    """Read fresh preferences and construct a lazy optional confirmation callback."""
    try:
        settings = repository.load().confirmation
    except (OSError, ValueError) as exc:
        # Never guess whether confirmation was wanted or overwrite the file.
        raise DisplayError(
            f'Could not read settings: {exc}\n\nNo display changes were applied. '
            f'Check or move the settings file and try again:\n{repository.path}'
        ) from exc
    if not settings.enabled:
        return None

    def confirm() -> bool:
        dialog = Confirm(parent, settings.timeout)
        try:
            return dialog.exec() == QDialog.DialogCode.Accepted
        finally:
            dialog.deleteLater()

    return confirm
