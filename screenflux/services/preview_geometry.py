"""Pure geometry for a profile preview, independent of Qt and live display state."""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..models import DisplayMode, Output, DisplayConfiguration, Setting

# KScreen rotation enum values for quarter-turn transforms, including reflections.
QUARTER_TURNS = {2, 8, 32, 128}


def logical_size(mode: DisplayMode | None, scale: float, rotation: int) -> tuple[int, int] | None:
    """Convert a physical mode into the profile's logical desktop dimensions."""
    if mode is None or not math.isfinite(scale) or scale <= 0:
        return None
    width, height = mode.width, mode.height
    if width <= 0 or height <= 0:
        return None
    if rotation in QUARTER_TURNS:
        width, height = height, width
    # Round to logical pixels, rather than drawing the physical pixel dimensions.
    return max(1, math.floor(width / scale + 0.5)), max(1, math.floor(height / scale + 0.5))


@dataclass(frozen=True)
class PreviewDisplay:
    setting: Setting
    size: tuple[int, int]
    connected: bool
    estimated: bool = False


def preview_displays(profile: DisplayConfiguration | None, outputs: list[Output]) -> list[PreviewDisplay]:
    """Represent the desired displays, using live data only if a profile lacks a mode."""
    if profile is None:
        return []
    connected = {output.key: output for output in outputs if output.connected}
    result = []
    for setting in profile.settings:
        if not setting.enabled:
            continue
        output = connected.get(setting.key)
        size = logical_size(setting.mode, setting.scale, setting.rotation)
        estimated = size is None
        if size is None and output is not None:
            size = logical_size(output.mode, setting.scale, setting.rotation)
        if size is None:
            # Missing mode: a placeholder is preferable to silently claiming an exact size.
            size = (1920, 1080)
        result.append(PreviewDisplay(setting, size, output is not None, estimated))
    return result


def preview_positions(items: list[PreviewDisplay]) -> dict[str, tuple[int, int]]:
    """Keep actual extended coordinates; show mirrored panels separately."""
    independent = [item for item in items if not item.setting.mirror_key]
    result = {item.setting.key: item.setting.position for item in independent}
    x = max((item.setting.position[0] + item.size[0] for item in independent), default=0)
    y = min((item.setting.position[1] for item in independent), default=0)
    for item in items:
        if item.setting.mirror_key:
            result[item.setting.key] = (x, y)
            x += item.size[0]
    return result
