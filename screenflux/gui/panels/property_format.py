"""Shared labels and display formatting for Properties and Diff."""
from __future__ import annotations

from ...models import DisplayMode
from ...models.comparison import PERCENT

PROPERTY_GROUPS = (
    ('Color & HDR', ('rgb_range', 'hdr', 'wcg', 'icc_profile', 'color_profile_source',
                     'hdr_icc_profile', 'hdr_color_profile_source', 'color_power_preference',
                     'max_bpc', 'edr_policy', 'sdr_brightness', 'sdr_gamut',
                     'max_brightness_override', 'max_average_brightness_override',
                     'min_brightness_override')),
    ('Brightness & performance', ('brightness', 'dimming', 'auto_brightness', 'vrr_policy',
                                  'ddc_ci_allowed', 'abm_level', 'sharpness', 'overscan',
                                  'auto_rotate_policy')),
)

LABELS = {
    'name': 'Connector name', 'connection': 'Connection', 'enabled': 'Enabled',
    'mode': 'Display mode', 'mode_preferred': 'Preferred mode', 'mode_id': 'Captured mode ID',
    'refresh_rate': 'Refresh rate', 'resolution': 'Resolution', 'logical_size': 'Logical size',
    'position': 'Position', 'rotation': 'Rotation', 'priority': 'Priority', 'scale': 'Scale',
    'mirror_key': 'Mirror source', 'topology': 'Topology', 'active_displays': 'Active displays',
    'custom_modes': 'Custom modes', 'follow_preferred_mode': 'Follow preferred mode',
    'key': 'Display identifier', 'connector_type': 'Connector type',
    'physical_size_mm': 'Physical size', 'bpc_range': 'Color depth range',
    'supported': 'Reported supported properties', 'unsupported': 'Reported unsupported properties',
    'vrr_policy': 'VRR policy', 'rgb_range': 'RGB range', 'hdr': 'HDR', 'wcg': 'Wide color gamut',
    'icc_profile': 'ICC profile', 'hdr_icc_profile': 'HDR ICC profile',
    'color_profile_source': 'Color profile source', 'hdr_color_profile_source': 'HDR color profile source',
    'color_power_preference': 'Color power preference', 'ddc_ci_allowed': 'DDC/CI',
    'max_bpc': 'Maximum bits per color', 'edr_policy': 'EDR policy', 'abm_level': 'Adaptive backlight modulation',
    'sdr_brightness': 'SDR brightness', 'sdr_gamut': 'SDR gamut',
    'max_brightness_override': 'Maximum brightness override',
    'max_average_brightness_override': 'Maximum average brightness override',
    'min_brightness_override': 'Minimum brightness override',
}

ROTATION_NAMES = {1: 'Normal', 2: '90° left', 4: '180° inverted', 8: '90° right',
                  16: 'Flipped', 32: 'Flipped 90°', 64: 'Flipped 180°', 128: 'Flipped 270°'}
CHOICE_NAMES = {'never': 'Never', 'always': 'Always', 'automatic': 'Automatic',
                'full': 'Full', 'limited': 'Limited', 'preferEfficiency': 'Prefer efficiency',
                'preferAccuracy': 'Prefer accuracy', 'inTabletMode': 'In tablet mode'}


def property_label(name: str) -> str:
    return LABELS.get(name, name.replace('_', ' ').capitalize())


def format_value(name: str, value, *, names=None, unsupported=False) -> str:
    if value is None:
        return 'Unsupported' if unsupported else 'Not recorded'
    if isinstance(value, bool):
        if name == 'mode_preferred':
            return 'Yes' if value else 'No'
        if name == 'ddc_ci_allowed':
            return 'Allowed' if value else 'Disallowed'
        return 'Enabled' if value else 'Disabled'
    if isinstance(value, DisplayMode):
        return f'{value.width} × {value.height} @ {value.refresh_rate:.2f} Hz' + (' (preferred)' if value.preferred else '')
    if name in PERCENT or name == 'scale':
        return f'{value * 100:.2f}'.rstrip('0').rstrip('.') + '%'
    if name == 'overscan':
        return f'{value}%'
    if name == 'rotation':
        return ROTATION_NAMES.get(value, f'Unknown ({value})')
    if name == 'refresh_rate':
        return f'{value:.2f} Hz'
    if name in ('resolution', 'logical_size'):
        return f'{value[0]} × {value[1]}'
    if name == 'position':
        return f'({value[0]}, {value[1]})'
    if name == 'physical_size_mm':
        return f'{value[0]} × {value[1]} mm'
    if name == 'bpc_range':
        return f'{value[0]}–{value[1]} bpc'
    if name == 'mirror_key':
        return (names or {}).get(value, value) if value else 'None'
    if name == 'max_bpc':
        return 'Automatic' if value == 0 else f'{value} bpc'
    if name in ('max_brightness_override', 'max_average_brightness_override', 'min_brightness_override', 'sdr_brightness'):
        if (name == 'min_brightness_override' and value == -1 or
                name in ('max_brightness_override', 'max_average_brightness_override') and value == 0):
            return 'Disabled'
        return f'{value:g} nits'
    if name in ('supported', 'unsupported'):
        return ', '.join(property_label(v) for v in value) if value else 'None reported'
    if isinstance(value, str):
        return CHOICE_NAMES.get(value, value) or 'None'
    return str(value)
