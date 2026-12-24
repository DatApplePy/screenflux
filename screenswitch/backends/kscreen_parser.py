from __future__ import annotations

import json
import re
from dataclasses import fields, replace

from ..errors import DisplayError
from ..models import DisplayMode, Output, OutputCapabilities, OutputSettings

ANSI_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
ON_OFF = {'enabled': True, 'disabled': False}
ENUMS = {
    'Vrr': ('vrr_policy', {'never': 'never', 'always': 'always', 'automatic': 'automatic'}),
    'RgbRange': ('rgb_range', {'automatic': 'automatic', 'full': 'full', 'limited': 'limited'}),
    'Color profile source': ('color_profile_source', {'srgb': 'sRGB', 'icc': 'ICC', 'edid': 'EDID'}),
    'HDR color profile source': ('hdr_color_profile_source', {'icc': 'ICC', 'edid': 'EDID'}),
    'Color power preference': ('color_power_preference', {
        'prefer efficiency and performance': 'preferEfficiency', 'prefer accuracy': 'preferAccuracy'}),
    'Allow EDR': ('edr_policy', {'never': 'never', 'always': 'always'}),
    'Auto Rotate Policy': ('auto_rotate_policy', {'never': 'never', 'always': 'always', 'intabletmode': 'inTabletMode'}),
    'HDR': ('hdr', ON_OFF),
    'Wide Color Gamut': ('wcg', ON_OFF),
    'DDC/CI': ('ddc_ci_allowed', {'allowed': True, 'disallowed': False}),
}


def _properties(key: str, value: str, props: dict) -> None:
    if key in ENUMS:
        field, choices = ENUMS[key]
        if value.lower() in choices:
            props[field] = choices[value.lower()]
    elif key in ('ICC profile', 'HDR ICC profile') and value.lower() not in ('incapable', 'unsupported', 'unknown'):
        props['icc_profile' if key == 'ICC profile' else 'hdr_icc_profile'] = '' if value == 'none' else value
    elif key == 'Overscan' and value.isdigit():
        props['overscan'] = int(value)
    elif key == 'Brightness control':
        match = re.fullmatch(r'supported, set to (\d+)% and dimming to (\d+)%', value)
        if match:
            props['brightness'], props['dimming'] = (int(x) / 100 for x in match.groups())
    elif key == 'Color resolution':
        if value.startswith('automatic'):
            props['max_bpc'] = 0
        elif match := re.match(r'(\d+) bits per color', value):
            props['max_bpc'] = int(match[1])
    elif key in ('Sharpness control', 'Adaptive backlight modulation', 'SDR gamut wideness', 'SDR brightness'):
        match = re.fullmatch(r'(?:supported, set to )?(\d+)(?:%| nits)?', value)
        if match:
            name = {'Sharpness control': 'sharpness', 'Adaptive backlight modulation': 'abm_level',
                    'SDR gamut wideness': 'sdr_gamut', 'SDR brightness': 'sdr_brightness'}[key]
            props[name] = int(match[1]) / 100 if name in ('sharpness', 'sdr_gamut') else int(match[1])
    elif key == 'Automatic brightness' and value.startswith('supported, '):
        state = value.removeprefix('supported, ')
        if state in ON_OFF:
            props['auto_brightness'] = ON_OFF[state]
    elif key in ('Peak brightness', 'Max average brightness', 'Min brightness'):
        name = {'Peak brightness': 'max_brightness_override', 'Max average brightness': 'max_average_brightness_override',
                'Min brightness': 'min_brightness_override'}[key]
        match = re.search(r'overridden with: ([\d.]+) nits', value)
        props[name] = (float(match[1]) if name == 'min_brightness_override' else int(match[1])) if match else (-1 if name == 'min_brightness_override' else 0)


