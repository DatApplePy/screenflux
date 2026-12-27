"""Shared strict JSON decoding and atomic publication of private files."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path


def _no_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'Duplicate JSON key: {key}.')
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError(f'Invalid JSON number: {value}.')


def parse_json_strict(raw: str | bytes):
    """Reject ambiguous JSON rather than silently accepting duplicate keys or NaN."""
    try:
        if isinstance(raw, bytes):
            raw = raw.decode('utf-8')
        return json.loads(raw, object_pairs_hook=_no_duplicate_keys, parse_constant=_reject_constant)
    except (UnicodeError, RecursionError, OverflowError) as exc:
        raise ValueError('Invalid JSON data.') from exc


def write_atomic(path: Path, raw: bytes, *, overwrite: bool, prefix: str = '.screenflux-') -> None:
    """Publish flushed data from a private temporary file on the same filesystem.

    Callers own format validation and parent-directory creation. Exclusive
    publication uses a hard link, so a newly appearing destination is not lost.
    """
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=prefix, delete=False) as file:
            temp = Path(file.name)
            file.write(raw)
            file.flush()
            os.fsync(file.fileno())
        if overwrite:
            os.replace(temp, path)
        else:
            os.link(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
