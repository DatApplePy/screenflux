from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .backends import DemoBackend, KScreenBackend
from .errors import DisplayError
from .repositories.profile_repository import CONFIG, ProfileRepository
from .services.display_service import DisplayService


def main(argv: list[str] | None = None) -> int:
    """Composition root: select adapters and start the desired launch mode."""
    parser = argparse.ArgumentParser(description='ScreenFlux KDE display profiles')
    parser.add_argument('--demo', action='store_true', help='Use simulated monitors; never change real display configuration.')
    parser.add_argument('--list', action='store_true', help='List detected outputs without applying changes.')
    parser.add_argument('--diagnose', action='store_true', help='Inspect raw KScreen CLI output without changing displays.')
    parser.add_argument('--shortcut-probe', action='store_true', help='Test keyboard and focus events; no display changes.')
    args = parser.parse_args(argv)

    if args.shortcut_probe:
        from .shortcut_probe import main as probe_main
        return probe_main()

    if args.diagnose:
        try:
            print(KScreenBackend().diagnose())
            return 0
        except DisplayError as exc:
            print(exc, file=sys.stderr)
            return 1

    backend = DemoBackend() if args.demo else KScreenBackend()
    if args.list:
        try:
            for output in backend.outputs():
                status = 'active' if output.enabled else 'inactive'
                print(f'{output.label} | {status} | priority={output.priority} | {output.position}')
            return 0
        except DisplayError as exc:
            print(exc, file=sys.stderr)
            return 1

    from PyQt6.QtCore import QLockFile
    from PyQt6.QtWidgets import QApplication
    from .gui.window import Window

    app = QApplication([sys.argv[0]])
    app.setApplicationName('ScreenFlux')
    lock = None
    if not args.demo:
        runtime = Path(os.environ.get('XDG_RUNTIME_DIR', f'/tmp/screenflux-{os.getuid()}'))
        runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
        lock = QLockFile(str(runtime / 'screenflux.lock'))
        if not lock.tryLock(0):
            return 0
    service = DisplayService(backend)
    repository = ProfileRepository(None if args.demo else CONFIG)
    window = Window(service, repository, demo=args.demo)
    window.show()
    return app.exec()