def parse_outputs(text: str) -> list[Output]:
    """Parse text output, keeping duplicate display modes and stable UUIDs."""
    outputs = []
    current = None
    props = {}
    seen = set()
    unsupported = set()

    def finish():
        if current is None:
            return
        if not {'connected', 'enabled'} <= seen or (current.connected and not {'priority', 'position', 'scale', 'rotation', 'mirror'} <= seen):
            raise DisplayError(f'Incomplete text output for {current.name}.')
        if current.connected and current.enabled and current.mode is None:
            raise DisplayError(f'No current mode for {current.name}.')
        current.settings = OutputSettings(**props)
        current.capabilities = replace(current.capabilities, supported=tuple(sorted(props)), unsupported=tuple(sorted(unsupported)))

    try:
        for raw in ANSI_ESCAPE.sub('', text).splitlines():
            line = raw.strip()
            found = re.match(r'^Output:\s+(\d+)\s+(\S+)(?:\s+(\S+))?', line)
            if found:
                finish()
                current = Output(name=found[2], uuid=found[3] or '', runtime_id=int(found[1]))
                outputs.append(current)
                props, seen, unsupported = {}, set(), set()
                continue
            if current is None:
                continue
            if line in ('enabled', 'disabled'):
                current.enabled = line == 'enabled'
                seen.add('enabled')
            elif line in ('connected', 'disconnected'):
                current.connected = line == 'connected'
                seen.add('connected')
            elif line.startswith('priority '):
                current.priority = int(line.split()[1])
                seen.add('priority')
            elif line.startswith('Modes:'):
                for id_, w, h, rate, flags in re.findall(r'(\d+):(\d+)x(\d+)@([\d.]+)([*!]*)', line):
                    mode = DisplayMode(id_, int(w), int(h), float(rate), '!' in flags)
                    current.modes.append(mode)
                    if '*' in flags:
                        current.mode = mode
            elif line.startswith('Geometry:'):
                match = re.search(r'(-?\d+),(-?\d+)\s+(\d+)x(\d+)', line)
                if match:
                    x, y, w, h = map(int, match.groups())
                    current.position, current.size = (x, y), (w, h)
                    seen.add('position')
            elif line.startswith('Scale:'):
                current.scale = float(line.split()[1])
                seen.add('scale')
            elif line.startswith('Rotation:'):
                current.rotation = int(line.split()[1])
                seen.add('rotation')
            elif line.startswith('replication source:'):
                current.mirror = int(line.split(':', 1)[1])
                seen.add('mirror')
            elif line.startswith('Custom modes:'):
                current.custom_modes = line.split(':', 1)[1].strip()
            elif current.custom_modes is not None and current.custom_modes != 'None' and re.fullmatch(r'\d+: \d+x\d+@[\d.]+(?: \(reduced blanking\))?', line):
                current.custom_modes = '\n'.join(filter(None, (current.custom_modes, line)))
            elif ': ' in line:
                key, value = line.split(': ', 1)
                _properties(key, value, props)
                if value.lower() in ('incapable', 'unsupported'):
                    names = {
                        'Brightness control': ('brightness', 'dimming'),
                        'ICC profile': ('icc_profile',),
                        'HDR ICC profile': ('hdr_icc_profile',),
                        'Color resolution': ('max_bpc',),
                        'Sharpness control': ('sharpness',),
                        'Automatic brightness': ('auto_brightness',),
                        'Adaptive backlight modulation': ('abm_level',),
                    }.get(key, (ENUMS[key][0],) if key in ENUMS else ())
                    unsupported.update(names)
                if key == 'Color resolution' and (match := re.search(r'range: \[(\d+);\s*(\d+)\]', value)):
                    current.capabilities = replace(current.capabilities, bpc_range=(int(match[1]), int(match[2])))
            elif line and ':' not in line and ' ' not in line:
                current.capabilities = replace(current.capabilities, connector_type=line)
        finish()
    except (ValueError, TypeError) as exc:
        raise DisplayError(f'Invalid KScreen text output: {exc}') from exc
    if not outputs or not any(o.connected for o in outputs):
        raise DisplayError('No connected outputs detected. Run ./run --diagnose.')
    return outputs


