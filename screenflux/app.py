from __future__ import annotations

import argparse
import sys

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
    parser.add_argument('--quick-switch', action='store_true', help='Open the keyboard-driven Quick Switcher.')
    args = parser.parse_args(argv)
    if sum((args.list, args.diagnose, args.shortcut_probe, args.quick_switch)) > 1:
        parser.error('Choose only one launch mode.')

    if args.quick_switch:
        from .integrations.quick_launcher import run_quick_switch
        return run_quick_switch(demo=args.demo)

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

    from PyQt6.QtWidgets import QApplication

    from .gui.window import Window
    from .integrations.instance_lock import instance_lock, runtime_directory

    app = QApplication([sys.argv[0]])
    app.setApplicationName('ScreenFlux')
    lock = None
    if not args.demo:
        lock = instance_lock(runtime_directory())
        if not lock.tryLock(0):
            print('ScreenFlux is already open or switching profiles.', file=sys.stderr)
            return 1
    service = DisplayService(backend)
    repository = ProfileRepository(None if args.demo else CONFIG)
    window = Window(service, repository, demo=args.demo)
    window.show()
    try:
        return app.exec()
    finally:
        if lock is not None:
            lock.unlock()
