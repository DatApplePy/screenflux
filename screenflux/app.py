from __future__ import annotations

import argparse
import logging
import sys

from .backends import DemoBackend, KScreenBackend
from .diagnostics import LoggingSession
from .errors import DisplayError
from .models.settings import LOG_LEVELS
from .repositories.profile_repository import CONFIG, ProfileRepository
from .repositories.settings_repository import SettingsRepository, settings_path_for
from .services.display_service import DisplayService

logger = logging.getLogger(__name__)


def main(argv: list[str] | None = None) -> int:
    """Composition root: select adapters and start the desired launch mode."""
    parser = argparse.ArgumentParser(description='ScreenFlux KDE display profiles')
    parser.add_argument('--demo', action='store_true', help='Use simulated monitors; never change real display configuration.')
    parser.add_argument('--list', action='store_true', help='List detected outputs without applying changes.')
    parser.add_argument('--diagnose', action='store_true', help='Inspect raw KScreen CLI output without changing displays.')
    parser.add_argument('--shortcut-probe', action='store_true', help='Test keyboard and focus events; no display changes.')
    parser.add_argument('--quick-switch', action='store_true', help='Open the keyboard-driven Quick Switcher.')
    parser.add_argument('--log-level', choices=LOG_LEVELS, help='Override the saved log level for this invocation only.')
    args = parser.parse_args(argv)
    if sum((args.list, args.diagnose, args.shortcut_probe, args.quick_switch)) > 1:
        parser.error('Choose only one launch mode.')

    if args.quick_switch:
        from .integrations.quick_launcher import run_quick_switch
        return run_quick_switch(demo=args.demo, log_level=args.log_level)

    if args.shortcut_probe:
        from .shortcut_probe import main as probe_main
        return probe_main()

    with LoggingSession(override=args.log_level) as logs:
        repository = ProfileRepository(None if args.demo else CONFIG)
        preferences = SettingsRepository(settings_path_for(repository.path))
        lock = None
        try:
            if not (args.list or args.diagnose):
                from PyQt6.QtWidgets import QApplication

                app = QApplication([sys.argv[0]])
                app.setApplicationName('ScreenFlux')
                if not args.demo:
                    from .integrations.instance_lock import instance_lock, runtime_directory
                    runtime = runtime_directory()
                    lock = instance_lock(runtime)
                    if not lock.tryLock(0):
                        logger.warning('ScreenFlux is already open or switching profiles.')
                        return 1
                    logs.add_file(runtime / 'screenflux-manager.log')
            try:
                logs.set_level(preferences.load().logging.level)
            except (OSError, ValueError) as exc:
                # Read-only diagnostics and the manager may still start; the
                # existing confirmation/settings guard rejects unsafe writes.
                logger.error('Could not read settings %s: %s; using fallback logging only',
                             preferences.path, exc)

            logger.debug('Launch options: demo=%s; list=%s; diagnose=%s', args.demo, args.list, args.diagnose)
            if args.diagnose:
                try:
                    print(KScreenBackend().diagnose())
                    return 0
                except DisplayError as exc:
                    logger.error('Diagnostics failed: %s', exc)
                    return 1

            backend = DemoBackend() if args.demo else KScreenBackend()
            if args.list:
                try:
                    for output in backend.outputs():
                        status = 'active' if output.enabled else 'inactive'
                        print(f'{output.label} | {status} | priority={output.priority} | {output.position}')
                    return 0
                except DisplayError as exc:
                    logger.error('Could not list displays: %s', exc)
                    return 1

            from .gui.window import Window
            logger.info('Profile Manager started; Qt platform=%s; demo=%s', app.platformName(), args.demo)
            window = Window(DisplayService(backend), repository, demo=args.demo,
                            on_logging_changed=logs.set_level)
            window.show()
            return app.exec()
        except OSError as exc:
            logger.error('Could not start ScreenFlux: %s', exc)
            return 1
        finally:
            if lock is not None and lock.isLocked():
                lock.unlock()
