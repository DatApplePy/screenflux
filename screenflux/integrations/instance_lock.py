"""Session-local locks shared by both ScreenFlux frontends."""
from __future__ import annotations

import os
from pathlib import Path

from PyQt6.QtCore import QLockFile


def runtime_directory() -> Path:
    runtime = Path(os.environ.get('XDG_RUNTIME_DIR') or f'/tmp/screenflux-{os.getuid()}')
    runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
    return runtime


def instance_lock(runtime: Path, name: str = 'screenflux.lock') -> QLockFile:
    lock = QLockFile(str(runtime / name))
    # A healthy frontend can remain open for hours, including in the configurator.
    # Qt still recognizes locks left behind by a dead local process.
    lock.setStaleLockTime(0)
    return lock
