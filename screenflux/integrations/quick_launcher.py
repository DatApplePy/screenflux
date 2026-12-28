"""Launch or forward one Quick Switcher session using KDE command shortcuts."""
from __future__ import annotations

import sys
from datetime import datetime

from PyQt6.QtCore import QTimer
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import QApplication, QMessageBox

from ..backends import DemoBackend, KScreenBackend
from ..core.profile_manager import ProfileManager
from ..core.quick_selection import QuickSelection
from ..core.switch_transaction import commit_switch
from ..errors import DisplayError
from ..gui.confirm import confirmation_for_switch
from ..gui.quick_switcher import QuickSwitcher
from ..repositories.profile_repository import ProfileRepository
from ..repositories.settings_repository import SettingsRepository, settings_path_for
from ..services.display_service import DisplayService
from .instance_lock import instance_lock, runtime_directory


def _forward(name: str) -> bool:
    socket = QLocalSocket()
    socket.connectToServer(name)
    if not socket.waitForConnected(500):
        return False
    socket.disconnectFromServer()
    return True


def _demo_profiles(manager: ProfileManager) -> None:
    general = manager.display.snapshot('General')
    gaming = manager.display.snapshot('Gaming')
    gaming.settings[1].enabled = False
    tv = manager.display.snapshot('TV')
    for s in tv.settings:
        s.enabled = s.name == 'HDMI-A-1'
        if s.enabled:
            s.priority, s.position = 1, (0, 0)
    all_displays = manager.display.snapshot('All displays')
    for index, s in enumerate(all_displays.settings, 1):
        s.enabled = True
        s.priority = index
    general.icon = 'computer'
    gaming.icon = 'input-gaming'
    tv.icon = 'video-television'
    all_displays.icon = 'preferences-desktop-display'
    manager.profiles = [general, gaming, tv, all_displays]


def run_quick_switch(*, demo: bool = False) -> int:
    app = QApplication([sys.argv[0]])
    app.setApplicationName('ScreenFlux Quick Switcher')
    # Hiding the selection must not quit before confirmation/rollback.
    app.setQuitOnLastWindowClosed(False)
    runtime = runtime_directory()
    prefix = 'screenflux-quick-demo' if demo else 'screenflux-quick'
    name = str(runtime / f'{prefix}.sock')
    log_path = runtime / f'{prefix}.log'

    def log(message: str) -> None:
        line = f'{datetime.now().isoformat(timespec="milliseconds")} {message}'
        print(line, flush=True)
        try:
            with log_path.open('a', encoding='utf-8') as file:
                file.write(line + '\n')
        except OSError as exc:
            print(f'Could not write Quick Switcher log: {exc}', file=sys.stderr)

    session_lock = instance_lock(runtime, f'{prefix}.lock')
    if not session_lock.tryLock(0):
        if _forward(name):
            return 0
        log('Quick Switcher is starting or busy; shortcut ignored')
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
                log('Profile Manager or another display operation is active; shortcut ignored')
                return 1
        QLocalServer.removeServer(name)
        server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        if not server.listen(name):
            log(f'Could not start Quick Switcher IPC: {server.errorString()}')
            return 1

        manager = ProfileManager(DisplayService(DemoBackend() if demo else KScreenBackend()),
                                 ProfileRepository(None) if demo else ProfileRepository())
        try:
            if demo:
                _demo_profiles(manager)
            else:
                manager.load()
                if manager.state_warning:
                    log(manager.state_warning)
            state = manager.refresh()
            selection = QuickSelection(state, manager.profiles)
        except (DisplayError, OSError, ValueError, TypeError, KeyError) as exc:
            log(f'Could not load displays/profiles: {exc}')
            QMessageBox.warning(None, 'ScreenFlux Quick Switcher', str(exc))
            return 1

        settings_repository = SettingsRepository(settings_path_for(manager.repository.path))
        try:
            settings = settings_repository.load()
        except (OSError, ValueError) as exc:
            message = (f'Could not read settings: {exc}\n\nNo display changes were applied. '
                       f'Check or move the settings file and try again:\n{settings_repository.path}')
            log(message)
            QMessageBox.warning(None, 'ScreenFlux Quick Switcher', message)
            return 1
        window = QuickSwitcher(selection, log, settings=settings.quick_switcher)
        log(f'--- new session; Qt platform={app.platformName()}; demo={demo} ---')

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
            try:
                confirm = confirmation_for_switch(settings_repository)
                result = commit_switch(manager, target, selection.original, confirm)
                log(f'profile={target.name}; result={result.name}')
                if manager.state_warning:
                    log(manager.state_warning)
                    QMessageBox.warning(None, 'ScreenFlux application state', manager.state_warning)
            except DisplayError as exc:
                log(f'Profile switch failed: {exc}')
                QMessageBox.warning(None, 'ScreenFlux Quick Switcher', str(exc))
            finally:
                app.quit()

        def resolved(target, reason):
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
