"""User-facing failures, with diagnostic details in the application log."""
from __future__ import annotations

import logging

from PyQt6.QtWidgets import QMessageBox

logger = logging.getLogger(__name__)


def show_failure(parent, title: str, error: Exception | str, *, critical: bool = False,
                 hint: str | None = None) -> None:
    message = str(error) or (type(error).__name__ if isinstance(error, Exception) else 'Unknown error.')
    logger.error('%s: %s', title, message)
    if isinstance(error, Exception):
        logger.debug('Failure details', exc_info=(type(error), error, error.__traceback__))
    if hint:
        message += '\n\n' + hint
    dialog = QMessageBox.critical if critical else QMessageBox.warning
    dialog(parent, title, message)
