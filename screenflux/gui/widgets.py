"""Small label widgets shared by the GUI, using logical Qt geometry."""
from __future__ import annotations

from html import escape

from PyQt6.QtCore import QEvent, QRect, QSize, Qt
from PyQt6.QtGui import QPainter, QPalette
from PyQt6.QtWidgets import QLabel, QSizePolicy


class WrappedLabel(QLabel):
    """Keep multiline messages readable when text or dialog width changes."""

    def __init__(self, text: str = ''):
        super().__init__(text)
        self.setWordWrap(True)

    def setText(self, text: str) -> None:
        super().setText(text)
        if self.isVisible():
            self._fit_height()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self._fit_height()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._fit_height()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange) and self.isVisible():
            self._fit_height()

    def _fit_height(self) -> None:
        # QLabel.heightForWidth() respects the existing minimum height.
        # Remove that constraint before measuring, otherwise a shorter text
        # can never undo the minimum established by a longer one.
        self.setMinimumHeight(0)
        height = self.heightForWidth(self.width())
        if height >= 0:
            self.setMinimumHeight(height)


class ElidedLabel(QLabel):
    """Elide each explicit line without wrapping or expanding the window."""

    def __init__(self, parent=None, *, multiline: bool = False):
        super().__init__(parent)
        self._multiline = multiline
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

    def setText(self, text: str) -> None:
        super().setText(text)
        self.setToolTip('<p>' + escape(text).replace('\n', '<br/>') + '</p>')
        self.setAccessibleName(text)
        self.updateGeometry()

    def _lines(self) -> list[str]:
        text = self.text()
        if not text:
            return []
        return text.split('\n') if self._multiline else [text.replace('\n', ' ')]

    def elided_lines(self, width: int) -> list[str]:
        metrics = self.fontMetrics()
        return [metrics.elidedText(line, Qt.TextElideMode.ElideRight, max(0, width))
                for line in self._lines()]

    def sizeHint(self) -> QSize:
        count = len(self._lines())
        metrics = self.fontMetrics()
        return QSize(0, metrics.height() + (count - 1) * metrics.lineSpacing() if count else 0)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        rect = self.contentsRect()
        painter.setClipRect(rect)
        metrics = self.fontMetrics()
        lines = self.elided_lines(rect.width())
        for i, text in enumerate(lines):
            line_rect = QRect(rect.left(), rect.top() + i * metrics.lineSpacing(),
                              rect.width(), metrics.height())
            if line_rect.bottom() > rect.bottom():
                break
            self.style().drawItemText(painter, line_rect,
                                      int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                                      self.palette(), self.isEnabled(), text, QPalette.ColorRole.WindowText)
