"""Resolve portable theme icon names consistently across ScreenFlux frontends."""
from __future__ import annotations

import re

from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication, QStyle

DEFAULT_ICON = 'video-display'

# Store the theme name, never a path or the rendered image.
PROFILE_ICON_CHOICES: tuple[tuple[str | None, str], ...] = (
    (None, 'Default'),
    ('preferences-desktop-display', 'Displays'),
    ('computer', 'Desktop'),
    ('computer-laptop', 'Laptop'),
    ('input-gaming', 'Gaming'),
    ('video-television', 'Television'),
    ('applications-multimedia', 'Multimedia'),
    ('applications-office', 'Work'),
    ('applications-development', 'Development'),
    ('applications-graphics', 'Design'),
    ('applications-internet', 'Internet'),
    ('applications-science', 'Science'),
    ('weather-clear-night', 'Night'),
    ('folder', 'Other'),
)


def profile_icon(name: str | None) -> QIcon:
    fallback = QApplication.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
    if name is None:
        name = DEFAULT_ICON
    if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', name):
        return fallback
    return QIcon.fromTheme(name, fallback)
