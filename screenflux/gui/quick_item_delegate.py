"""Theme-aware rendering of immutable Quick Switcher list rows."""
from enum import IntEnum

from PyQt6.QtCore import QRect, QSize, Qt
from PyQt6.QtGui import QFont, QIcon, QPalette
from PyQt6.QtWidgets import QApplication, QStyle, QStyledItemDelegate, QStyleOptionViewItem


class QuickRole(IntEnum):
    ACTIVE = Qt.ItemDataRole.UserRole + 1
    DISPLAY_COUNT = Qt.ItemDataRole.UserRole + 2
    APPLICABLE = Qt.ItemDataRole.UserRole + 3


def display_count_text(count: int) -> str:
    return f'{count} active display' + ('' if count == 1 else 's')


class QuickItemDelegate(QStyledItemDelegate):
    MARGIN = 9
    ICON_SIZE = 24
    GAP = 9

    def __init__(self, show_display_count: bool, parent=None):
        super().__init__(parent)
        self.show_display_count = show_display_count

    def sizeHint(self, option, index):
        lines = 2 if self.show_display_count else 1
        return QSize(240, max(self.ICON_SIZE + 12, option.fontMetrics.height() * lines + 14))

    def paint(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        name, icon = opt.text, QIcon(opt.icon)
        opt.text = ''
        opt.icon = QIcon()
        opt.features &= ~QStyleOptionViewItem.ViewItemFeature.HasDecoration
        opt.showDecorationSelected = True
        style = opt.widget.style() if opt.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)

        active = bool(index.data(QuickRole.ACTIVE))
        applicable = bool(index.data(QuickRole.APPLICABLE))
        selected = bool(opt.state & QStyle.StateFlag.State_Selected)
        # Some themes use extremely pale disabled text. Keep unavailable
        # rows legible using the regular palette with restrained opacity.
        group = (QPalette.ColorGroup.Active if opt.state & QStyle.StateFlag.State_Active
                 else QPalette.ColorGroup.Inactive)
        color = opt.palette.color(group, QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text)
        rect = opt.rect
        painter.save()
        painter.setClipRect(rect)
        painter.setPen(color)
        icon_rect = QRect(rect.left() + self.MARGIN, rect.center().y() - self.ICON_SIZE // 2,
                          self.ICON_SIZE, self.ICON_SIZE)
        mode = (QIcon.Mode.Disabled if not applicable else
                QIcon.Mode.Selected if selected else QIcon.Mode.Normal)
        icon.paint(painter, icon_rect, Qt.AlignmentFlag.AlignCenter, mode)
        if not applicable:
            painter.setOpacity(.72)

        left = icon_rect.right() + 1 + self.GAP
        right = rect.right() + 1 - self.MARGIN
        # The active marker is independent of the native selection highlight.
        status = '✓ Active' if active else 'Unavailable' if not applicable else ''
        painter.setFont(opt.font)
        if status:
            status_width = painter.fontMetrics().horizontalAdvance(status)
            status_rect = QRect(right - status_width, rect.top(), status_width, rect.height())
            painter.drawText(status_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, status)
            right -= status_width + self.GAP
        width = max(0, right - left)

        title_font = QFont(opt.font)
        title_font.setBold(active)
        painter.setFont(title_font)
        title_height = painter.fontMetrics().height()
        subtitle_height = opt.fontMetrics.height() if self.show_display_count else 0
        gap = 2 if subtitle_height else 0
        top = rect.top() + (rect.height() - title_height - subtitle_height - gap) // 2
        painter.drawText(QRect(left, top, width, title_height), Qt.AlignmentFlag.AlignVCenter,
                         painter.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, width))
        if self.show_display_count:
            painter.setFont(opt.font)
            painter.setOpacity(.78 if applicable else .72)
            subtitle = display_count_text(index.data(QuickRole.DISPLAY_COUNT))
            painter.drawText(QRect(left, top + title_height + gap, width, subtitle_height),
                             Qt.AlignmentFlag.AlignVCenter,
                             painter.fontMetrics().elidedText(subtitle, Qt.TextElideMode.ElideRight, width))
        painter.restore()
