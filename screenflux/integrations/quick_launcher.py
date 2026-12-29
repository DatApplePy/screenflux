"""Launch or forward one Quick Switcher session using KDE command shortcuts."""
from __future__ import annotations

import logging
import sys
from dataclasses import replace

from PyQt6.QtCore import QTimer
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import QApplication, QMessageBox

from ..backends import DemoBackend, KScreenBackend
from ..core.profile_manager import ProfileManager
from ..core.quick_selection import QuickSelection
from ..core.switch_transaction import RollbackError, commit_switch
from ..diagnostics import LoggingSession
from ..errors import DisplayError
from ..gui.confirm import confirmation_for_switch
from ..gui.feedback import show_failure
from ..gui.quick_switcher import QuickSwitcher
from ..repositories.profile_repository import ProfileRepository
from ..repositories.settings_repository import SettingsRepository, settings_path_for
from ..services.display_service import DisplayService
from ..services.profile_service import capture
from .instance_lock import instance_lock, runtime_directory

logger = logging.getLogger(__name__)


def _forward(name: str) -> bool:
    socket = QLocalSocket()
    socket.connectToServer(name)
    if not socket.waitForConnected(500):
        return False
    socket.disconnectFromServer()
    return True


def _demo_profiles(manager: ProfileManager) -> None:
    outputs = manager.display.connected_outputs()
    general = capture('General', outputs)
    gaming = capture('Gaming', [o for o in outputs if o.name == 'DP-1'])
    tv = capture('TV', [replace(o, enabled=True, priority=1, position=(0, 0))
                        for o in outputs if o.name == 'HDMI-A-1'])
    all_displays = capture('All displays', [replace(o, enabled=True, priority=index)
                                            for index, o in enumerate(outputs, 1)])
    general.icon = 'computer'
    gaming.icon = 'input-gaming'
    tv.icon = 'video-television'
    all_displays.icon = 'preferences-desktop-display'
    manager.profiles = [general, gaming, tv, all_displays]


def run_quick_switch(*, demo: bool = False, log_level: str | None = None) -> int:
    with LoggingSession(override=log_level) as logs:
        try:
            return _run_quick_switch(demo, logs)
        except OSError as exc:
            logger.error('Could not start Quick Switcher: %s', exc)
            return 1


def _run_quick_switch(demo: bool, logs: LoggingSession) -> int:
    app = QApplication([sys.argv[0]])
    app.setApplicationName('ScreenFlux Quick Switcher')
    # Hiding the selection must not quit before confirmation/rollback.
    app.setQuitOnLastWindowClosed(False)
    runtime = runtime_directory()
    prefix = 'screenflux-quick-demo' if demo else 'screenflux-quick'
    name = str(runtime / f'{prefix}.sock')
    session_lock = instance_lock(runtime, f'{prefix}.lock')
    if not session_lock.tryLock(0):
        if _forward(name):
            return 0
        logger.debug('Quick Switcher is starting or busy; shortcut ignored')
        return 1

    # Hold the SAME lock the manager uses throughout its lifetime, not just
    # while applying. This also covers its external configurator and profile writes.
    display_lock = None
    server = QLocalServer()
    window = None
    try:
        if not demo:
            display_lock = instance_lock(runtime)
            if not display_lock.tryLock(0):
                logger.debug('Profile Manager or another display operation is active; shortcut ignored')
                return 1
        logs.add_file(runtime / f'{prefix}.log')
        manager = ProfileManager(DisplayService(DemoBackend() if demo else KScreenBackend()),
                                 ProfileRepository(None) if demo else ProfileRepository())
        settings_repository = SettingsRepository(settings_path_for(manager.repository.path))
        try:
            settings = settings_repository.load()
            logs.set_level(settings.logging.level)
        except (OSError, ValueError) as exc:
            show_failure(None, 'Could not read settings', exc,
                         hint=(f'No display changes were applied. Check or move the settings file '
                               f'and try again:\n{settings_repository.path}'))
            return 1

        QLocalServer.removeServer(name)
        server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        if not server.listen(name):
            show_failure(None, 'Could not start Quick Switcher IPC', server.errorString())
            return 1

        logger.info('Quick Switcher started; Qt platform=%s; demo=%s', app.platformName(), demo)
        if not demo:
            try:
                manager.load()
            except (OSError, ValueError, TypeError, KeyError) as exc:
                show_failure(None, 'Could not load profiles', exc,
                             hint=(f'No display changes were applied. Check the profile file:\n'
                                   f'{manager.repository.path}'))
                return 1
        try:
            if demo:
                _demo_profiles(manager)
            state = manager.refresh()
            selection = QuickSelection(state, manager.profiles)
        except (DisplayError, OSError, ValueError, TypeError, KeyError) as exc:
            show_failure(None, 'Could not read displays', exc,
                         hint='No display changes were applied. Check Display Configuration or run ./run --diagnose.')
            return 1
        window = QuickSwitcher(selection, settings=settings.quick_switcher)

        def forward():
            while server.hasPendingConnections():
                client = server.nextPendingConnection()
                client.close()
                client.deleteLater()
                window.forwarded()

        def apply_target(target):
            if target is None:
                app.quit()
                return
            exit_code = 0
            try:
                confirm = confirmation_for_switch(settings_repository)
                commit_switch(manager, target, selection.original, confirm)
                if manager.state_warning:
                    QMessageBox.warning(None, 'ScreenFlux application state', manager.state_warning)
            except RollbackError as exc:
                show_failure(None, 'Restore failed', exc, critical=True)
                exit_code = 1
            except DisplayError as exc:
                show_failure(None, 'Profile switch failed', exc)
                exit_code = 1
            except Exception as exc:
                # A Qt callback must not leave the hidden picker holding the
                # instance lock on an unexpected application-level failure.
                show_failure(None, 'Unexpected profile switch failure', exc, critical=True,
                             hint='Check the current display configuration before trying again.')
                exit_code = 1
            finally:
                app.exit(exit_code)

        def resolved(target, reason):
            if target is None:
                logger.info('Quick Switcher closed without switching: %s', reason)
            # Leave any in-progress focus event before entering modal confirmation.
            QTimer.singleShot(0, lambda: apply_target(target))

        server.newConnection.connect(forward)
        window.resolved.connect(resolved)
        QTimer.singleShot(0, window.open_session)
        return app.exec()
    finally:
        server.close()
        if display_lock is not None and display_lock.isLocked():
            display_lock.unlock()
        session_lock.unlock()
