from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPalette, QPen
from PyQt6.QtWidgets import QWidget

from ..models import Output, Profile
from ..services.preview_geometry import (
    PreviewDisplay,
    preview_displays,
    preview_positions,
)


class Preview(QWidget):
    def __init__(self):
        super().__init__()
        self.outputs, self.profile = [], None
        self.setMinimumSize(320, 235)

    def set_profile(self, outputs: list[Output], profile: Profile | None):
        self.outputs, self.profile = outputs, profile
        self.update()

    def layout_items(self) -> list[PreviewDisplay]:
        return preview_displays(self.profile, self.outputs)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        bg = pal.color(QPalette.ColorRole.Base)
        fg = pal.color(QPalette.ColorRole.Text)
        accent = pal.color(QPalette.ColorRole.Highlight)
        muted = pal.color(QPalette.ColorRole.Mid)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bg)
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 12, 12)
        items = self.layout_items()
        if not items:
            return
        positions = preview_positions(items)
        names = {item.setting.key: item.setting.name for item in items}
        min_x = min(positions[item.setting.key][0] for item in items)
        min_y = min(positions[item.setting.key][1] for item in items)
        max_x = max(positions[item.setting.key][0] + item.size[0] for item in items)
        max_y = max(positions[item.setting.key][1] + item.size[1] for item in items)
        width, height = max_x - min_x, max_y - min_y
        factor = min(
            (self.width() - 34) / max(1, width), (self.height() - 52) / max(1, height)
        )
        offset_x = (self.width() - width * factor) / 2
        offset_y = (self.height() - height * factor) / 2 - 5
        for item in items:
            s = item.setting
            w, h = item.size
            rect = QRectF(
                offset_x + (positions[s.key][0] - min_x) * factor,
                offset_y + (positions[s.key][1] - min_y) * factor,
                w * factor,
                h * factor,
            ).adjusted(2, 2, -2, -2)
            painter.setBrush(accent.darker(165) if s.priority == 1 else bg.lighter(120))
            painter.setPen(QPen(accent if s.priority == 1 else muted, 2))
            painter.drawRoundedRect(rect, 5, 5)
            painter.setPen(QColor("white") if s.priority == 1 else fg)
            painter.drawText(
                rect.adjusted(4, 4, -4, -4),
                Qt.AlignmentFlag.AlignCenter,
                s.name + ("\nPrimary" if s.priority == 1 else "")
                + (f"\nMirrors {names.get(s.mirror_key, s.mirror_key)}" if s.mirror_key else "")
                + ("\nNot connected" if not item.connected else "")
                + ("\nEstimated size" if item.estimated else ""),
            )
        painter.setPen(fg)
        painter.drawText(
            QRectF(8, self.height() - 26, self.width() - 16, 20),
            Qt.AlignmentFlag.AlignCenter,
            f"{len(items)} in profile / {sum(o.connected for o in self.outputs)} connected",
        )
