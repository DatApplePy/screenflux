from __future__ import annotations

from html import escape

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QFontMetrics, QPainter, QPalette, QPen
from PyQt6.QtWidgets import QWidget

from ..models import Output, DisplayConfiguration
from ..services.preview_geometry import (
    PreviewDisplay,
    preview_displays,
    preview_positions,
)


def display_label(item: PreviewDisplay, names: dict[str, str]) -> list[str]:
    s = item.setting
    lines = [s.name]
    if s.priority == 1:
        lines.append('Primary')
    if s.mirror_key:
        lines.append(f'Mirrors {names.get(s.mirror_key, s.mirror_key)}')
    if not item.connected:
        lines.append('Not connected')
    if item.estimated:
        lines.append('Estimated size')
    return lines


def fitted_lines(lines: list[str], metrics: QFontMetrics, rect: QRectF) -> list[str]:
    """Fit whole text lines to the panel, preserving its connector name first."""
    if rect.width() <= 0 or rect.height() < metrics.height():
        return []
    capacity = int((rect.height() + 2) // (metrics.height() + 2))
    visible = lines[:capacity]
    if len(visible) < len(lines):
        visible[-1] += ' …'
    return [metrics.elidedText(line, Qt.TextElideMode.ElideRight, int(rect.width()))
            for line in visible]


def secondary_fill(palette: QPalette) -> QColor:
    """Tint AlternateBase by 5% in the direction that separates it from Base."""
    alternate = palette.color(QPalette.ColorRole.AlternateBase)
    background = palette.color(QPalette.ColorRole.Base)

    def tint(target: float) -> QColor:
        return QColor.fromRgbF(
            alternate.redF() * 0.95 + target * 0.05,
            alternate.greenF() * 0.95 + target * 0.05,
            alternate.blueF() * 0.95 + target * 0.05,
            alternate.alphaF(),
        )

    # Brighten a typical dark theme; darken a typical light theme rather
    # than clipping near-white colors or blending them into the background.
    return max((tint(1.0), tint(0.0)),
               key=lambda color: abs(color.lightnessF() - background.lightnessF()))


def display_colors(palette: QPalette, primary: bool):
    """Use theme foreground/background roles with a subtle secondary tint."""
    if primary:
        return (palette.color(QPalette.ColorRole.Highlight),
                palette.color(QPalette.ColorRole.HighlightedText),
                palette.color(QPalette.ColorRole.Highlight))
    return (secondary_fill(palette),
            palette.color(QPalette.ColorRole.Text),
            palette.color(QPalette.ColorRole.Mid))


class Preview(QWidget):
    def __init__(self):
        super().__init__()
        self.outputs, self.profile = [], None
        self.setMinimumSize(500, 300)
        self.setAccessibleName('Display layout preview')

    def set_profile(self, outputs: list[Output], profile: DisplayConfiguration | None):
        self.outputs, self.profile = outputs, profile
        items = self.layout_items()
        names = {item.setting.key: item.setting.name for item in items}
        details = [' · '.join(display_label(item, names)) for item in items]
        details.append(self._summary(items))
        text = '\n'.join(details)
        self.setAccessibleDescription(text)
        self.setToolTip('<p>' + escape(text).replace('\n', '<br/>') + '</p>')
        self.update()

    def layout_items(self) -> list[PreviewDisplay]:
        return preview_displays(self.profile, self.outputs)

    def _summary(self, items: list[PreviewDisplay]) -> str:
        return f'{len(items)} in profile / {sum(o.connected for o in self.outputs)} connected'

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        bg = pal.color(QPalette.ColorRole.Base)
        fg = pal.color(QPalette.ColorRole.Text)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bg)
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 12, 12)
        items = self.layout_items()
        if not items:
            return

        metrics = painter.fontMetrics()
        footer_height = metrics.height() + 8
        area = QRectF(self.rect()).adjusted(17, 12, -17, -footer_height - 10)
        if area.width() <= 0 or area.height() <= 0:
            return
        positions = preview_positions(items)
        names = {item.setting.key: item.setting.name for item in items}
        min_x = min(positions[item.setting.key][0] for item in items)
        min_y = min(positions[item.setting.key][1] for item in items)
        max_x = max(positions[item.setting.key][0] + item.size[0] for item in items)
        max_y = max(positions[item.setting.key][1] + item.size[1] for item in items)
        width, height = max_x - min_x, max_y - min_y
        factor = min(area.width() / max(1, width), area.height() / max(1, height))
        offset_x = area.left() + (area.width() - width * factor) / 2
        offset_y = area.top() + (area.height() - height * factor) / 2
        for item in items:
            s = item.setting
            w, h = item.size
            rect = QRectF(
                offset_x + (positions[s.key][0] - min_x) * factor,
                offset_y + (positions[s.key][1] - min_y) * factor,
                w * factor,
                h * factor,
            )
            inset = min(2, rect.width() / 4, rect.height() / 4)
            rect.adjust(inset, inset, -inset, -inset)
            fill, text_color, border = display_colors(pal, s.priority == 1)
            painter.setBrush(fill)
            painter.setPen(QPen(border, 2))
            painter.drawRoundedRect(rect, 5, 5)

            label_rect = rect.adjusted(4, 4, -4, -4)
            lines = fitted_lines(display_label(item, names), metrics, label_rect)
            if lines:
                painter.save()
                painter.setClipRect(label_rect)
                painter.setPen(text_color)
                text_height = len(lines) * (metrics.height() + 2) - 2
                top = label_rect.top() + (label_rect.height() - text_height) / 2
                for line in lines:
                    painter.drawText(QRectF(label_rect.left(), top, label_rect.width(), metrics.height()),
                                     Qt.AlignmentFlag.AlignCenter, line)
                    top += metrics.height() + 2
                painter.restore()

        painter.setPen(fg)
        footer = QRectF(8, self.height() - footer_height, self.width() - 16, footer_height)
        painter.drawText(footer, Qt.AlignmentFlag.AlignCenter,
                         metrics.elidedText(self._summary(items), Qt.TextElideMode.ElideRight,
                                            int(footer.width())))
