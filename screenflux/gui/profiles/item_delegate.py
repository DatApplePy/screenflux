from __future__ import annotations

from PyQt6.QtCore import QRect, QSize, Qt
from PyQt6.QtGui import QFont, QIcon, QPainter, QPalette
from PyQt6.QtWidgets import QApplication, QStyle, QStyledItemDelegate, QStyleOptionViewItem

from ...models import ProfileType
from .list_model import ProfileRole


class ProfileItemDelegate(QStyledItemDelegate):
    """Draw a compact, theme-aware two-line profile row and its action hit area."""

    MENU_WIDTH = 32
    MARGIN = 9
    ICON_SIZE = 24

    @classmethod
    def menu_rect(cls, rect: QRect) -> QRect:
        return QRect(rect.right() - cls.MARGIN - cls.MENU_WIDTH + 1,
                     rect.top() + 4, cls.MENU_WIDTH, max(0, rect.height() - 8))

    def sizeHint(self, option, index):
        return QSize(240, max(50, option.fontMetrics.height() * 2 + 16))

    def paint(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        # PyQt exposes opt.icon by reference; copy it before clearing the
        # standard item's icon so the custom painter still has the image.
        name, icon = opt.text, QIcon(opt.icon)
        opt.text = ''
        opt.icon = QIcon()
        opt.features &= ~QStyleOptionViewItem.ViewItemFeature.HasDecoration
        opt.showDecorationSelected = True
        style = opt.widget.style() if opt.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)

        painter.save()
        painter.setClipRect(opt.rect)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = opt.rect
        current = index.data(ProfileRole.KIND) == ProfileType.CURRENT
        manageable = index.data(ProfileRole.MANAGEABLE)
        selected = bool(opt.state & QStyle.StateFlag.State_Selected)
        active = index.data(ProfileRole.ACTIVE)
        group = (QPalette.ColorGroup.Disabled if not opt.state & QStyle.StateFlag.State_Enabled else
                 QPalette.ColorGroup.Active if opt.state & QStyle.StateFlag.State_Active else QPalette.ColorGroup.Inactive)
        color = opt.palette.color(group, QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text)
        painter.setPen(color)

        left = rect.left() + self.MARGIN
        if manageable:
            # Grip is a visual affordance; the remaining row is draggable too.
            painter.setOpacity(.55)
            painter.setBrush(color)
            painter.setPen(Qt.PenStyle.NoPen)
            for x in (left + 2, left + 7):
                for y in (-5, 0, 5):
                    painter.drawEllipse(x, rect.center().y() + y - 1, 3, 3)
            painter.setOpacity(1)
        left += 16  # align Current and saved rows
        icon_rect = QRect(left, rect.center().y() - self.ICON_SIZE // 2, self.ICON_SIZE, self.ICON_SIZE)
        mode = (QIcon.Mode.Disabled if group == QPalette.ColorGroup.Disabled else
                QIcon.Mode.Selected if selected else QIcon.Mode.Normal)
        icon.paint(painter, icon_rect, Qt.AlignmentFlag.AlignCenter, mode)
        left += self.ICON_SIZE + 9
        right = self.menu_rect(rect).left() - 5 if manageable else rect.right() - self.MARGIN
        width = max(0, right - left)
        if manageable:
            button = self.menu_rect(rect)
            painter.setBrush(color)
            painter.setPen(Qt.PenStyle.NoPen)
            for dy in (-6, 0, 6):
                painter.drawEllipse(button.center().x() - 2, button.center().y() + dy - 2, 4, 4)

        font = QFont(opt.font)
        font.setBold(current or bool(active))
        painter.setFont(font)
        painter.setPen(color)
        title_height = painter.fontMetrics().height()
        painter.setFont(opt.font)
        subtitle_height = painter.fontMetrics().height()
        top = rect.center().y() - (title_height + subtitle_height + 2) // 2
        painter.setFont(font)
        number = index.data(ProfileRole.SHORTCUT)
        title = f'{number}. {name}' if number else name
        painter.drawText(QRect(left, top, width, title_height), Qt.AlignmentFlag.AlignVCenter,
                         painter.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight, width))
        painter.setFont(opt.font)
        painter.setOpacity(.78)
        count = index.data(ProfileRole.DISPLAY_COUNT)
        subtitle = 'Live configuration' if current else f'{count} active display' + ('' if count == 1 else 's')
        if active:
            subtitle = '✓ Active profile · ' + subtitle
        painter.drawText(QRect(left, top + title_height + 2, width, subtitle_height),
                         Qt.AlignmentFlag.AlignVCenter,
                         painter.fontMetrics().elidedText(subtitle, Qt.TextElideMode.ElideRight, width))
        painter.restore()
