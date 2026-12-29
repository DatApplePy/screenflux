"""Versioned, single-profile exchange format; no live hardware or Qt dependency."""
from __future__ import annotations

import json
from pathlib import Path

from ..models import Profile
from ..storage import parse_json_strict, write_atomic
from .profile_validation import decode_profile, require_fields, validate_profile

FORMAT = 'screenflux-profile'
VERSION = 2
MAX_BYTES = 1024 * 1024


def read_profile(path: Path) -> Profile:
    if not path.is_file():
        raise ValueError('Select a regular profile file.')
    with path.open('rb') as file:
        raw = file.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError('Profile file is larger than 1 MiB.')
    try:
        data = parse_json_strict(raw)
        require_fields(data, {'format', 'version', 'profile'}, 'exchange file')
        if data['format'] != FORMAT or type(data['version']) is not int or data['version'] not in (1, VERSION):
            raise ValueError('Unsupported profile exchange format or version.')
        return decode_profile(data['profile'], legacy=data['version'] == 1)
    except (UnicodeError, RecursionError, OverflowError) as exc:
        raise ValueError('Invalid profile exchange data.') from exc


def write_profile(path: Path, profile: Profile, *, overwrite: bool = False) -> None:
    validated = validate_profile(profile)
    raw = (json.dumps({'format': FORMAT, 'version': VERSION, 'profile': validated.to_dict()},
                      indent=2, ensure_ascii=False, allow_nan=False) + '\n').encode('utf-8')
    if len(raw) > MAX_BYTES:
        raise ValueError('Profile file is larger than 1 MiB.')
    write_atomic(path, raw, overwrite=overwrite)
