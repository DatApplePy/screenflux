from __future__ import annotations

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout


class Confirm(QDialog):
    def __init__(self, parent, seconds: int = 15):
        super().__init__(parent)
        self.setWindowTitle("Keep display configuration?")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        self.remaining = seconds
        layout = QVBoxLayout(self)
        self.countdown = QLabel()
        self.countdown.setWordWrap(True)
        layout.addWidget(self.countdown)
        row = QHBoxLayout()
        layout.addLayout(row)
        revert = QPushButton("Revert")
        keep = QPushButton("Keep changes")
        row.addWidget(revert)
        row.addWidget(keep)
        revert.clicked.connect(self.reject)
        keep.clicked.connect(self.accept)
        revert.setDefault(True)
        revert.setFocus()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.update_text()
        self.timer.start(1000)
        self.resize(360, 120)

    def update_text(self) -> None:
        self.countdown.setText(
            f"The previous display configuration will be restored in {self.remaining} seconds unless you keep the changes."
        )

    def tick(self) -> None:
        self.remaining -= 1
        self.update_text()
        if self.remaining <= 0:
            self.reject()
