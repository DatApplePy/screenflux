"""Process-local logging configuration shared by the launch modes."""
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .models.settings import LOG_LEVELS

LOGGER = logging.getLogger('screenflux')
MAX_LOG_BYTES = 1024 * 1024
LOG_BACKUPS = 2
FORMAT = '%(asctime)s %(levelname)-8s [%(process)d] %(name)s: %(message)s'


class LoggingSession:
    """Own only the handlers for a single application invocation.

    Console diagnostics go to stderr, preserving CLI stdout. File logging
    is best-effort; neither logging nor rotation is part of a display transaction.
    """

    def __init__(self, *, override: str | None = None):
        if override is not None and override not in LOG_LEVELS:
            raise ValueError(f'Unsupported log level: {override}')
        self.override = override
        self.formatter = logging.Formatter(FORMAT)

    def __enter__(self) -> LoggingSession:
        self.previous_handlers = LOGGER.handlers[:]
        self.previous_level = LOGGER.level
        self.previous_propagate = LOGGER.propagate
        LOGGER.handlers = []
        LOGGER.propagate = False
        self._attach(logging.StreamHandler())
        self.set_level('INFO')
        return self

    def _attach(self, handler: logging.Handler) -> None:
        handler.setFormatter(self.formatter)
        LOGGER.addHandler(handler)

    def add_file(self, path: Path) -> None:
        # Call only after acquiring the session lock, so repeated shortcut
        # invocations never compete to rotate the Quick Switcher log.
        try:
            self._attach(RotatingFileHandler(path, maxBytes=MAX_LOG_BYTES,
                                             backupCount=LOG_BACKUPS, encoding='utf-8',
                                             errors='backslashreplace'))
        except OSError as exc:
            LOGGER.warning('Could not open log file %s: %s; using stderr only', path, exc)

    def set_level(self, level: str) -> None:
        LOGGER.setLevel(self.override or level)

    def __exit__(self, *_exc) -> None:
        for handler in LOGGER.handlers[:]:
            LOGGER.removeHandler(handler)
            handler.close()
        LOGGER.handlers = self.previous_handlers
        LOGGER.setLevel(self.previous_level)
        LOGGER.propagate = self.previous_propagate
