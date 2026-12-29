"""Shared snapshot validation for persisted and exchanged profiles."""
from __future__ import annotations

import math
import re
from dataclasses import asdict, fields

from ..models import DisplayMode, OutputCapabilities, OutputSettings, Profile, Setting
from ..models.comparison import PERCENT
from ..models.display_constraints import BOOLEAN_PROPERTIES, PROPERTY_CHOICES, INTEGER_BOUNDS, ROTATIONS
from ..models.profile import validate_saved_profiles

MAX_OUTPUTS = 64


def require_fields(value, keys, label):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise ValueError(f'Invalid {label} fields.')


def _text(value, label, *, optional=False, nonempty=False):
    if optional and value is None:
        return
    if not isinstance(value, str) or '\x00' in value or (nonempty and not value.strip()):
        raise ValueError(f'Invalid {label}.')
    # JSON escape sequences may otherwise introduce unpaired Unicode surrogates.
    value.encode('utf-8')


def _number(value, label, low, high, *, integer=False):
    if (type(value) not in ((int,) if integer else (int, float))
            or not low <= value <= high or not math.isfinite(value)):
        raise ValueError(f'Invalid {label}.')


def _boolean(value, label, *, optional=False):
    if not (optional and value is None) and type(value) is not bool:
        raise ValueError(f'Invalid {label}.')


def _pair(value, label, low, high):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError(f'Invalid {label}.')
    for item in value:
        _number(item, label, low, high, integer=True)


def _field_names(cls):
    return {f.name for f in fields(cls)}


def _validate_properties(values):
    require_fields(values, _field_names(OutputSettings), 'output properties')
    bounds = {**INTEGER_BOUNDS,
              'max_brightness_override': (0, 2**31 - 1),
              'max_average_brightness_override': (0, 2**31 - 1)}
    for name, value in values.items():
        if value is None:
            continue
        if name in BOOLEAN_PROPERTIES:
            _boolean(value, name)
        elif name in PERCENT:
            _number(value, name, 0, 1)
        elif name in PROPERTY_CHOICES:
            if not isinstance(value, str) or value not in PROPERTY_CHOICES[name]:
                raise ValueError(f'Invalid {name}.')
        elif name in ('icc_profile', 'hdr_icc_profile'):
            # A path is recorded metadata, not an embedded file. Its existence
            # and hardware applicability are checked only when applying.
            _text(value, name)
        elif name == 'max_bpc':
            if type(value) is not int or value not in (0, 6, 8, 10, 12, 14, 16):
                raise ValueError('Invalid max_bpc.')
        elif name == 'min_brightness_override':
            _number(value, name, -1, 2**31 - 1)
            if value < 0 and value != -1:
                raise ValueError(f'Invalid {name}.')
        elif name in bounds:
            _number(value, name, *bounds[name], integer=True)
        else:
            raise ValueError(f'Unrecognized property: {name}.')


def _validate_output(data):
    require_fields(data, _field_names(Setting), 'display')
    _text(data['key'], 'display identifier', nonempty=True)
    if not isinstance(data['name'], str) or not re.fullmatch(r'[A-Za-z0-9_-]+', data['name']):
        raise ValueError('Invalid display connector name.')
    _boolean(data['enabled'], 'display enabled')
    _number(data['priority'], 'priority', 0, 100, integer=True)
    _pair(data['position'], 'position', -2**31, 2**31 - 1)
    _number(data['scale'], 'scale', .01, 100)
    if type(data['rotation']) is not int or data['rotation'] not in ROTATIONS:
        raise ValueError('Invalid display rotation.')
    mode = data['mode']
    if mode is None:
        if data['enabled']:
            raise ValueError('An enabled display must have a saved mode.')
    else:
        require_fields(mode, _field_names(DisplayMode), 'display mode')
        _text(mode['id'], 'mode ID', nonempty=True)
        for key in ('width', 'height'):
            _number(mode[key], key, 1, 65535, integer=True)
        _number(mode['refresh_rate'], 'refresh rate', .000001, 100000)
        _boolean(mode['preferred'], 'preferred mode')
    _text(data['mirror_key'], 'mirror source')
    _text(data['custom_modes'], 'custom modes', optional=True)
    _boolean(data['follow_preferred_mode'], 'follow preferred mode', optional=True)
    _validate_properties(data['properties'])
    caps = data['capabilities']
    require_fields(caps, _field_names(OutputCapabilities), 'display capabilities')
    for key in ('supported', 'unsupported'):
        values = caps[key]
        if (not isinstance(values, (list, tuple)) or
                any(not isinstance(v, str) or v not in _field_names(OutputSettings) for v in values) or
                len(set(values)) != len(values)):
            raise ValueError(f'Invalid capability list: {key}.')
    if set(caps['supported']) & set(caps['unsupported']):
        raise ValueError('Conflicting display capabilities.')
    _text(caps['connector_type'], 'connector type')
    for key in ('bpc_range', 'physical_size_mm'):
        if caps[key] is not None:
            _pair(caps[key], key, 0, 65535)
    if caps['bpc_range'] and caps['bpc_range'][0] > caps['bpc_range'][1]:
        raise ValueError('Invalid color resolution range.')


