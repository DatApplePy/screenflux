from __future__ import annotations

import math
import re
from dataclasses import fields
from pathlib import Path

from ..errors import DisplayError
from ..models import DisplayMode, Output, OutputSettings, DisplayConfiguration
from ..models.comparison import PERCENT, same_value, relevant_property, supports_property
from ..models.display_constraints import BOOLEAN_PROPERTIES, PROPERTY_CHOICES, INTEGER_BOUNDS, ROTATIONS
from ..models.mode_selection import has_compatible_mode_id, resolve_mode
from ..models.display_state import DisplayAction, activation_plan, require_topology

COMMANDS = {
    'overscan': 'overscan', 'vrr_policy': 'vrrpolicy', 'rgb_range': 'rgbrange',
    'hdr': 'hdr', 'wcg': 'wcg', 'icc_profile': 'iccprofile',
    'color_profile_source': 'colorProfileSource', 'color_power_preference': 'colorPowerTradeoff',
    'brightness': 'brightness', 'dimming': 'dimming', 'ddc_ci_allowed': 'ddcCi',
    'max_bpc': 'maxbpc', 'edr_policy': 'edrPolicy', 'sharpness': 'sharpness',
    'auto_brightness': 'autoBrightness', 'auto_rotate_policy': 'autoRotatePolicy', 'abm_level': 'abm',
    'sdr_brightness': 'sdr-brightness', 'sdr_gamut': 'sdrGamut', 'hdr_icc_profile': 'hdrIccProfile',
    'hdr_color_profile_source': 'hdrColorProfileSource', 'max_brightness_override': 'maxBrightnessOverride',
    'max_average_brightness_override': 'maxAverageBrightnessOverride', 'min_brightness_override': 'minBrightnessOverride',
}


def _encode(name: str, value, output: Output):
    def invalid():
        raise DisplayError(f'{output.name}: invalid {name}: {value!r}')

    if name in BOOLEAN_PROPERTIES:
        if type(value) is not bool:
            invalid()
        return ('allow' if value else 'disallow') if name == 'ddc_ci_allowed' else ('enable' if value else 'disable')
    if name in PERCENT:
        if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1:
            invalid()
        return round(value * 100)
    if name in PROPERTY_CHOICES:
        if not isinstance(value, str) or value not in PROPERTY_CHOICES[name]:
            invalid()
        return value
    if name in ('icc_profile', 'hdr_icc_profile'):
        if not isinstance(value, str) or ('\x00' in value) or (value and not Path(value).is_file()):
            invalid()
        return value
    if name == 'max_bpc':
        if type(value) is not int:
            invalid()
        if value == 0:
            return 'automatic'
        lo, hi = output.capabilities.bpc_range or (6, 16)
        if value % 2 or not max(6, lo) <= value <= min(16, hi):
            invalid()
        return value
    if name == 'min_brightness_override':
        if type(value) not in (int, float) or not math.isfinite(value) or (value < 0 and value != -1):
            invalid()
        return 'disable' if value == -1 else round(value * 10000)
    if name in ('max_brightness_override', 'max_average_brightness_override'):
        if type(value) is not int or value < 0:
            invalid()
        return 'disable' if value == 0 else value
    if name not in INTEGER_BOUNDS or type(value) is not int or not INTEGER_BOUNDS[name][0] <= value <= INTEGER_BOUNDS[name][1]:
        invalid()
    return value


