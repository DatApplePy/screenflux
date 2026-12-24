from __future__ import annotations

from PyQt6.QtCore import QObject, QProcess, pyqtSignal


class DisplayConfiguratorLauncher(QObject):
    """Run KDE's standalone display configuration module without blocking Qt."""

    completed = pyqtSignal(bool, str)

    def __init__(self, parent=None, *, program="kcmshell6", arguments=None):
        super().__init__(parent)
        self.program = program
        self.arguments = ["kcm_kscreen"] if arguments is None else list(arguments)
        self.process = QProcess(self)
        self.process.finished.connect(self._finished)
        self.process.errorOccurred.connect(self._error)
        self.running = False

    def start(self) -> None:
        if self.running:
            return
        self.running = True
        self.process.start(self.program, self.arguments)

    def _complete(self, success: bool, message: str = '') -> None:
        if self.running:
            self.running = False
            self.completed.emit(success, message)

    def _finished(self, code, status) -> None:
        success = status == QProcess.ExitStatus.NormalExit and code == 0
        self._complete(success, '' if success else f'Display Configurator exited with code {code}.')

    def _error(self, error) -> None:
        # FailedToStart does not emit finished. Other failures wait for process termination.
        if error == QProcess.ProcessError.FailedToStart:
            self._complete(False, self.process.errorString())