def _with_optional_defaults(data: dict) -> dict:
    # v0.4's local reader accepted absent optional fields. Preserve that
    # behavior without accepting invalid types or unknown field names.
    data = {'icon': None, 'description': None, **data}
    if not isinstance(data.get('settings'), list):
        return data
    settings = []
    for value in data['settings']:
        if not isinstance(value, dict):
            settings.append(value)
            continue
        setting = {'mirror_key': '', 'custom_modes': None, 'follow_preferred_mode': None,
                   'properties': {}, 'capabilities': {}, **value}
        if isinstance(setting.get('mode'), dict):
            setting['mode'] = {'preferred': False, **setting['mode']}
        for name, defaults in (('properties', asdict(OutputSettings())),
                               ('capabilities', asdict(OutputCapabilities()))):
            if isinstance(setting[name], dict):
                setting[name] = {**defaults, **setting[name]}
        settings.append(setting)
    return {**data, 'settings': settings}


def decode_profile(data: dict, *, legacy: bool = False, allow_missing_optional: bool = False) -> Profile:
    """Validate all records before dropping legacy disabled outputs."""
    if allow_missing_optional and isinstance(data, dict):
        data = _with_optional_defaults(data)
    require_fields(data, {'id', 'name', 'icon', 'description', 'settings'}, 'profile')
    for name in ('id', 'name', 'icon', 'description'):
        _text(data[name], name, optional=name in ('icon', 'description'),
              nonempty=name in ('id', 'name'))
    settings = data['settings']
    if not isinstance(settings, list) or not 1 <= len(settings) <= MAX_OUTPUTS:
        raise ValueError('Invalid number of saved displays.')
    if not legacy:
        # The new format makes activation implicit. Reject explicit flags,
        # including false, rather than silently accepting ambiguous records.
        for setting in settings:
            require_fields(setting, _field_names(Setting) - {'enabled'}, 'display')
        settings = [{**setting, 'enabled': True} for setting in settings]
    for setting in settings:
        _validate_output(setting)
    by_key = {s['key']: s for s in settings}
    if len(by_key) != len(settings):
        raise ValueError('Duplicate display identifier.')
    if not any(s['enabled'] for s in settings):
        raise ValueError('A profile must enable at least one display.')
    for s in settings:
        if s['enabled'] and s['mirror_key']:
            source = by_key.get(s['mirror_key'])
            if source is None or not source['enabled'] or source['mirror_key']:
                raise ValueError('Invalid mirror source.')
    canonical = {**data, 'settings': [
        {key: value for key, value in setting.items() if key != 'enabled'}
        for setting in settings if setting['enabled']
    ]}
    profile = Profile.from_dict(canonical)
    validate_saved_profiles([profile])
    return profile


def validate_profile(profile: Profile) -> Profile:
    if not isinstance(profile, Profile):
        raise ValueError('Only saved profiles can be persisted or exchanged.')
    return decode_profile(profile.to_dict())