def build_command(profile: DisplayConfiguration, current: list[Output]) -> list[str]:
    connected = {o.key: o for o in current if o.connected}
    desired = {s.key: s for s in profile.settings}
    active = [s for s in profile.settings if s.enabled]
    actions = activation_plan(profile, current)
    command = ['kscreen-doctor']

    def add(o, prop, value=None):
        if not re.fullmatch(r'[A-Za-z0-9_-]+', o.name):
            raise DisplayError(f'Unsupported connector name: {o.name}')
        command.append(f'output.{o.name}.{prop}' + (f'.{value}' if value is not None else ''))

    ids = {o.runtime_id: o.key for o in connected.values() if o.runtime_id}
    for s in active:
        o = connected[s.key]
        if actions[s.key] == DisplayAction.ENABLE:
            add(o, 'enable')
    for o in connected.values():
        setting = desired.get(o.key)
        if o.mirror and (actions[o.key] == DisplayAction.DISABLE or
                         (setting is not None and setting.enabled and ids.get(o.mirror) != setting.mirror_key)):
            add(o, 'mirror', 'none')
    for s in active:
        o = connected[s.key]
        if s.rotation not in ROTATIONS or not math.isfinite(s.scale) or s.scale <= 0 or not 0 <= s.priority <= 100:
            raise DisplayError(f'Invalid settings for {o.name}')
        if len(s.position) != 2 or any(type(x) is not int for x in s.position):
            raise DisplayError(f'Invalid position for {o.name}')
        if s.mode is None:
            raise DisplayError(f'No saved mode for {o.name}')
        mode = resolve_mode(s.mode, o)
        if not o.enabled or o.mode is None or o.mode.id != mode.id:
            add(o, 'mode', mode.id)
        if not o.enabled or s.scale != o.scale:
            add(o, 'scale', s.scale)
        if not o.enabled or s.rotation != o.rotation:
            add(o, 'rotation', ROTATIONS[s.rotation])
        if not o.enabled or s.position != o.position:
            add(o, 'position', f'{s.position[0]},{s.position[1]}')
        # An absent custom mode cannot safely be recreated in a layout transaction.
        if s.custom_modes not in (None, 'None') and s.custom_modes != o.custom_modes:
            raise DisplayError(f'{o.name}: custom modes changed; restore them in KDE first.')
        for name in COMMANDS:
            value = getattr(s.properties, name)
            if not relevant_property(name, s.properties):
                continue
            old = getattr(o.settings, name)
            if old is not None and same_value(name, value, old):
                continue
            if not supports_property(name, s.properties, o):
                raise DisplayError(f'{o.name}: {name} is no longer available.')
            add(o, COMMANDS[name], _encode(name, value, o))
    for s in active:
        o = connected[s.key]
        if s.mirror_key:
            source = connected.get(s.mirror_key)
            source_setting = desired.get(s.mirror_key)
            if not source or s.mirror_key == s.key or not source_setting or not source_setting.enabled or source_setting.mirror_key:
                raise DisplayError('Invalid mirror source.')
            if ids.get(o.mirror) != s.mirror_key or not o.enabled:
                add(o, 'mirror', source.name)
    for o in connected.values():
        if actions[o.key] == DisplayAction.DISABLE:
            add(o, 'disable')
    # Only change the priority order when necessary. Insertion in ascending target
    # order avoids repeatedly displacing already-positioned higher-priority outputs.
    if (any(connected[s.key].priority != s.priority for s in active)
            or any(action in (DisplayAction.ENABLE, DisplayAction.DISABLE) for action in actions.values())):
        for s in sorted(active, key=lambda x: x.priority):
            if s.priority > 0:
                add(connected[s.key], 'priority', s.priority)
    return command


def verify_profile(profile: DisplayConfiguration, actual: list[Output], expected_modes: dict[str, DisplayMode],
                   *, expected_connected: set[str] | None = None) -> None:
    by_key = {o.key: o for o in actual if o.connected}
    require_topology(actual, expected_connected)
    if any(action != DisplayAction.NO_OP for action in activation_plan(profile, actual).values()):
        raise DisplayError('KScreen did not activate the requested set of displays.')
    ids = {o.runtime_id: o.key for o in by_key.values() if o.runtime_id}
    errors = []
    for s in profile.settings:
        if not s.enabled:
            continue
        o = by_key[s.key]
        expected = expected_modes[s.key]
        if o.mode is None or not o.mode.same_spec(expected):
            errors.append(f'{o.name}: mode')
        # IDs can be regenerated after a modeset; compare IDs only if the expected
        # ID still identifies the same mode in the new list.
        elif has_compatible_mode_id(o.modes, expected.id, expected) and o.mode.id != expected.id:
            errors.append(f'{o.name}: mode ID')
        for name in ('position', 'scale', 'rotation', 'priority'):
            if not same_value(name, getattr(s, name), getattr(o, name)):
                errors.append(f'{o.name}: {name}')
        if (ids.get(o.mirror) if o.mirror else '') != s.mirror_key:
            errors.append(f'{o.name}: mirror')
        for f in fields(OutputSettings):
            value = getattr(s.properties, f.name)
            if relevant_property(f.name, s.properties) and not same_value(f.name, value, getattr(o.settings, f.name)):
                errors.append(f'{o.name}: {f.name}')
    if errors:
        raise DisplayError('KScreen did not restore: ' + ', '.join(errors))
