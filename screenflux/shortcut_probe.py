"""Disposable, read-only Wayland shortcut experiment. No display backend calls."""
from __future__ import annotations

import os
import sys
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import QEvent, QLockFile, Qt, QTimer
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import QApplication, QDialog, QLabel, QListWidget, QVBoxLayout


class ShortcutProbe(QDialog):
    def __init__(self, log):
        super().__init__()
        self.log = log
        self.setWindowTitle('ScreenFlux – shortcut probe')
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowStaysOnTopHint)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel('Shortcut probe — simulated profiles only'))
        self.list = QListWidget()
        self.list.addItems(['General', 'Gaming', 'TV', 'All displays'])
        self.list.setCurrentRow(0)
        layout.addWidget(self.list)
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.activated_once = False
        self.finished_session = False
        self.timeout = QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(lambda: self.finish('timeout; no release detected'))
        self.timeout.start(10000)
        self.resize(350, 230)

    def report_modifiers(self, source: str) -> None:
        self.log(f'{source}: cached={QGuiApplication.keyboardModifiers().name}; '
                 f'queried={QGuiApplication.queryKeyboardModifiers().name}')

    def event(self, event):
        if event.type() == QEvent.Type.WindowActivate and hasattr(self, 'activated_once'):
            self.activated_once = True
            self.report_modifiers('WindowActivate')
        elif (event.type() == QEvent.Type.WindowDeactivate
              and getattr(self, 'activated_once', False)
              and not self.finished_session):
            self.finish('focus lost; cancelled')
        return super().event(event)

    def cycle(self, step: int = 1) -> None:
        if self.finished_session:
            return
        self.list.setCurrentRow((self.list.currentRow() + step) % self.list.count())
        self.log('selection=' + self.list.currentItem().text())

    def forwarded(self) -> None:
        self.log('global shortcut forwarded by second invocation')
        self.cycle()

    def keyPressEvent(self, event):
        self.log(f'press key={event.key()} modifiers={event.modifiers().name} repeat={event.isAutoRepeat()}')
        if event.isAutoRepeat():
            return
        if event.key() == Qt.Key.Key_Escape:
            self.finish('Esc; cancelled')
        elif event.key() == Qt.Key.Key_P:
            self.cycle(-1 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1)
        else:
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        self.log(f'release key={event.key()} modifiers={event.modifiers().name} repeat={event.isAutoRepeat()}')
        if event.key() == Qt.Key.Key_Meta and not event.isAutoRepeat():
            self.finish('Meta released; simulated selection=' + self.list.currentItem().text())
        else:
            super().keyReleaseEvent(event)

    def finish(self, reason: str) -> None:
        if self.finished_session:
            return
        self.finished_session = True
        self.timeout.stop()
        self.log(reason)
        self.close()


def main() -> int:
    app = QApplication([sys.argv[0]])
    app.setApplicationName('ScreenFlux shortcut probe')
    runtime = Path(os.environ.get('XDG_RUNTIME_DIR', f'/tmp/screenflux-{os.getuid()}'))
    runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
    name = str(runtime / 'screenflux-shortcut-probe.sock')
    log_path = runtime / 'screenflux-shortcut-probe.log'
    lock = QLockFile(str(runtime / 'screenflux-shortcut-probe.lock'))
    if not lock.tryLock(0):
        socket = QLocalSocket()
        socket.connectToServer(name)
        if not socket.waitForConnected(1000):
            print('Probe already starting or unavailable.', file=sys.stderr)
            return 1
        socket.disconnectFromServer()
        return 0

    def log(message: str) -> None:
        line = f'{datetime.now().isoformat(timespec="milliseconds")} {message}'
        print(line, flush=True)
        with log_path.open('a', encoding='utf-8') as file:
            file.write(line + '\n')

    QLocalServer.removeServer(name)
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    if not server.listen(name):
        print(server.errorString(), file=sys.stderr)
        return 1
    log(f'--- new session; Qt platform={app.platformName()} ---')
    window = ShortcutProbe(log)
    window.finished.connect(app.quit)

    def forward():
        while server.hasPendingConnections():
            client = server.nextPendingConnection()
            client.close()
            client.deleteLater()
            window.forwarded()

    server.newConnection.connect(forward)
    window.show()
    window.raise_()
    window.activateWindow()
    window.setFocus()
    window.report_modifiers('show')
    result = app.exec()
    server.close()
    lock.unlock()
    return result


if __name__ == '__main__':
    raise SystemExit(main())