def parse_json(text: str) -> list[dict]:
    try:
        data = json.loads(text)
        outputs = data['outputs']
        if not isinstance(outputs, list) or not outputs or any(not isinstance(o, dict) for o in outputs):
            raise ValueError('Missing output list')
        return outputs
    except (ValueError, TypeError, KeyError) as exc:
        raise DisplayError(f'Invalid KScreen JSON output: {exc}') from exc


def merge_outputs(text_outputs: list[Output], json_outputs: list[dict]) -> list[Output]:
    """Reject inconsistent snapshots instead of constructing a mixed profile."""
    try:
        by_id = {(o['id'], o['name']): o for o in json_outputs}
        keys = {(o.runtime_id, o.name) for o in text_outputs}
        if len(by_id) != len(json_outputs) or len(keys) != len(text_outputs) or keys != set(by_id):
            raise ValueError('Output topology changed')
        result = []
        for output in text_outputs:
            data = by_id[output.runtime_id, output.name]
            if (data['connected'], data['enabled']) != (output.connected, output.enabled):
                raise ValueError(f'Connection/activation changed for {output.name}')
            if not output.connected:
                result.append(output)
                continue
            if not output.uuid:
                raise ValueError(f'No UUID for {output.name}')
            if (data['priority'], data['rotation'], data['replicationSource'],
                (data['pos']['x'], data['pos']['y'])) != (output.priority, output.rotation, output.mirror, output.position) or abs(data['scale'] - output.scale) > 0.0001:
                raise ValueError(f'Layout changed for {output.name}')
            preferred = set(data['preferredModes'])
            modes = [DisplayMode(str(m['id']), m['size']['width'], m['size']['height'], m['refreshRate'], str(m['id']) in preferred)
                     for m in data['modes']]
            by_mode = {m.id: m for m in modes}
            if len(by_mode) != len(modes) or set(by_mode) != {m.id for m in output.modes} or any(not m.matches(by_mode[m.id], .006) or (m.preferred and not by_mode[m.id].preferred) for m in output.modes):
                raise ValueError(f'Mode list changed for {output.name}')
            mode = by_mode.get(str(data['currentModeId']))
            if (mode.id if mode else None) != (output.mode.id if output.mode else None):
                raise ValueError(f'Current mode changed for {output.name}')
            props = {f.name: getattr(output.settings, f.name) for f in fields(OutputSettings)}
            shared = {
                'brightness': ('brightness', float), 'overscan': ('overscan', int),
                'hdr': ('hdr', bool), 'wcg': ('wcg', bool), 'iccProfilePath': ('icc_profile', str),
                'ddcCiAllowed': ('ddc_ci_allowed', bool), 'maxBpc': ('max_bpc', int),
                'vrrPolicy': ('vrr_policy', lambda v: {0: 'never', 1: 'always', 2: 'automatic'}[v]),
                'rgbRange': ('rgb_range', lambda v: {0: 'automatic', 1: 'full', 2: 'limited'}[v]),
            }
            for json_key, (name, convert) in shared.items():
                if json_key not in data or props[name] is None:
                    continue
                value = convert(data[json_key])
                if (abs(value - props[name]) > .0051 if name == 'brightness' else value != props[name]):
                    raise ValueError(f'{name} changed for {output.name}')
                props[name] = value  # retain precise JSON brightness, rounded only when applying
            if props['hdr'] is not None and 'sdr-brightness' in data:
                value = int(data['sdr-brightness'])
                if props['sdr_brightness'] is not None and value != props['sdr_brightness']:
                    raise ValueError(f'SDR brightness changed for {output.name}')
                props['sdr_brightness'] = value
            mm = data.get('sizeMM')
            caps = replace(output.capabilities, supported=tuple(sorted(k for k, v in props.items() if v is not None)),
                           physical_size_mm=(mm['width'], mm['height']) if mm else None)
            result.append(replace(output, mode=mode, modes=modes, settings=OutputSettings(**props),
                                  capabilities=caps, follow_preferred_mode=data.get('followPreferredMode')))
        if len({o.key for o in result if o.connected}) != sum(o.connected for o in result):
            raise ValueError('Duplicate display identity')
        return result
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise DisplayError(f'Inconsistent KScreen snapshots: {exc}') from exc
